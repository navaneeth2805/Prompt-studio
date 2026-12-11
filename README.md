# Prompt Atlas

A local application for discovering an implementation brief, customizing a private copy and tracking the project it becomes. The delivered workspace includes **200,000 imported prompts**, **250 source fields**, **200 volumes** and **20 original archives**.

## Start on Windows

1. Open this folder. If you downloaded the portable ZIP, extract the entire ZIP first.
2. Double-click **Start Prompt Atlas.cmd**. Keep the console window open.
3. Open **http://127.0.0.1:8765**. Browse without an account or use **Sign up** to save work. Choose your own account name and a password of at least 12 characters.
4. Stop the server with **Ctrl+C** in its console.

Python 3.11 or newer with SQLite FTS5 is required. The delivered version was exercised on Windows with Python 3.14.7 and SQLite 3.50.4. The app uses Python's standard library and bundled static assets. It has no package installation step, cloud account or mandatory AI service. The prebuilt catalog occupies about 1.5 GB on disk.

From PowerShell in this folder:

```powershell
python server.py
# Use another port if needed
python server.py --port 8766
```

The server listens only on the IPv4 loopback interface. Anyone with local filesystem access to the application folder can read the databases or grant roles. Protect this folder with the operating system's account permissions. The server is designed for a trusted local machine.

## Accounts

Choose **Sign up** to create a username and confirm your password. Returning users choose **Sign in**. Select your username to change your password or sign out. If you forget your password, the local operator can run `python server.py --reset-password "Your username"` from the app folder and enter a replacement at the private prompt. Password changes revoke earlier sessions.

## Try a complete workflow

1. Search for `P100001` to open the original **Agent spend anomaly detector** brief. Browse its source, related projects and export controls.
2. Sign in and open the record in **Prompt Studio**. Save a revision or customize its requirements. Compare revisions and reopen the source to see the original text.
3. Use **Start project**, then **Agent Hub** to add a build, validation or launch checklist. Finish a task and revisit the project.
4. In **Startup Studio**, save a customer problem and an experiment. In **Academy**, complete a lesson. Use **Community** to submit a project update.
5. Register a separate moderator account. From the application folder, grant it administrator access:
   
   ```powershell
   python server.py --grant-admin "Your moderator name"
   ```

   Refresh the moderator's browser session. In **Administration** review the submission and any Pro access requests. Approved Pro members can export their own project, task and venture data. The plan workflow is a local entitlement system. It does not process payments.

## Source and data inventory

The project folder for this chat started empty. An older local Prompt Atlas site contained a separate static library of 1,175 prompts. Its records were excluded from this import. The original twenty Project Prompt Studio archives were found in the user's Downloads folder under `king prompt`. Parts 2–20 contain machine-readable bodies and accompanying indexes. The first package contains ten PDF volumes without JSONL.

Part 1 contributed 10,000 PDF-extracted prompts. The importer recognizes the supplied page layout, joins continuation pages and omits repeated page furniture. Line wrapping in these bodies follows the PDF. The remaining 190,000 bodies came from JSONL. Original IDs retain their source-specific zero padding. The **100,000 startup prompts** belong to Parts 11–20 of the cumulative collection.

See [catalog-report.json](catalog-report.json) for per-volume reconciliation and [catalog-verification.json](catalog-verification.json) for the second pass over all source bodies and database integrity checks. Source-provided hash metadata is preserved separately from the calculated body digest. Some source hash fields use a different or undocumented convention.

The pasted attachment was absent from the workspace and the referenced chat did not expose its bytes. Implementation used the recoverable master directive and the prior chat's explicit six-phase summary. Exact parity with the inaccessible attachment remains unverified.

## Rebuild the catalog

The portable edition includes `catalog.sqlite3`. The source-only ZIP starts with an empty library until you import the archives. Run the importer from this folder, substituting your original archive directory:

```powershell
python catalog.py "$env:USERPROFILE\Downloads\king prompt"
```

