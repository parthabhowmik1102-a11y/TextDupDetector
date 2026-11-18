"""Menu-driven terminal interface for the Duplicate Text Finder."""
from __future__ import annotations

import sys
from pathlib import Path

from core import (
    REPORT_DIR, STATUSES, csv_report, duplicate_ids, import_csv_text, import_json_text,
    load_demo_entries, load_entries, log_action, markdown_report, save_entries,
    save_import_log, search_entries, summary, text_report, validate_entry,
)


def prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    return input(f"{label}{suffix}: ") or default


def print_entries(entries: list[dict], page_size: int = 10, all_entries: list[dict] | None = None) -> None:
    if not entries:
        print("No entries found.")
        return
    ids = duplicate_ids(all_entries if all_entries is not None else entries)
    pages = (len(entries) + page_size - 1) // page_size
    for page in range(pages):
        print(f"\n{'ID':12} | {'TEXT':43} | CATEGORY       | STATUS   | DUE        | VALUE")
        print("-" * 109)
        for entry in entries[page * page_size:(page + 1) * page_size]:
            text = entry.get("text", "").replace("\n", " ")
            text = (text[:45] + "…") if len(text) > 46 else text
            marker = " *DUPLICATE*" if entry.get("id") in ids else ""
            print(f"{entry.get('id','')[:12]:12} | {text:43.43} | {entry.get('category','')[:14]:14} | {entry.get('status','')[:8]:8} | {entry.get('deadline','') or '-':10} | {entry.get('value','')}{marker}")
        if page + 1 < pages:
            input(f"Page {page + 1}/{pages} — press Enter for next page")


def add_entry() -> None:
    values = {
        "text": prompt("Text (required)"),
        "category": prompt("Category", "General"),
        "status": prompt("Status (Active/Reviewed/Archived)", "Active"),
        "deadline": prompt("Deadline YYYY-MM-DD (optional)"),
        "value": prompt("Numeric value for average/anomaly checks (optional)"),
        "critical_limit": prompt("Critical upper limit (optional)"),
    }
    entry, errors = validate_entry(values)
    if errors:
        print("Entry was not saved:")
        for error in errors:
            print(f"  - {error}")
        return
    entries = load_entries()
    entries.insert(0, entry)
    save_entries(entries)
    log_action("ADD", entry["text"][:100])
    print("Entry saved.")


def browse_entries() -> None:
    all_entries = load_entries()
    query = prompt("Keyword (blank for any)")
    category = prompt("Category (blank for any)")
    status = prompt("Status (blank for any)")
    only_duplicates = prompt("Only duplicates? y/N", "N").strip().lower() == "y"
    print_entries(search_entries(all_entries, query, category, status, only_duplicates), all_entries=all_entries)


def show_summary() -> None:
    entries = load_entries()
    data = summary(entries)
    print("\nEXECUTIVE SUMMARY")
    print(f"Total entries: {data['total']}")
    print(f"Exact duplicate entries / groups: {data['duplicate_entries']} / {data['duplicate_groups']}")
    print(f"Average text length: {data['average_text_length']} characters")
    print(f"Average numeric value: {data['average_value'] if data['average_value'] is not None else 'No numeric values'}")
    print(f"Last 7 days: {data['recent_7_days']} entries; previous 7 days: {data['previous_7_days']} ({data['recent_trend']})")
    print(f"  Previous: {'#' * min(40, data['previous_7_days'])} ({data['previous_7_days']})")
    print(f"  Recent:   {'#' * min(40, data['recent_7_days'])} ({data['recent_7_days']})")
    print("Status counts: " + ", ".join(f"{key}={value}" for key, value in data["status_counts"].items()))
    print("Categories: " + (", ".join(f"{key}={value}" for key, value in data["category_counts"].items()) or "none"))
    print("Warnings:")
    if not data["warnings"]:
        print("  None")
    for warning in data["warnings"]:
        print(f"  [{warning['kind']}] {warning['text']}: {warning['detail']}")


def import_file() -> None:
    path = Path(prompt("CSV or JSON file path" )).expanduser()
    try:
        content = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() == ".csv":
            imported, errors = import_csv_text(content)
        elif path.suffix.lower() == ".json":
            imported, errors = import_json_text(content)
        else:
            print("Choose a .csv or .json file.")
            return
        report_path = save_import_log(errors)
        if imported:
            entries = load_entries()
            entries[0:0] = imported
            save_entries(entries)
            log_action("IMPORT", f"{len(imported)} rows from {path.name}")
        print(f"Imported {len(imported)} valid row(s); {len(errors)} row/header error(s).")
        if report_path:
            print(f"Detailed error log: {report_path}")
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(f"Import failed: {error}")


def export_reports() -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    entries = load_entries()
    (REPORT_DIR / "executive_summary.md").write_text(markdown_report(entries), encoding="utf-8")
    (REPORT_DIR / "audit_report.txt").write_text(text_report(entries), encoding="utf-8")
    (REPORT_DIR / "entries.csv").write_text(csv_report(entries), encoding="utf-8-sig", newline="")
    print(f"Reports saved in: {REPORT_DIR}")


def update_status() -> None:
    entries = load_entries()
    print_entries(entries)
    entry_id = prompt("Entry ID to update")
    target = next((entry for entry in entries if entry.get("id") == entry_id), None)
    if not target:
        print("Entry ID not found.")
        return
    status = prompt("New status (Active/Reviewed/Archived)")
    if status not in STATUSES:
        print("Invalid status. No change made.")
        return
    target["status"] = status
    save_entries(entries)
    log_action("STATUS", f"{entry_id} -> {status}")
    print("Status updated.")


def load_demo() -> None:
    entries = load_entries()
    existing = {entry.get("id") for entry in entries}
    demo = [entry for entry in load_demo_entries() if entry["id"] not in existing]
    entries[0:0] = demo
    save_entries(entries)
    log_action("LOAD DEMO", f"{len(demo)} demo records")
    print(f"Added {len(demo)} demo records. Existing data was preserved.")


def main() -> None:
    print("\nTEXTWISE — DUPLICATE TEXT FINDER")
    print("Local records, exact duplicate checks, summaries, and warnings")
    actions = {
        "1": ("Add an entry", add_entry),
        "2": ("Search / list entries", browse_entries),
        "3": ("Executive summary and warnings", show_summary),
        "4": ("Import CSV or JSON", import_file),
        "5": ("Export Markdown / text / CSV reports", export_reports),
        "6": ("Update entry status", update_status),
        "7": ("Load 36-record demo dataset", load_demo),
    }
    while True:
        print("\n" + "\n".join(f"{key}. {label}" for key, (label, _) in actions.items()))
        print("0. Exit")
        choice = input("Select an option: ").strip()
        if choice == "0":
            print("Goodbye. Your records are saved locally.")
            break
        action = actions.get(choice)
        if not action:
            print("Choose a menu number from 0 to 7.")
            continue
        try:
            action[1]()
        except (OSError, ValueError) as error:
            print(f"That operation could not be completed: {error}")
        input("\nPress Enter to return to the menu...")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nExiting. Your saved records are preserved.")
        sys.exit(0)
