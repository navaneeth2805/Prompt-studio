"""Snapshot a Prompt Atlas workspace or restore into a new private directory."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parent


def clone(source, destination, clear_sessions=False):
    if not source.is_file():
        raise ValueError("Source database does not exist.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True)) as src:
            if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Source failed SQLite integrity check.")
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                if clear_sessions:
                    with dst:
                        dst.execute("DELETE FROM sessions")
                        dst.execute("DELETE FROM attempts")
                if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("Snapshot failed verification.")
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action",required=True)
    save = commands.add_parser("save")
    save.add_argument("--directory", type=Path, default=ROOT/"backups")
    restore = commands.add_parser("restore")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("directory", type=Path, help="Destination directory without an accounts.sqlite3 file")
    args = parser.parse_args()
    if args.action=="save":
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        result = clone(ROOT/"private"/"accounts.sqlite3",args.directory/f"accounts-{stamp}.sqlite3",True)
    else:
        result = clone(args.snapshot,args.directory/"accounts.sqlite3",True)
    print(result)

