"""Shared records, persistence, validation, import, and reporting for Textwise."""
from __future__ import annotations

import csv
import json
import math
import io
import shutil
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "entries.json"
ANALYSIS_FILE = DATA_DIR / "analyses.json"
AUDIT_FILE = DATA_DIR / "audit.log"
REPORT_DIR = ROOT / "reports"
STATUSES = ("Active", "Reviewed", "Archived")
CSV_FIELDS = ("id", "text", "category", "status", "created_at", "deadline", "value", "critical_limit")
WORD_PATTERN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|[\r\n]+")


def load_entries() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DATA_FILE.exists():
        save_entries([])
        return []
    try:
        payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
            raise ValueError("Saved data must be a JSON list of entry objects.")
        normalized = []
        seen_ids = set()
        for number, row in enumerate(payload, start=1):
            identifier = row.get("id")
            entry, errors = validate_entry(row, entry_id=str(identifier) if identifier else None, created_at=row.get("created_at"))
            if errors:
                raise ValueError(f"Saved record {number} is invalid: {'; '.join(errors)}")
            if entry["id"] in seen_ids:
                raise ValueError(f"Saved record {number} repeats an entry ID.")
            seen_ids.add(entry["id"])
            normalized.append(entry)
        return normalized
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        backup = DATA_FILE.with_name(f"entries-corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json.bak")
        shutil.copy2(DATA_FILE, backup)
        save_entries([])
        log_action("RECOVERY", f"Invalid JSON preserved at {backup.name}; clean data file initialized")
        return []
    return payload


