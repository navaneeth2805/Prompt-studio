"""End-to-end acceptance checks against the delivered catalog and temporary accounts."""
from contextlib import closing
import unittest

import backup
import catalog
import server
import test_server


@unittest.skipUnless(catalog.DB.exists(), "Import the original catalog to run acceptance checks.")
class Acceptance(test_server.WebFlows):
    # Keep the HTTP harness while leaving account-only cases in their own suite.
    test_session_and_role = None
    test_password_change_revokes_older_sessions = None
    test_invalid_requests = None

    def test_discovery_to_release(self):
        self.call("/api/me")
        credentials = {"name":"Release operator","password":"local release verification"}
        user = self.call("/api/register",credentials)[1]["user"]
        stats = self.call("/api/stats")[1]
        self.assertGreater(stats["total"],0)
        prompt = self.call("/api/search?q=P100001")[1]["items"][0]
        source = self.call("/api/prompt?id="+prompt["id"])[1]
        self.assertTrue(source["body"])
        self.assertEqual(self.call("/api/library/save",{"id":prompt["id"],"collection":"Evaluation"})[0],200)
        self.assertEqual(self.call("/api/library/search",{"label":"Source ID","q":prompt["id"]})[0],200)
        private = self.call("/api/library")[1]
        self.assertEqual(private["saved"][0]["collection"],"Evaluation")
        draft = self.call("/api/work/draft",{"prompt_id":prompt["id"]})[1]["id"]
        revision = self.call("/api/work/draft?id="+str(draft))[1]["versions"][0]
        self.assertEqual(revision["body"],source["body"])
        self.assertEqual(self.call("/api/work/save",{"id":draft,"version":1,"title":"My revision","body":"A private revision."})[0],200)
        self.assertEqual(self.call("/api/prompt?id="+prompt["id"])[1]["body"],source["body"])
        project = self.call("/api/work/project",{"title":prompt["title"],"prompt_id":prompt["id"]})[1]["id"]
        self.assertEqual(self.call("/api/work/agent",{"project_id":project,"mode":"build"})[0],200)
        state = self.call("/api/work/state")[1]
        self.assertTrue(state["projects"][0]["tasks"])
        self.call("/api/work/complete",{"lesson_id":state["lessons"][0]["id"]})
        self.call("/api/work/canvas",{"title":"Customer interviews","experiment":"Observe one workflow"})
        post = self.call("/api/work/post",{"title":"Build notes","body":"First workflow tested."})[1]["id"]
        request = self.call("/api/work/request",{})[1]["id"]
        self.assertEqual(self.call("/api/work/export")[0],403)
        self.call("/api/logout",{})
        self.call("/api/register",{"name":"Moderator","password":"another local account password"})
        self.assertFalse(self.call("/api/library")[1]["saved"])
        self.assertEqual(self.call("/api/work/draft?id="+str(draft))[0],404)
        with closing(server.connect(self.app.db_path)) as db,db:
            db.execute("UPDATE users SET admin=1 WHERE name='Moderator'")
        self.assertEqual(self.call("/api/admin")[1]["projects"],1)
        self.assertEqual(self.call("/api/work/moderate",{"id":post,"decision":"publish"})[0],200)
        self.assertEqual(self.call("/api/work/entitlement",{"id":request,"decision":"approve"})[0],200)
        self.call("/api/logout",{})
        self.call("/api/login",credentials)
        self.assertEqual(self.call("/api/work/export")[1]["projects"][0]["id"],project)
        state = self.call("/api/work/state")[1]
        self.assertEqual((state["posts"][0]["status"],state["plan"]),("published","Pro"))
        snapshot = self.app.db_path.parent/"copy.sqlite3"
        backup.clone(self.app.db_path,snapshot,True)
        with closing(server.connect(snapshot)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT owner FROM work_projects").fetchone()[0],user["id"])

