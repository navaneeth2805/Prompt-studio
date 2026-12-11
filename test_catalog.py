import csv
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import catalog


class CatalogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not catalog.DB.exists():
            raise unittest.SkipTest("Import the supplied library before running catalog tests")
        cls.sample = catalog.detail("P0001")

    def test_delivery_boundaries_and_counts(self):
        stats = catalog.stats()
        self.assertEqual(stats["total"],200000)
        self.assertEqual(stats["volumes"],200)
        self.assertEqual(stats["archives"],20)
        self.assertEqual(len(stats["categories"]),250)
        for id in ("P0001","P10000","P10001","P050001","P100001","P200000"):
            self.assertEqual(catalog.search(id)["items"][0]["id"],id)
            self.assertGreater(len(catalog.detail(id)["body"]),500)

    def test_paging_filter_and_indexed_body_search(self):
        category = self.sample["category"]
        first = catalog.search("",category)
        second = catalog.search("",category,2)
        self.assertEqual(len(first["items"]),catalog.SIZE)
        self.assertNotEqual(first["items"][0]["id"],second["items"][0]["id"])
        self.assertTrue(all(row["category"] == category for row in second["items"]))
        self.assertGreater(catalog.search("reproducible",category)["total"],0)
        self.assertEqual(catalog.search('"*()+')["total"],0)

    def test_standalone_formats_restart_quarantine_rollback(self):
        data = {k:self.sample[k] for k in ("id","title","body","category")}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for ext in ("json","jsonl","csv","md","txt"):
                with self.subTest(ext=ext):
                    path, db, report = root/f"record.{ext}", root/f"{ext}.sqlite", root/"report.json"
                    if ext in ("md","txt"):
                        header = {k:v for k,v in data.items() if k != "body"}
                        path.write_bytes((json.dumps(header)+"\n\n"+data["body"]).encode())
                    elif ext == "csv":
                        with path.open("w",newline="",encoding="utf8") as stream:
                            writer = csv.DictWriter(stream,fieldnames=data)
                            writer.writeheader()
                            writer.writerow(data)
                    else:
                        path.write_text(json.dumps(data),encoding="utf8")
                    catalog.import_standalone(path,db,report)
                    catalog.import_standalone(path,db,report)
                    with patch.object(catalog,"DB",db):
                        self.assertEqual(catalog.stats()["total"],1)
                        self.assertEqual(catalog.detail(data["id"])["body"],data["body"])
                        self.assertEqual(catalog.rollback_source(db,path.name),1)
                        self.assertEqual(catalog.search("mission")["total"],0)
            path = root/"bad.jsonl"
            path.write_text(json.dumps(data)+"\n{}",encoding="utf8")
            with self.assertRaises(KeyError):
                catalog.import_standalone(path,db,report)
            self.assertTrue(json.loads(report.read_text())["quarantined"])
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute("select count(*) from prompts").fetchone()[0],0)

    def test_metadata_only_and_unsafe_member(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path,report = root/"index.csv", root/"report.json"
            path.write_text("id,title\nP0001,"+self.sample["title"],encoding="utf8")
            catalog.import_standalone(path,root/"test.sqlite",report)
            self.assertEqual(json.loads(report.read_text())["skipped_metadata_only_rows_this_run"],1)
            with ZipFile(root/"unsafe.zip","w") as z:
                z.writestr("../escape.jsonl","")
                with self.assertRaises(ValueError):
                    catalog.archive_members(z)


if __name__ == "__main__":
    unittest.main()
