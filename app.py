from __future__ import annotations

import os

from flask import Flask, Response, flash, redirect, render_template, request, url_for

from core import (
    STATUSES, csv_report, duplicate_ids, import_csv_text, import_json_text,
    analyse_text, load_analyses, load_demo_entries, load_entries, log_action,
    markdown_report, save_analyses, save_entries, save_import_log,
    search_entries, summary, text_report, validate_entry,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "local-development-key-change-before-sharing")
app.config["MAX_CONTENT_LENGTH"] = 1_100_000
MAX_ANALYSIS_CHARS = 250_000


def safe_entries() -> list[dict]:
    try:
        return load_entries()
    except (OSError, ValueError) as error:
        flash(f"Saved data could not be read: {error}. The original file was left unchanged.", "error")
        return []


@app.get("/")
def index():
    all_entries = safe_entries()
    section = request.args.get("section", "dashboard")
    if section not in {"dashboard", "workbench", "completed"}:
        section = "dashboard"
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    status = request.args.get("status", "").strip()
    duplicates_only = request.args.get("duplicates") == "1"
    visible = search_entries(all_entries, query, category, status, duplicates_only)
    duplicate_ids_set = duplicate_ids(all_entries)
    for entry in visible:
        entry["duplicate"] = entry.get("id") in duplicate_ids_set
    warnings = summary(all_entries)["warnings"]
    categories = sorted({entry.get("category", "General") for entry in all_entries}, key=str.casefold)
    analyses = sorted(load_analyses(), key=lambda item: item.get("created_at", ""), reverse=True)
    analysis_result = next((item for item in analyses if item.get("id") == request.args.get("analysis_id")), None)
    analysis_stats = {
        "total": len(analyses),
        "with_repeats": sum(bool(item.get("repeated_word_count") or item.get("repeated_sentence_count")) for item in analyses),
        "word_repeats": sum(item.get("word_extra_repetitions", 0) for item in analyses),
        "sentence_repeats": sum(item.get("sentence_extra_repetitions", 0) for item in analyses),
    }
    return render_template(
        "index.html", entries=visible, stats=summary(all_entries), categories=categories,
        statuses=STATUSES, warnings=warnings, section=section, analyses=analyses,
        recent_analyses=analyses[:5], analysis_result=analysis_result, analysis_stats=analysis_stats,
        filters={"q": query, "category": category, "status": status, "duplicates": duplicates_only},
    )


@app.post("/analyze")
def analyze():
    upload = request.files.get("text_file")
    title = request.form.get("title", "").strip()
    if upload and upload.filename:
        if not upload.filename.lower().endswith(".txt"):
            flash("Upload a plain text .txt file.", "error")
            return redirect(url_for("index", section="workbench"))
        try:
            text = upload.stream.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            flash("The file must be saved as UTF-8 text.", "error")
            return redirect(url_for("index", section="workbench"))
        if not title:
            title = upload.filename.rsplit("\\", 1)[-1].rsplit("/", 1)[-1].rsplit(".", 1)[0]
    else:
        text = request.form.get("text", "")
    if not text.strip():
        flash("Paste text or choose a .txt file before analyzing.", "error")
        return redirect(url_for("index", section="workbench"))
    if len(text) > MAX_ANALYSIS_CHARS:
        flash(f"Text must be {MAX_ANALYSIS_CHARS:,} characters or fewer.", "error")
        return redirect(url_for("index", section="workbench"))
    result = analyse_text(text, title or "Text analysis")
    try:
        history = load_analyses()
        history.insert(0, result)
        save_analyses(history)
        log_action("ANALYZE TEXT", f"{result['title']} ({result['word_count']} words)")
    except (OSError, ValueError) as error:
        flash(f"Could not save the analysis: {error}", "error")
        return redirect(url_for("index", section="workbench"))
    return redirect(url_for("index", section="workbench", analysis_id=result["id"]))


@app.post("/analyses/<analysis_id>/delete")
def delete_analysis(analysis_id: str):
    history = load_analyses()
    remaining = [item for item in history if item.get("id") != analysis_id]
    if len(remaining) == len(history):
        flash("Analysis not found.", "error")
    else:
        save_analyses(remaining)
        log_action("DELETE ANALYSIS", analysis_id)
        flash("Analysis removed from the completed list.", "success")
    return redirect(url_for("index", section="completed"))


@app.errorhandler(413)
def upload_too_large(_error):
    flash("The upload is too large. Use a .txt file with no more than 250,000 characters.", "error")
    return redirect(url_for("index", section="workbench"))


