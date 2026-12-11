import sqlite3
import unittest
import os
from unittest.mock import Mock, patch

import workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        workspace.init(self.db)
        self.addCleanup(self.db.close)
        self.owner = {"id": 3, "name": "Developer", "admin": False}
        self.other = {"id": 4, "name": "Reader", "admin": False}
        self.admin = {"id": 5, "name": "Moderator", "admin": True}

    def call(self, action, user=None, method="POST", **fields):
        return workspace.handle(method, "/api/work/" + action, fields,
                                self.db, user or self.owner)

    def state(self, user=None):
        return self.call("state", user, "GET")

    def test_draft_source_kept_and_conflicting_revision_rejected(self):
        with patch.object(workspace, "source_detail",
                          return_value={"id": "P1", "title": "Source", "body": "Original content"}):
            ident = self.call("draft", prompt_id="P1")["id"]
        self.call("save", id=ident, version=1, title="Revision", body="Edited")
        with self.assertRaises(ValueError):
            self.call("save", id=ident, version=1, title="Obsolete", body="Stale")
        result = self.call("draft", method="GET", id=ident)
        self.assertEqual([r["body"] for r in result["versions"]], ["Edited", "Original content"])
        with self.assertRaises(KeyError):
            self.call("draft", self.other, "GET", id=ident)

    def test_tasks_are_private_and_replaying_agent_retains_progress(self):
        project = self.call("project", title="Garden journal")["id"]
        self.call("agent", project_id=project, mode="validate")
        tasks = self.state()["projects"][0]["tasks"]
        self.assertGreater(len(tasks), 1)
        self.call("toggle", id=tasks[0]["id"])
        self.call("agent", project_id=project, mode="validate")
        updated = self.state()["projects"][0]["tasks"]
        self.assertEqual(len(updated), len(tasks))
        self.assertTrue(updated[0]["done"])
        with self.assertRaises(KeyError):
            self.call("toggle", self.other, id=tasks[0]["id"])

    def test_community_publication_and_admin_entitlement(self):
        post = self.call("post", title="Design notes", body="A release checklist")["id"]
        self.assertEqual(self.state(self.other)["posts"], [])
        with self.assertRaises(PermissionError):
            self.call("moderate", id=post, decision="publish")
        self.call("moderate", self.admin, id=post, decision="publish")
        self.assertEqual(self.state(self.other)["posts"][0]["author"], "Developer")
        req = self.call("request", note="Local evaluation")["id"]
        with self.assertRaises(ValueError):
            self.call("request", note="Second request")
        with self.assertRaises(PermissionError):
            self.call("export", method="GET")
        with self.assertRaises(PermissionError):
            self.call("entitlement", id=req, decision="approve")
        self.call("entitlement", self.admin, id=req, decision="approve")
        self.assertEqual(self.state()["plan"], "Pro")
        self.assertEqual(self.state(self.other)["plan"], "Free")
        self.call("project", title="My export")
        self.call("project", self.other, title="Another account's project")
        exported = self.call("export", method="GET")
        self.assertEqual([p["title"] for p in exported["projects"]], ["My export"])

    def test_canvas_and_lesson_progress_survive_multiple_reads(self):
        data = dict(title="Garden", customer="Growers", problem="Water loss",
                    solution="Daily diary", revenue="Subscription", experiment="Interview five growers")
        cid = self.call("canvas", **data)["id"]
        with self.assertRaises(KeyError):
            self.call("canvas", self.other, id=cid, **data)
        self.assertEqual(self.state()["canvases"][0]["problem"], "Water loss")
        lesson = self.state()["lessons"][0]["id"]
        self.call("complete", lesson_id=lesson)
        self.call("complete", lesson_id=lesson)
        self.assertEqual(self.state()["completed"], [lesson])

    def test_template_creates_revision_and_diff_with_source_intact(self):
        with patch.object(workspace, "source_detail",
                          return_value={"title": "Source", "body": "Build {{project_name}}."}):
            draft = self.call("draft", prompt_id="P1")["id"]
        self.call("customize", id=draft, version=1, project_name="Garden", platform="Desktop")
        result = self.call("draft", method="GET", id=draft)
        self.assertEqual(result["versions"][1]["body"], "Build {{project_name}}.")
        self.assertIn("Build Garden.", result["versions"][0]["body"])
        self.assertIn("Platform: Desktop", result["versions"][0]["body"])
        changes = self.call("compare", method="GET", id=draft, **{"from": 1, "to": 2})
        self.assertIn("+Build Garden.", changes["diff"])
        with self.assertRaises(KeyError):
            self.call("compare", self.other, "GET", id=draft, **{"from": 1, "to": 2})
        with self.assertRaises(ValueError):
            self.call("customize", id=draft, version=1, stack="Rust")
        self.call("customize", id=draft, version=2, platform="Web", budget="Local hardware")
        current = self.call("draft", method="GET", id=draft)["versions"][0]["body"]
        self.assertEqual(current.count("## Project requirements"), 1)
        self.assertNotIn("Desktop", current)
        self.assertIn("Build Garden.", current)

    def test_local_suggestion_is_optional_and_does_not_save_a_revision(self):
        with patch.object(workspace, "source_detail", return_value={"title": "Brief", "body": "Build a diary."}):
            draft = self.call("draft", prompt_id="P1")["id"]
        with patch.dict(os.environ, {"ATLAS_OLLAMA_MODEL": ""}):
            with self.assertRaisesRegex(ValueError, "configured"):
                self.call("suggest", id=draft, version=1)
        with patch.dict(os.environ, {"ATLAS_OLLAMA_MODEL": "local-test"}):
            with patch.object(workspace, "generate_suggestion", return_value="Clarify the user.") as model:
                result = self.call("suggest", id=draft, version=1)
                model.assert_called_once_with("local-test", "Build a diary.")
                self.assertEqual(result["suggestion"], "Clarify the user.")
        self.assertEqual(self.state()["drafts"][0]["version"], 1)

    def test_ollama_remote_model_alias_is_refused_before_sending_text(self):
        with patch("workspace.http.client.HTTPConnection") as constructor:
            connection = constructor.return_value
            reply = Mock(status=200)
            reply.read.return_value = b'{"remote_model":"cloud-hosted"}'
            connection.getresponse.return_value = reply
            with self.assertRaisesRegex(ValueError, "locally installed"):
                workspace.generate_suggestion("alias", "Private draft")
            constructor.assert_called_once_with("127.0.0.1", 11434, timeout=45)
            self.assertEqual(len(connection.request.call_args_list), 1)
            self.assertNotIn("Private draft", str(connection.request.call_args_list))


if __name__ == "__main__":
    unittest.main()
