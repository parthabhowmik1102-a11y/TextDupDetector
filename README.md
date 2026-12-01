# Duplicate Text Finder

Textwise is a local Python application with a menu-driven terminal interface and a browser interface. The browser app has three sections: Dashboard, Workbench, and Completed List. The Workbench analyzes pasted text or UTF-8 `.txt` files, counting repeated words and repeated sentences, their total appearances and extra repetitions, and sentence context for repeated words.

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

The numbered menu supports adding entries, searching and paginating results, summaries and warnings, CSV/JSON import, Markdown/text/CSV reports, status updates, and loading the 36-record demo dataset. Enter `0` to exit. Reference records are stored in `data/entries.json`; browser text analyses are stored in `data/analyses.json`. On the Dashboard, each saved reference record has a **View report** link for its details, duplicate matches, and warnings.

## Run the browser application

In a second VS Code terminal, run:

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Use the top navigation to switch between Dashboard, Workbench, and Completed List. Paste text or upload a UTF-8 `.txt` file in Workbench; the results are saved automatically. Keep that terminal running while you use the site. Press **Ctrl+C** to stop the server.

## Demo and validation walkthrough

1. Open Workbench, paste a paragraph containing a repeated sentence and repeated words, or upload a UTF-8 `.txt` file.
2. Select **Analyze repetitions** to see repeated sentence groups, repeated words, occurrence totals, extra repetitions, and sentence context.
3. Open **Completed List** to revisit or remove saved analyses; the Dashboard shows recent analyses and totals.
4. Open the Dashboard's **Record data, imports, and reports** panel to import CSV/JSON records, load the 36-record demo dataset, or export CSV, Markdown, and text reports.
5. Stop and restart the app to confirm analyses remain in `data/analyses.json`.

## Data fields and warning rules

Repeated word matching ignores capitalization. A word is repeated when it appears more than once; the extra repetition count is total appearances minus one. Sentence matching ignores case and punctuation, and the report shows both repeated sentence groups and extra occurrences. Each repeated word includes the sentences where it appears.

Reference records have text, category, status, creation time, and optional deadline, numeric value, and critical upper limit. Duplicate matching is exact (case and whitespace sensitive). A deadline earlier than today warns unless the entry is Reviewed or Archived. A value above its own critical limit warns. Numeric anomalies use the 1.5×IQR rule once there are at least four numeric values. The summary includes averages, status/category counts, duplicate totals, and a comparison of the latest seven days with the previous seven days.

CSV imports require a `text` column. Supported optional columns are `id`, `category`, `status`, `created_at`, `deadline`, `value`, and `critical_limit`; malformed rows get line-specific errors. JSON import accepts a list of entry objects using those fields. `data/entries.json` is the persistent store, and `data/audit.log` records changes. If the JSON store is corrupt, the app preserves a timestamped backup and initializes a clean store.
