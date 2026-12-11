"""Package source or a portable local edition. Account databases are excluded."""
import argparse
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent


def package(target, with_catalog=False):
    inputs = [p for p in ROOT.iterdir() if p.is_file() and
              (p.suffix in {".py", ".md", ".json", ".cmd", ".ps1"} or p.name == ".gitignore")]
    inputs.extend(p for p in (ROOT/"static").rglob("*") if p.is_file())
    if with_catalog:
        inputs.append(ROOT/"catalog.sqlite3")
    target = Path(target)
    with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for path in sorted(inputs):
            archive.write(path, "prompt-atlas/" + path.relative_to(ROOT).as_posix())
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--with-catalog", action="store_true")
    args = parser.parse_args()
    print(package(args.target,args.with_catalog))