@app.post("/entries")
def add_entry():
    entry, errors = validate_entry(request.form)
    if errors:
        flash("Entry not added: " + "; ".join(errors), "error")
        return redirect(url_for("index"))
    try:
        entries = load_entries()
        entries.insert(0, entry)
        save_entries(entries)
        log_action("ADD", entry["text"][:100])
        flash("Entry added. Exact duplicates and warnings are updated.", "success")
    except (OSError, ValueError) as error:
        flash(f"Could not save the entry: {error}", "error")
    return redirect(url_for("index"))


@app.post("/entries/<entry_id>/status")
def change_status(entry_id: str):
    new_status = request.form.get("status", "")
    if new_status not in STATUSES:
        flash("Select a valid status.", "error")
        return redirect(url_for("index"))
    entries = safe_entries()
    found = next((entry for entry in entries if entry.get("id") == entry_id), None)
    if not found:
        flash("Entry not found.", "error")
    else:
        found["status"] = new_status
        try:
            save_entries(entries)
            log_action("STATUS", f"{entry_id} -> {new_status}")
            flash("Status updated.", "success")
        except OSError as error:
            flash(f"Could not save the status: {error}", "error")
    return redirect(url_for("index"))


@app.post("/entries/<entry_id>/delete")
def delete_entry(entry_id: str):
    entries = safe_entries()
    remaining = [entry for entry in entries if entry.get("id") != entry_id]
    if len(remaining) == len(entries):
        flash("Entry not found.", "error")
    else:
        try:
            save_entries(remaining)
            log_action("DELETE", entry_id)
            flash("Entry deleted.", "success")
        except OSError as error:
            flash(f"Could not delete the entry: {error}", "error")
    return redirect(url_for("index"))


@app.get("/entries/<entry_id>/report")
def entry_report(entry_id: str):
    entries = load_entries()
    entry = next((item for item in entries if item.get("id") == entry_id), None)
    if entry is None:
        flash("Reference record not found.", "error")
        return redirect(url_for("index", section="dashboard"))
    matches = [item for item in entries if item.get("id") != entry_id and item.get("text") == entry.get("text")]
    warnings = [item for item in summary(entries)["warnings"] if item.get("id") == entry_id]
    return render_template("entry_report.html", entry=entry, matches=matches, warnings=warnings)


@app.post("/import")
def import_file():
    upload = request.files.get("file")
    filename = (upload.filename or "") if upload else ""
    if not upload or not filename:
        flash("Choose a CSV or JSON file to import.", "error")
        return redirect(url_for("index"))
    try:
        content = upload.stream.read().decode("utf-8-sig")
        if filename.lower().endswith(".json"):
            imported, errors = import_json_text(content)
        elif filename.lower().endswith(".csv"):
            imported, errors = import_csv_text(content)
        else:
            flash("Choose a .csv or .json file.", "error")
            return redirect(url_for("index"))
        error_file = save_import_log(errors)
        entries = load_entries()
        entries[0:0] = imported
        if imported:
            save_entries(entries)
            log_action("IMPORT", f"{len(imported)} entries from {filename}")
        details = f"Imported {len(imported)} valid row(s)."
        if errors:
            details += f" {len(errors)} row/header error(s) logged to {error_file.relative_to(error_file.parents[1])}."
        flash(details, "success" if imported else "error")
    except (OSError, UnicodeDecodeError, ValueError) as error:
        flash(f"Import failed: {error}", "error")
    return redirect(url_for("index"))


@app.post("/load-demo")
def load_demo():
    try:
        entries = load_entries()
        existing_ids = {entry.get("id") for entry in entries}
        demo = [entry for entry in load_demo_entries() if entry["id"] not in existing_ids]
        entries[0:0] = demo
        save_entries(entries)
        log_action("LOAD DEMO", f"{len(demo)} new demo records")
        flash(f"Added {len(demo)} demo records. Existing entries were preserved.", "success")
    except (OSError, ValueError) as error:
        flash(f"Could not load the demo dataset: {error}", "error")
    return redirect(url_for("index"))


@app.get("/export.csv")
def export_csv():
    return Response(csv_report(safe_entries()), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=duplicate-text-report.csv"})


@app.get("/report.md")
def export_markdown():
    return Response(markdown_report(safe_entries()), mimetype="text/markdown; charset=utf-8", headers={"Content-Disposition": "attachment; filename=duplicate-text-summary.md"})


@app.get("/report.txt")
def export_text():
    return Response(text_report(safe_entries()), mimetype="text/plain; charset=utf-8", headers={"Content-Disposition": "attachment; filename=duplicate-text-audit.txt"})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
