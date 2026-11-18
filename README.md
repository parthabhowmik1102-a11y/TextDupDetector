# Duplicate Text Finder

Textwise is a local Python application with **both** a menu-driven terminal interface (as required by the SRS) and a browser interface. It finds exact text duplicates, validates input, stores data locally, searches and filters records, builds summaries, and supports import/export.

## Requirements

- Python 3.10 or newer
- VS Code with the Python extension
- A web browser for the browser interface
- Flask for the browser interface; the terminal interface uses only the Python standard library

## Setup on Windows

Open this project folder in VS Code, then choose **Terminal → New Terminal**. In PowerShell, run:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell blocks activation, either use a Command Prompt terminal and run `.venv\Scripts\activate.bat`, or use the venv Python directly with `.\.venv\Scripts\python.exe` in the commands below.

## Run the terminal application (SRS interface)

```powershell
python cli.py
```

The numbered menu supports adding entries, searching and paginating results, summaries and warnings, CSV/JSON import, Markdown/text/CSV reports, status updates, and loading the 36-record demo dataset. Enter `0` to exit. Your records are stored in `data/entries.json` and survive restarts.

## Run the browser application

In a second VS Code terminal, run:

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Keep that terminal running while you use the site. Press **Ctrl+C** to stop the server.

## Demo and validation walkthrough

1. Start either interface and choose **Load 36-record demo dataset** (menu option 7 or the browser button). It preserves existing records and won’t add the same demo IDs twice.
2. Add a blank record to see required-field validation, then add a valid entry with a past deadline to see the overdue warning.
3. Use the search and category/status filters, then review duplicate markers and the summary metrics.
4. Import a CSV with the required `text` header. Invalid rows are skipped and details are written to `reports/latest_import_errors.txt`.
5. Export the Markdown summary, plain-text audit report, and CSV report.
6. Stop and restart the app to confirm entries remain saved.

## Data fields and warning rules

Each entry has text, category, status, creation time, and optional deadline, numeric value, and critical upper limit. Duplicate matching is exact (case and whitespace sensitive). A deadline earlier than today warns unless the entry is Reviewed or Archived. A value above its own critical limit warns. Numeric anomalies use the 1.5×IQR rule once there are at least four numeric values. The summary includes averages, status/category counts, duplicate totals, and a comparison of the latest seven days with the previous seven days.

CSV imports require a `text` column. Supported optional columns are `id`, `category`, `status`, `created_at`, `deadline`, `value`, and `critical_limit`; malformed rows get line-specific errors. JSON import accepts a list of entry objects using those fields. `data/entries.json` is the persistent store, and `data/audit.log` records changes. If the JSON store is corrupt, the app preserves a timestamped backup and initializes a clean store.
