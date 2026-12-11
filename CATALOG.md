# Prompt catalog

The delivered database contains **200,000 unique source prompts in 250 categories**. Numeric IDs cover 1 through 200,000 without gaps. Original ID spellings, including zero padding, remain in the records. All 20 ZIP packages from the local `Downloads/king prompt` directory contributed ten volumes each. The older standalone editions overlap with this collection and were excluded.

| Package group | Source used for prompt bodies | Unique prompts |
| --- | --- | ---: |
| 10K edition, part 1 | Text objects from 10 ReportLab PDF volumes | 10,000 |
| 50K edition, parts 2–5 | 40 JSONL volumes | 40,000 |
| 100K edition, parts 6–10 | 50 JSONL volumes | 50,000 |
| 200K edition, parts 11–20 | 100 JSONL volumes | 100,000 |

The import report records archive inventory, member paths, source fingerprints, unique counts, duplicates, elapsed processing time per volume, and category distribution. The separate verification report records a fresh extraction of every body, title, ID, and category against the saved records, comparison of each independent UTF-8 SHA-256, SQLite integrity checks, and FTS index consistency. All 200,000 bodies passed. There were zero rejected volumes and zero duplicates in these packages.

The PDFs in the first package use a specific selectable-text layout. The importer recognizes the source banner, original ID, category, product type, title, and continuation heading. It retains each body line in reading order across pages and omits page furniture and index listings. The 190 JSONL volumes retain the exact decoded prompt string. All 190,000 companion CSV rows have been joined by original ID and archive. Source metadata and the computed UTF-8 digest are available through the detail API. Of the 190,000 JSONL records, 40,000 publisher-supplied hashes match the UTF-8 hash of the prompt field. For the other 150,000, the publisher's hashing convention is unverified. Both values are preserved. Exact string comparison with the original JSONL succeeded for all 190,000.

## Rebuild and verify on Windows

Run the commands from the directory containing `catalog.py`. The delivered database is ready to use. To rebuild independently, allocate at least 3 GiB free in the destination folder and use a fresh database path.

```powershell
python catalog.py "$env:USERPROFILE\Downloads\king prompt" --db rebuilt.sqlite3 --report rebuilt-import.json
python catalog.py "$env:USERPROFILE\Downloads\king prompt" --db rebuilt.sqlite3 --verify --report rebuilt-verification.json
python -m unittest test_catalog -v
```

The automated catalog tests exercise the delivered database read-only. They use copies of a genuine prompt in temporary databases for write, restart, rollback, and quarantine checks. The second command above verifies the rebuilt database and loads its companion CSV metadata; it can also be repeated on an existing database.

Import transactions commit one validated volume at a time. Restart the same command after an interruption. Completed volumes with matching ZIP member CRC and uncompressed length are skipped. Changed sources and conflicting IDs abort that volume. Filenames are validated, sizes are bounded, and ZIPs are read without extracting files to disk. `--dry-run` performs a full import into a temporary database and writes a separate report.

## Additional files

Use `python catalog.py PATH --db catalog.sqlite3` to import one UTF-8 file. Records require a nonempty `title`, an original `id` in the form P followed by 1–9 digits, and a nonempty `prompt` or `body`. `field` or `category` sets the category. Optional `format`, `concept`, `idea`, and `mastery` populate list views. Other fields survive in metadata. Unavailable classifications appear as Unclassified.

- JSON accepts an object or an array. JSONL uses one object per line.
- CSV uses the same column names. Metadata-only rows are skipped and counted in the standalone import report.
- Markdown and plain text accept one record per file. The first line is a JSON object containing the original ID, title, and optional metadata. A blank line separates it from the complete body, which is preserved with its original line endings.

The standalone file size limit is 32 MiB. Distinct, stable filenames identify imported sources. Malformed standalone files roll back as a unit and receive a quarantine report. Each standalone source gets its own checkpoint. Roll back a source only when you intend to remove its records, using `python catalog.py SOURCE_FILENAME --db DATABASE_PATH --rollback`. Close the application before administrative maintenance and back up first. A rollback may leave existing user bookmarks pointing to a removed prompt until reimport.

## Search and operating limits

SQLite FTS5 indexes IDs, titles, categories, concepts, formats, mastery tracks, and full bodies. Up to eight prefix terms are combined with AND. The query can also filter by an exact category. Exact numeric source-ID lookups accept different zero padding. Results are ordered by original numeric ID and returned in pages of 24. The current catalog database occupies about 1.43 GB (decimal).

On this machine, five sequential queries per case against the imported collection gave median request-function times of 34.4 ms for the unfiltered first page, 1.4 ms for ID P200000, 6.7 ms for “quantum” (1,500 results), 37.7 ms for “agent anomaly” (4,480 results), and 1.8 ms for the AI agent economics category. These measurements include SQLite reads and Python result construction, with a warm filesystem cache. Network and browser rendering time were outside the measurement.

The importer targets these archive editions and their known PDF layout. Arbitrary PDFs, scanned documents, OCR, typo correction, semantic ranking, cursor-based pagination, and distributed indexing require further implementation. The verification pass reuses the source decoder and validates every decoded content value; independent visual proofreading of all 10,000 PDF-derived prompts has not been performed. The source collection consists of implementation briefs. Source-provided claims about products or markets have not been independently validated.