Run `python catalog.py --help` for validation and alternate target options. Keep ZIPs together with their original filenames. Use a separate database and report path to verify a replacement collection before switching files. Existing completed volumes are checkpointed. An interrupted volume rolls back. Stop the app before replacing the catalog file.

## Data ownership, backup and restore

- `catalog.sqlite3` contains the shared source records and full-text index. Normal user edits never write to this database.
- `private/accounts.sqlite3` contains local accounts, password hashes, sessions and user work. The portable and source release scripts exclude this directory.
- `python backup.py save` creates a verified account/workspace snapshot under `backups`. It clears sessions from the copy. Keep snapshots private, since they contain password hashes and user content.
- To restore, stop the app, move the existing `private` directory to a safe location, then run `python backup.py restore "path\to\snapshot.sqlite3" private`. Restore requires a new destination database. Sign in again after restarting.
- Retain the original archives or the portable ZIP to recover the read-only catalog independently.

## Architecture and six-phase coverage

| Phase | Implemented local workflow |
| --- | --- |
| 1 · Application foundation | Responsive light/dark interface, public discovery, registration, sign-in, rotating opaque sessions and persistent private accounts. |
| 2 · Search and ingestion | Original ZIP inventory, PDF and JSONL ingestion, per-volume checkpoints, digest checks, indexed full-text prefix matching, source ID and category filtering, pagination, variants, collections and saved searches. |
| 3 · Building projects | Source-linked drafts, version history, deterministic customization, revision comparison, projects, task completion and repeatable build/validate/launch plans. |
| 4 · Venture and community | Startup edition discovery, editable venture canvases, four authored lessons, progress tracking, moderated posts and approval-based Pro exports. |
| 5 · Security and testing | Parameterized SQL, salted scrypt password hashes, hashed session tokens, CSRF tokens, origin and host checks, login throttling, escaped imported text, access checks and regression tests. |
| 6 · Operation and release | Explicit local administrator grant, moderation and plan queues, verified snapshots, Windows startup scripts, source and portable ZIP generation. |

The implementation uses a Python modular monolith with two SQLite databases and FTS5. It prioritizes offline use and a reproducible Windows startup. Account data, catalog ingestion and presentation are independent modules. Catalog queries return pages of up to 24 records. A prompt's full body is fetched when its detail page is opened.

## Optional local AI

The core planning and customization features work offline. To enable text suggestions in Studio, install an Ollama model locally, start Ollama with `OLLAMA_NO_CLOUD=1`, then set the exact local model tag in the same shell that starts Prompt Atlas:

```powershell
$env:ATLAS_OLLAMA_MODEL = "your-installed-model-tag"
python server.py
```

A user must request a suggestion. The adapter connects to the fixed loopback endpoint, checks model metadata, sends a bounded excerpt, and returns reviewable text. Live inference was unavailable on the test machine. Adapter behavior was tested with controlled local responses.

## Tests and release

All 15 Python tests passed against the delivered build. A separate headless Chrome run exercised registration, startup discovery, source details, editing a revision, project planning, lesson completion, community submission, a startup canvas, and the light/dark control. The homepage fit a 375-pixel viewport without horizontal scrolling. Browser checks used a separate temporary workspace database.

```powershell
python -m unittest discover -v
python release.py ..\Prompt-Atlas-source-new.zip
python release.py ..\Prompt-Atlas-portable-new.zip --with-catalog
```

Use a new target filename for each package. The HTTP acceptance test uses temporary accounts and the real delivered catalog. The release includes no accounts, sessions, passwords or test submissions.

## Scope and limitations

This release delivers functioning local slices across the six phases. Open production work includes PostgreSQL and concurrent-load qualification, a hardened hosted HTTP stack and TLS, email-based account recovery, team collaboration, cloud model providers, live billing, and a full accessibility audit. Search provides token-prefix and source-ID lookup ordered by source number. Typo-tolerant ranking, vector search and multilingual stemming are outside this release. The Academy has four lessons. Source-specific PDF extraction supports the supplied edition. Other publishers' layouts require a new parser. Public deployment and Git pushes were outside this build.

