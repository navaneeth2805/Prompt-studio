"""Original Prompt Studio catalog and offline, resumable volume importer."""
import argparse
import base64
import csv
import hashlib
import io
import json
import re
import sqlite3
import tempfile
import time
import zipfile
import zlib
from contextlib import closing
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
DB = ROOT / "catalog.sqlite3"
SIZE = 24
FIELDS = "id,title,category,format,concept,mastery,source,volume"
LIMIT = 32 * 1024 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS prompts(
 number INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, category TEXT NOT NULL,
 format TEXT, concept TEXT, mastery TEXT, source TEXT NOT NULL, volume TEXT NOT NULL,
 metadata TEXT NOT NULL, body TEXT NOT NULL, digest TEXT NOT NULL UNIQUE);
CREATE INDEX IF NOT EXISTS by_category ON prompts(category,number);
CREATE INDEX IF NOT EXISTS by_volume ON prompts(source,volume);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(id,title,category,concept,format,mastery,body,
 content='prompts',content_rowid='number',detail=none,columnsize=0);
CREATE TABLE IF NOT EXISTS volumes(source TEXT,volume TEXT,fingerprint TEXT, records INTEGER,
 duplicates INTEGER,seconds REAL,PRIMARY KEY(source,volume));
CREATE TABLE IF NOT EXISTS source_index(number INTEGER PRIMARY KEY,metadata TEXT NOT NULL);
"""


def connect(path=None):
    db = sqlite3.connect(path or DB, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def search(q="", category="", page=1):
    page = max(1, min(int(page), 100000))
    where, params = [], []
    terms = re.findall(r"[^\W_]+", str(q)[:160], re.UNICODE)[:8]
    if q.strip() and not terms:
        return {"items": [], "total": 0, "page": page}
    if re.fullmatch(r"[pP]\d+", q.strip()):
        where.append("number = ?")
        params.append(int(q.strip()[1:]) if len(q.strip()) < 12 else -1)
    elif terms:
        where.append("number IN (SELECT rowid FROM words WHERE words MATCH ?)")
        params.append(" AND ".join('"' + term + '"*' for term in terms))
    if category:
        where.append("category=?")
        params.append(category)
    clause = " WHERE " + " AND ".join(where) if where else ""
    with closing(connect()) as db:
        total = db.execute("SELECT count(*) FROM prompts" + clause, params).fetchone()[0]
        items = db.execute("SELECT " + FIELDS + " FROM prompts" + clause +
                           " ORDER BY number LIMIT ? OFFSET ?", [*params, SIZE, (page-1)*SIZE])
        return {"items": [dict(r) for r in items], "total": total, "page": page}


def detail(id):
    with closing(connect()) as db:
        row = db.execute("SELECT " + FIELDS + ",metadata,body,digest FROM prompts WHERE id=?",
                         (id,)).fetchone()
        index = db.execute("SELECT metadata FROM source_index WHERE number=(SELECT number FROM prompts WHERE id=?)",
                           (id,)).fetchone()
    if row:
        result = dict(row)
        result["metadata"] = json.loads(result["metadata"])
        if index:
            result["metadata"]["source_csv"] = json.loads(index[0])
        return result


def stats():
    with closing(connect()) as db:
        categories = [dict(r) for r in db.execute(
            "SELECT category name,count(*) count FROM prompts GROUP BY category ORDER BY count DESC,name")]
        volumes = db.execute("SELECT count(*),count(DISTINCT CASE WHEN source LIKE '%.zip' THEN source END) FROM volumes").fetchone()
    return {"total": sum(r["count"] for r in categories), "categories": categories,
            "volumes": volumes[0], "archives": volumes[1]}


LITERAL = re.compile(rb"\(((?:[^()\\]|\\.)*)\) Tj")
ESCAPE = re.compile(rb"\\([0-7]{1,3}|.)")


def pdf_text(literal):
    def unescape(match):
        c = match[1]
        if c[0] in b"01234567":
            return bytes([int(c, 8) % 256])
        return {b"n": b"\n", b"t": b"\t", b"r": b"\r", b"f": b"\f", b"b": b"\b"}.get(c, c)
    return ESCAPE.sub(unescape, literal).decode("cp1252")


def pdf_records(data):
    """Read the known ReportLab 10K edition. Fail closed on unknown structure."""
    if b"ReportLab" not in data[:256]:
        raise ValueError("Unsupported PDF generator")
    streams = re.finditer(rb"/Filter \[ /ASCII85Decode /FlateDecode \] /Length (\d+)\s*>>\s*stream\r?\n", data)
    current, lines = None, []
    for page, match in enumerate(streams, 1):
        start = match.end()
        raw = data[start:start + int(match[1])]
        decoder = zlib.decompressobj()
        decoded = decoder.decompress(base64.a85decode(raw, adobe=True), 150000)
        if not decoder.eof:
            raise ValueError("Oversized or incomplete PDF page")
        # The body is a single text object, with header and footer in separate objects.
        chunks = decoded.split(b"\n")
        text = [pdf_text(v) for v in LITERAL.findall(decoded)]
        if decoded.count(b") Tj") != len(text):
            raise ValueError(f"Unsupported PDF string syntax on page {page}")
        if len(text) < 4 or not text[0].startswith("PROJECT PROMPT STUDIO"):
            raise ValueError(f"Unrecognized page {page}")
        identity = re.fullmatch(r"(P\d+) \| (.+) \| (WEBSITE|AI AGENT)", text[2])
        if not identity:
            if current or not (page == 1 or text[2] == "CLICKABLE PROJECT INDEX"):
                raise ValueError(f"Unknown prompt boundary on PDF page {page}")
            continue
        body_objects = [line for line in chunks if b" Tj 1 0 0 1 " in line]
        if len(body_objects) != 1:
            raise ValueError(f"Ambiguous text object on page {page}")
        body = [pdf_text(v) for v in LITERAL.findall(body_objects[0])]
        index = text.index(body[0], 3)
        title = " ".join(text[3:index])
        if text[index:-2] != body or not text[-1].isdigit():
            raise ValueError(f"Incomplete PDF extraction on page {page}")
        if current is None or identity[1] != current["id"]:
            if current:
                yield {**current, "prompt": "\n".join(lines)}
            if not title or "(continued)" in title:
                raise ValueError(f"Missing initial page {page}")
            current = {"id": identity[1], "title": title, "field": identity[2], "format": identity[3],
                       "pdf_page": page, "edition": text[1]}
            lines = []
        elif not title.endswith("(continued)"):
            raise ValueError(f"Unexpected duplicate PDF ID at page {page}")
        lines.extend(body)
    if current:
        yield {**current, "prompt": "\n".join(lines)}


def verify_archives(folder, database, output):
    """Re-read every prompt, compare its complete body, reconcile companion CSVs."""
    started = time.monotonic()
    sources = []
    with closing(connect(database)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS source_index(number INTEGER PRIMARY KEY,metadata TEXT NOT NULL)")
        for archive in sorted(folder.glob("Project_Prompt_Studio_*.zip")):
            verified = indexed = pdf = source_hash_matches = 0
            csv_ids = set()
            with zipfile.ZipFile(archive) as z, db:
                for m in archive_members(z):
                    with z.open(m) as stream:
                        is_pdf = m.filename.lower().endswith(".pdf")
                        rows = pdf_records(stream.read()) if is_pdf else (json.loads(s) for s in stream)
                        for row in rows:
                            saved = db.execute("SELECT body,digest,source,volume,title,category FROM prompts WHERE id=?",
                                               (row["id"],)).fetchone()
                            calculated = hashlib.sha256(row["prompt"].encode()).hexdigest()
                            if not saved or tuple(saved) != (row["prompt"],calculated,archive.name,m.filename,
                                                             row["title"],row["field"]):
                                raise ValueError(f"Source mismatch at {row['id']}")
                            verified += 1
                            pdf += int(is_pdf)
                            source_hash_matches += int(row.get("sha256") == calculated)
                for m in z.infolist():
                    if not m.filename.lower().endswith(".csv"):
                        continue
                    with z.open(m) as stream:
                        for row in csv.DictReader(io.TextIOWrapper(stream,encoding="utf-8-sig",newline="")):
                            id = row.get("id") or row.get("ID")
                            saved = db.execute("SELECT number FROM prompts WHERE id=? AND source=?",(id,archive.name)).fetchone()
                            if not saved or id in csv_ids:
                                raise ValueError(f"CSV index mismatch at {id}")
                            csv_ids.add(id)
                            db.execute("INSERT OR REPLACE INTO source_index VALUES(?,?)",
                                       (saved[0],json.dumps(row,ensure_ascii=False)))
                            indexed += 1
            if verified != 10000 or indexed != verified - pdf:
                raise ValueError(f"Unexpected source counts for {archive.name}")
            sources.append({"archive":archive.name,"verified_full_bodies":verified,"pdf_extracted":pdf,
                            "csv_metadata_rows":indexed,"original_sha256_equal_to_utf8_body":source_hash_matches})
            print("Verified",archive.name,flush=True)
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError(integrity)
        db.execute("INSERT INTO words(words,rank) VALUES('integrity-check',1)")
        db.commit()
    output.write_text(json.dumps({"verified_full_bodies":sum(r["verified_full_bodies"] for r in sources),
        "sqlite_integrity":integrity,"fts_external_content_integrity":"ok","archives":sources,
        "elapsed_seconds":round(time.monotonic()-started,2)},indent=2),encoding="utf8")


def archive_members(z):
    members = z.infolist()
    if len(members) > 1000 or sum(m.file_size for m in members) > 512*1024**2:
        raise ValueError("Archive exceeds limits")
    for m in members:
        path = PurePosixPath(m.filename.replace("\\", "/"))
        if path.is_absolute() or ".." in path.parts or ":" in m.filename or m.file_size > LIMIT:
            raise ValueError("Unsafe archive member")
    if len({m.filename for m in members}) != len(members):
        raise ValueError("Duplicate archive member name")
    jsonl = [m for m in members if m.filename.lower().endswith(".jsonl")]
    return jsonl or [m for m in members if m.filename.lower().endswith(".pdf")]


def bulk_volume(db, source, member, fingerprint, records, expect):
    started = time.monotonic()
    old = db.execute("SELECT fingerprint FROM volumes WHERE source=? AND volume=?", (source,member)).fetchone()
    if old:
        if old[0] != fingerprint:
            raise ValueError("Source changed since previous import; rebuild a separate catalog")
        return
    seen = duplicates = 0
    with db:
        for record in records:
            body = record["prompt"]
            id = record["id"]
            title = record["title"]
            if not isinstance(body,str) or not body.strip() or not title.strip() or not re.fullmatch(r"P\d{1,9}",id):
                raise ValueError(f"Invalid record {str(id)[:32]}")
            digest = hashlib.sha256(body.encode()).hexdigest()
            category = record.get("field") or "Unclassified"
            metadata = json.dumps({k:v for k,v in record.items() if k != "prompt"},ensure_ascii=False)
            number = int(id[1:])
            concept = record.get("concept") or record.get("idea")
            fmt, mastery = record.get("format"), record.get("mastery")
            try:
                db.execute("INSERT INTO prompts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (number,id,title,category,fmt,concept,mastery,source,member,metadata,body,digest))
            except sqlite3.IntegrityError:
                identical = db.execute("SELECT 1 FROM prompts WHERE id=? AND digest=?",(id,digest)).fetchone()
                if not identical:
                    raise ValueError(f"Conflicting record {id}") from None
                duplicates += 1
            else:
                db.execute("INSERT INTO words(rowid,id,title,category,concept,format,mastery,body) VALUES(?,?,?,?,?,?,?,?)",
                           (number,id,title,category,concept,fmt,mastery,body))
            seen += 1
        if expect is not None and seen != expect:
            raise ValueError(f"{member} has {seen} records; expected {expect}")
        db.execute("INSERT INTO volumes VALUES(?,?,?,?,?,?)",
                   (source,member,fingerprint,seen,duplicates,round(time.monotonic()-started,3)))


def standalone_records(path):
    kind = path.suffix.lower()
    with path.open(encoding="utf-8-sig",newline="") as stream:
        if kind == ".jsonl":
            rows = (json.loads(line) for line in stream)
        elif kind == ".json":
            data = json.load(stream)
            rows = data if isinstance(data,list) else [data]
        elif kind == ".csv":
            rows = csv.DictReader(stream)
        elif kind in {".md",".txt"}:
            parts = re.split(r"\r?\n\r?\n",stream.read(),maxsplit=1)
            if len(parts) != 2:
                raise ValueError("Missing blank line after the one-line JSON metadata header")
            header, body = parts
            rows = [{**json.loads(header),"prompt":body}]
        else:
            raise ValueError("Expected JSON, JSONL, CSV, Markdown or text")
        for row in rows:
            if not isinstance(row,dict):
                raise ValueError("Each record must be a JSON object")
            normalized = {k.lower():v for k,v in row.items() if isinstance(k,str)}
            normalized["prompt"] = normalized.pop("body",normalized.get("prompt"))
            normalized.setdefault("field",normalized.get("category"))
            yield normalized


def import_standalone(path, database, report):
    if path.stat().st_size > LIMIT:
        raise ValueError("Standalone source exceeds 32 MiB; split it into distinct files")
    source = path.name
    fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    missing_bodies = 0
    def rows_with_body():
        nonlocal missing_bodies
        for row in standalone_records(path):
            if path.suffix.lower() == ".csv" and not row.get("prompt"):
                missing_bodies += 1
                continue
            yield row
    with closing(connect(database)) as db:
        db.executescript(SCHEMA)
        try:
            bulk_volume(db,source,source,fingerprint,rows_with_body(),None)
        except (ValueError,KeyError,AttributeError,TypeError) as e:
            report.write_text(json.dumps({"source":source,"quarantined":True,"reason":str(e),
                                          "committed_new_rows":0},indent=2),encoding="utf8")
            raise
        record = dict(db.execute("SELECT * FROM volumes WHERE source=? AND volume=?",(source,source)).fetchone())
        report.write_text(json.dumps({**record,"skipped_metadata_only_rows_this_run":missing_bodies},
                                     indent=2),encoding="utf8")


def rollback_source(database, source):
    """Remove one source and its index postings in one transaction."""
    with closing(connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM volumes WHERE source=?",(source,)).fetchone():
            raise ValueError("Source has no import checkpoint")
        if db.execute("SELECT 1 FROM volumes WHERE source<>? AND duplicates>0",(source,)).fetchone():
            raise ValueError("Other imports reference duplicate records. Roll those imports back first.")
        db.execute("""INSERT INTO words(words,rowid,id,title,category,concept,format,mastery,body)
                      SELECT 'delete',number,id,title,category,concept,format,mastery,body
                      FROM prompts WHERE source=?""",(source,))
        db.execute("DELETE FROM source_index WHERE number IN (SELECT number FROM prompts WHERE source=?)",(source,))
        count = db.execute("DELETE FROM prompts WHERE source=?",(source,)).rowcount
        db.execute("DELETE FROM volumes WHERE source=?",(source,))
        return count


def import_archives(folder, database, report):
    files = sorted(folder.glob("Project_Prompt_Studio_*.zip"))
    if not files:
        raise ValueError("No Prompt Studio ZIP archives found")
    db = connect(database)
    db.executescript(SCHEMA)
    db.execute("PRAGMA cache_size=-65536")
    errors, inventory = [], []
    try:
        for path in files:
            with zipfile.ZipFile(path) as archive:
                selected = archive_members(archive)
                inventory.append({"archive":path.name,"members":len(archive.infolist()),"volumes":len(selected),
                                  "bytes":path.stat().st_size})
                for member in selected:
                    try:
                        with archive.open(member) as stream:
                            if member.filename.lower().endswith(".pdf"):
                                records = pdf_records(stream.read())
                            else:
                                records = (json.loads(line) for line in stream)
                            bulk_volume(db,path.name,member.filename,f"{member.CRC:08x}:{member.file_size}",
                                        records,1000)
                    except (ValueError,KeyError,UnicodeError,zipfile.BadZipFile) as error:
                        errors.append({"archive":path.name,"member":member.filename,"error":str(error)})
                        print("Rejected",member.filename,str(error),flush=True)
            print(path.name,db.execute("SELECT sum(records) FROM volumes").fetchone()[0],flush=True)
        volumes = [dict(r) for r in db.execute("SELECT * FROM volumes ORDER BY source,volume")]
        count,lo,hi = db.execute("SELECT count(*),min(number),max(number) FROM prompts").fetchone()
        categories = dict(db.execute("SELECT category,count(*) FROM prompts GROUP BY category"))
        output = {"expected":len(files)*10000,"unique":count,"min_numeric_id":lo,"max_numeric_id":hi,
                  "duplicates":sum(v["duplicates"] for v in volumes),"failed_volumes":errors,
                  "archives":inventory,"categories":categories,"volumes":volumes}
        report.write_text(json.dumps(output,indent=2,ensure_ascii=False),encoding="utf8")
        if errors:
            raise SystemExit("See rejected volumes in report. Successful volumes remain committed.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_folder",type=Path,help="Folder of original archive packages or one standalone file")
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--dry-run",action="store_true",help="Validate and index in a temporary database")
    parser.add_argument("--verify",action="store_true",help="Compare bodies with every source and load CSV metadata")
    parser.add_argument("--rollback",action="store_true",help="Treat input as the exact source filename to remove")
    args = parser.parse_args()
    importer = import_standalone if args.archive_folder.is_file() else import_archives
    if args.report is None:
        name = "catalog-verification" if args.verify else "catalog-report"
        if args.archive_folder.is_file():
            name = args.archive_folder.name + ".import"
        if args.dry_run:
            name += ".dry-run"
        args.report = ROOT / (name + ".json")
    if args.rollback:
        print("Removed records:",rollback_source(args.db,args.archive_folder.name))
    elif args.verify:
        verify_archives(args.archive_folder,args.db,args.report)
    elif args.dry_run:
        with tempfile.TemporaryDirectory() as folder:
            importer(args.archive_folder,Path(folder)/"test.sqlite3",args.report)
    else:
        importer(args.archive_folder,args.db,args.report)