def save_entries(entries: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = DATA_FILE.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(DATA_FILE)


def load_analyses() -> list[dict]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not ANALYSIS_FILE.exists():
        save_analyses([])
        return []
    try:
        payload = json.loads(ANALYSIS_FILE.read_text(encoding="utf-8"))
        if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
            raise ValueError("Analysis history must be a list of records.")
        return payload
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        backup = ANALYSIS_FILE.with_name(f"analyses-corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json.bak")
        shutil.copy2(ANALYSIS_FILE, backup)
        save_analyses([])
        log_action("RECOVERY", f"Analysis history backed up to {backup.name}")
        return []


def save_analyses(analyses: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = ANALYSIS_FILE.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(analyses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(ANALYSIS_FILE)


def analyse_text(text: str, title: str = "Untitled analysis") -> dict:
    """Count repeated sentence units and words, retaining readable context."""
    sentences = [part.strip() for part in SENTENCE_SPLIT.split(text) if part.strip()]
    word_matches = list(WORD_PATTERN.finditer(text))
    words = [match.group(0).casefold() for match in word_matches]

    sentence_groups: dict[str, dict] = {}
    for sentence in sentences:
        key = " ".join(token.casefold() for token in WORD_PATTERN.findall(sentence))
        if not key:
            continue
        group = sentence_groups.setdefault(key, {"sentence": sentence, "count": 0})
        group["count"] += 1
    repeated_sentences = [group for group in sentence_groups.values() if group["count"] > 1]
    repeated_sentences.sort(key=lambda group: (-group["count"], group["sentence"].casefold()))

    word_counts = Counter(words)
    repeated_words = []
    for word, count in sorted(word_counts.items(), key=lambda item: (-item[1], item[0])):
        if count < 2:
            continue
        contexts = []
        for sentence in sentences:
            if word in {token.casefold() for token in WORD_PATTERN.findall(sentence)} and sentence not in contexts:
                contexts.append(sentence)
        repeated_words.append({"word": word, "count": count, "extra_repetitions": count - 1, "contexts": contexts[:8]})

    return {
        "id": uuid4().hex[:12],
        "title": title.strip() or "Untitled analysis",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "text": text,
        "character_count": len(text),
        "word_count": len(words),
        "sentence_count": len(sentences),
        "repeated_word_count": len(repeated_words),
        "repeated_word_occurrences": sum(item["count"] for item in repeated_words),
        "word_extra_repetitions": sum(item["extra_repetitions"] for item in repeated_words),
        "repeated_sentence_count": len(repeated_sentences),
        "repeated_sentence_occurrences": sum(item["count"] for item in repeated_sentences),
        "sentence_extra_repetitions": sum(item["count"] - 1 for item in repeated_sentences),
        "repeated_sentences": repeated_sentences,
        "repeated_words": repeated_words,
    }


def log_action(action: str, detail: str = "") -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    with AUDIT_FILE.open("a", encoding="utf-8") as stream:
        stream.write(f"{stamp}\t{action}\t{detail.replace(chr(10), ' ')}\n")


def parse_optional_number(value: object, label: str) -> tuple[float | None, str | None]:
    raw = "" if value is None else str(value).strip()
    if not raw:
        return None, None
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None, f"{label} must be a number."
    if not math.isfinite(number):
        return None, f"{label} must be a finite number."
    return number, None


def validate_entry(values: dict, *, entry_id: str | None = None, created_at: str | None = None) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    raw_text = values.get("text", "")
    if raw_text is not None and not isinstance(raw_text, str):
        errors.append("text must be plain text")
    text = "" if raw_text is None else str(raw_text)
    if values.get("category") is not None and not isinstance(values.get("category"), str):
        errors.append("category must be text")
    if values.get("status") is not None and not isinstance(values.get("status"), str):
        errors.append("status must be text")
    category = str(values.get("category") or "General").strip() or "General"
    status = str(values.get("status") or "Active").strip() or "Active"
    if not text.strip():
        errors.append("text is required and cannot be blank")
    if len(text) > 10000:
        errors.append("text must be 10,000 characters or fewer")
    if len(category) > 80:
        errors.append("category must be 80 characters or fewer")
    if status not in STATUSES:
        errors.append("status must be Active, Reviewed, or Archived")
    deadline = str(values.get("deadline", "")).strip()
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError:
            errors.append("deadline must use YYYY-MM-DD format")
    value, value_error = parse_optional_number(values.get("value"), "value")
    limit, limit_error = parse_optional_number(values.get("critical_limit"), "critical_limit")
    if value_error:
        errors.append(value_error)
    if limit_error:
        errors.append(limit_error)
    if limit is not None and value is None:
        errors.append("value is required when critical_limit is supplied")
    created_input = created_at if created_at is not None else values.get("created_at")
    if created_input is not None and not isinstance(created_input, str):
        errors.append("created_at must be text in ISO date/time format")
        created_at = None
    else:
        created_at = created_input.strip() if created_input else None
    if created_at:
        try:
            datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        except ValueError:
            errors.append("created_at must be a valid ISO date/time")
    if errors:
        return None, errors
    return {
        "id": entry_id or uuid4().hex[:12],
        "text": text,
        "category": category,
        "status": status,
        "created_at": created_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "deadline": deadline,
        "value": value,
        "critical_limit": limit,
    }, []


def duplicate_ids(entries: list[dict]) -> set[str]:
    counts = Counter(e.get("text", "") for e in entries)
    return {e.get("id", "") for e in entries if counts[e.get("text", "")] > 1}


def search_entries(entries: list[dict], query: str = "", category: str = "", status: str = "", duplicates_only: bool = False) -> list[dict]:
    result = entries
    needle = query.casefold().strip()
    if needle:
        result = [e for e in result if needle in e.get("text", "").casefold() or needle in e.get("category", "").casefold()]
    if category:
        result = [e for e in result if e.get("category") == category]
    if status:
        result = [e for e in result if e.get("status") == status]
    if duplicates_only:
        ids = duplicate_ids(entries)
        result = [e for e in result if e.get("id") in ids]
    return result


def warnings_for(entries: list[dict], today: date | None = None) -> list[dict]:
    today = today or date.today()
    warnings: list[dict] = []
    numbers = [e["value"] for e in entries if isinstance(e.get("value"), (int, float))]
    lower = upper = None
    if len(numbers) >= 4:
        ordered = sorted(numbers)
        mid = len(ordered) // 2
        lower_half = ordered[:mid]
        upper_half = ordered[mid:] if len(ordered) % 2 == 0 else ordered[mid + 1:]
        q1 = lower_half[len(lower_half) // 2] if len(lower_half) % 2 else mean(lower_half[len(lower_half)//2-1:len(lower_half)//2+1])
        q3 = upper_half[len(upper_half) // 2] if len(upper_half) % 2 else mean(upper_half[len(upper_half)//2-1:len(upper_half)//2+1])
        spread = q3 - q1
        lower, upper = q1 - 1.5 * spread, q3 + 1.5 * spread
    for entry in entries:
        label = entry.get("text", "")[:90]
        due = entry.get("deadline", "")
        if due and entry.get("status") not in ("Reviewed", "Archived"):
            try:
                if date.fromisoformat(due) < today:
                    warnings.append({"id": entry.get("id"), "kind": "Overdue", "detail": f"Deadline was {due}", "text": label})
            except ValueError:
                warnings.append({"id": entry.get("id"), "kind": "Invalid deadline", "detail": f"Cannot parse {due}", "text": label})
        value, limit = entry.get("value"), entry.get("critical_limit")
        if isinstance(value, (int, float)) and isinstance(limit, (int, float)) and value > limit:
            warnings.append({"id": entry.get("id"), "kind": "Critical limit", "detail": f"Value {value:g} exceeds limit {limit:g}", "text": label})
        if lower is not None and isinstance(value, (int, float)) and (value < lower or value > upper):
            warnings.append({"id": entry.get("id"), "kind": "Anomaly", "detail": f"Value {value:g} is outside the IQR range {lower:g} to {upper:g}", "text": label})
    return warnings


def summary(entries: list[dict], today: date | None = None) -> dict:
    today = today or date.today()
    counts = Counter(e.get("text", "") for e in entries)
    numeric = [e["value"] for e in entries if isinstance(e.get("value"), (int, float))]
    current_start = today - timedelta(days=6)
    previous_start = today - timedelta(days=13)
    def in_window(entry: dict, start: date, end: date) -> bool:
        try:
            created = datetime.fromisoformat(entry.get("created_at", "").replace("Z", "+00:00")).date()
            return start <= created <= end
        except (ValueError, TypeError):
            return False
    recent = sum(in_window(e, current_start, today) for e in entries)
    prior = sum(in_window(e, previous_start, current_start - timedelta(days=1)) for e in entries)
    scale = max(recent, prior, 1)
    return {
        "total": len(entries),
        "duplicate_entries": sum(1 for e in entries if counts[e.get("text", "")] > 1),
        "duplicate_groups": sum(1 for n in counts.values() if n > 1),
        "average_text_length": round(mean([len(e.get("text", "")) for e in entries]), 1) if entries else 0,
        "average_value": round(mean(numeric), 2) if numeric else None,
        "status_counts": {status: sum(e.get("status") == status for e in entries) for status in STATUSES},
        "category_counts": dict(Counter(e.get("category", "General") for e in entries).most_common()),
        "recent_7_days": recent,
        "previous_7_days": prior,
        "recent_bar": round(recent / scale * 100),
        "previous_bar": round(prior / scale * 100),
        "recent_trend": "up" if recent > prior else "down" if recent < prior else "steady",
        "warnings": warnings_for(entries, today),
    }


def import_csv_text(content: str) -> tuple[list[dict], list[str]]:
    imported: list[dict] = []
    errors: list[str] = []
    try:
        reader = csv.DictReader(io.StringIO(content, newline=""), strict=True)
        headers = reader.fieldnames or []
        if not headers or "text" not in headers:
            return [], ["Header: required column 'text' is missing."]
        if len(headers) != len(set(headers)):
            return [], ["Header: duplicate column names are not allowed."]
        allowed = set(CSV_FIELDS)
        unknown = [name for name in headers if name not in allowed]
        if unknown:
            return [], [f"Header: unsupported column(s): {', '.join(unknown)}."]
        for row_number, row in enumerate(reader, start=2):
            if None in row:
                errors.append(f"Row {row_number}: has more values than the header.")
                continue
            if not any((value or "").strip() for value in row.values()):
                continue
            entry, row_errors = validate_entry(row, created_at=(row.get("created_at") or None))
            if row_errors:
                errors.append(f"Row {row_number}: {'; '.join(row_errors)}")
            else:
                imported.append(entry)
    except csv.Error as error:
        errors.append(f"CSV parse error: {error}")
    return imported, errors


def import_json_text(content: str) -> tuple[list[dict], list[str]]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as error:
        return [], [f"JSON parse error on line {error.lineno}: {error.msg}"]
    if not isinstance(payload, list):
        return [], ["JSON import must be a list of entry objects."]
    imported, errors = [], []
    for number, row in enumerate(payload, start=1):
        if not isinstance(row, dict):
            errors.append(f"Record {number}: must be an object.")
            continue
        unknown = set(row) - set(CSV_FIELDS)
        if unknown:
            errors.append(f"Record {number}: unsupported field(s): {', '.join(sorted(unknown))}.")
            continue
        entry, row_errors = validate_entry(row, entry_id=str(row.get("id") or uuid4().hex[:12]), created_at=row.get("created_at"))
        if row_errors:
            errors.append(f"Record {number}: {'; '.join(row_errors)}")
        else:
            imported.append(entry)
    return imported, errors


def save_import_log(errors: list[str]) -> Path | None:
    if not errors:
        return None
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / "latest_import_errors.txt"
    path.write_text("CSV/JSON import validation report\n" + "\n".join(errors) + "\n", encoding="utf-8")
    return path


def csv_report(entries: list[dict]) -> str:
    import io
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows({field: e.get(field, "") for field in CSV_FIELDS} for e in entries)
    return output.getvalue()


def markdown_report(entries: list[dict]) -> str:
    stats = summary(entries)
    lines = ["# Duplicate Text Finder - Executive Summary", "", f"Generated: {datetime.now().astimezone().isoformat(timespec='minutes')}", "", "## Overview", "", f"- Total entries: {stats['total']}", f"- Duplicate entries: {stats['duplicate_entries']}", f"- Duplicate groups: {stats['duplicate_groups']}", f"- Average text length: {stats['average_text_length']} characters", f"- Average numeric value: {stats['average_value'] if stats['average_value'] is not None else 'No numeric values'}", f"- Last 7 days vs previous 7 days: {stats['recent_7_days']} vs {stats['previous_7_days']} ({stats['recent_trend']})", "", "## Status counts", ""]
    lines += [f"- {key}: {value}" for key, value in stats["status_counts"].items()]
    lines += ["", "## Warnings", ""]
    lines += [f"- **{w['kind']}** — {w['text']}: {w['detail']}" for w in stats["warnings"]] or ["- None"]
    lines += ["", "## Entries", "", "| Text | Category | Status | Deadline | Value | Limit |", "|---|---|---|---|---:|---:|"]
    for e in entries:
        safe = str(e.get("text", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {safe} | {e.get('category','')} | {e.get('status','')} | {e.get('deadline','')} | {e.get('value','')} | {e.get('critical_limit','')} |")
    return "\n".join(lines) + "\n"


def text_report(entries: list[dict]) -> str:
    stats = summary(entries)
    lines = ["DUPLICATE TEXT FINDER - EXECUTIVE SUMMARY", "=" * 44, f"Generated: {datetime.now().astimezone().isoformat(timespec='minutes')}", f"Total entries: {stats['total']}", f"Duplicate entries/groups: {stats['duplicate_entries']} / {stats['duplicate_groups']}", f"Average text length: {stats['average_text_length']} characters", f"Average numeric value: {stats['average_value']}", f"Last 7 days / prior 7 days: {stats['recent_7_days']} / {stats['previous_7_days']} ({stats['recent_trend']})", "", "STATUS COUNTS"]
    lines.extend(f"  {k}: {v}" for k, v in stats["status_counts"].items())
    lines.extend(["", "WARNINGS"])
    lines.extend(f"  [{w['kind']}] {w['text']} — {w['detail']}" for w in stats["warnings"])
    if not stats["warnings"]:
        lines.append("  None")
    lines.extend(["", "AUDIT LOG"])
    lines.extend(AUDIT_FILE.read_text(encoding="utf-8").splitlines() if AUDIT_FILE.exists() else ["  No actions recorded yet."])
    return "\n".join(lines) + "\n"


def load_demo_entries() -> list[dict]:
    source = ROOT / "sample_data.csv"
    imported, errors = import_csv_text(source.read_text(encoding="utf-8-sig"))
    if errors:
        raise ValueError("The bundled demo dataset is invalid: " + "; ".join(errors))
    # Stable identifiers make this safe to load more than once.
    for index, entry in enumerate(imported, start=1):
        entry["id"] = f"demo-{index:03d}"
        entry["created_at"] = (datetime.now(timezone.utc) - timedelta(days=(index * 3) % 21)).isoformat(timespec="seconds")
        if index % 8 == 0:
            entry["deadline"] = (date.today() - timedelta(days=index % 4 + 1)).isoformat()
            entry["status"] = "Active"
        elif index % 8 == 1:
            entry["deadline"] = (date.today() + timedelta(days=7 + index % 9)).isoformat()
    return imported
