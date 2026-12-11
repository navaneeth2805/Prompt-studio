"""Private workspaces, editorial learning content and moderated local membership."""

import difflib
import http.client
import json
import os
import re
import sqlite3
import threading


LESSONS = (
    {"id": "scope", "title": "Define the first useful release",
     "body": "Pick one user and one job they need to finish. Describe the input, the decision they make and the result they take away. Work backwards from that result to the smallest usable workflow. Write a second example in which the input is incomplete and describe how the user recovers.",
     "exercise": "In your project, add a task with an observable acceptance criterion for that workflow."},
    {"id": "storage", "title": "Design for repeatable writes",
     "body": "Sketch the records created by the workflow. Give each record a stable identifier and a clear owner. Group changes that must succeed together in one transaction. Think through a second click on Submit and a save from an older browser tab. Decide which operation should be repeatable and which should detect a conflict.",
     "exercise": "Write a test case for a repeated request and record the expected database state."},
    {"id": "validation", "title": "Test the riskiest assumption",
     "body": "Choose the assumption that would invalidate your idea if it were false. A customer interview can reveal how a user solves the problem today. A manual pilot can measure whether your proposed workflow changes that outcome. Set a decision threshold before gathering evidence.",
     "exercise": "Save the target customer, proposed experiment and decision threshold in a startup canvas."},
    {"id": "release", "title": "Prepare a recoverable release",
     "body": "Exercise your main workflow from a clean install. Include a failed input, a restart and a fresh sign-in. Make a backup before a schema change, restore it in a separate directory and compare the records. Capture the commands and expected results for another operator.",
     "exercise": "Add a release task that verifies recovery from the latest backup."},
)

AGENTS = {
    "build": ("Define the first end-to-end workflow for {project}",
              "Model the workflow's inputs, ownership and stored output",
              "Implement and exercise the smallest usable workflow",
              "Verify persistence after a restart"),
    "validate": ("Identify the highest-risk assumption for {project}",
                 "Write an observable acceptance criterion",
                 "Run the smallest experiment and record the evidence",
                 "Compare the result with the acceptance criterion"),
    "launch": ("Write installation and recovery steps for {project}",
               "Check accessibility and failure states in the primary workflow",
               "Rehearse backup and restore on a clean installation",
               "Record release evidence and outstanding limitations"),
}

TEMPLATE_FIELDS = {"project_name": "Project name", "platform": "Platform", "stack": "Technology stack",
                   "budget": "Budget", "testing": "Testing requirements"}
TEMPLATE_TOKEN = re.compile(r"\{\{(project_name|platform|stack|budget|testing)\}\}")
MODEL_SLOT = threading.BoundedSemaphore(1)

SCHEMA = """
CREATE TABLE IF NOT EXISTS work_drafts (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, prompt_id TEXT NOT NULL,
    version INTEGER NOT NULL, title TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS work_drafts_owner ON work_drafts(owner,id);
CREATE TABLE IF NOT EXISTS work_revisions (
    draft_id INTEGER REFERENCES work_drafts(id), version INTEGER NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(draft_id,version));
CREATE TABLE IF NOT EXISTS work_templates (
    draft_id INTEGER NOT NULL, version INTEGER NOT NULL, base_version INTEGER NOT NULL,
    settings TEXT NOT NULL, PRIMARY KEY(draft_id,version),
    FOREIGN KEY(draft_id,version) REFERENCES work_revisions(draft_id,version));
CREATE TABLE IF NOT EXISTS work_projects (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, title TEXT NOT NULL, prompt_id TEXT);
CREATE INDEX IF NOT EXISTS work_projects_owner ON work_projects(owner,id);
CREATE TABLE IF NOT EXISTS work_tasks (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES work_projects(id),
    title TEXT NOT NULL, done INTEGER DEFAULT 0 CHECK(done IN (0,1)), agent_key TEXT,
    UNIQUE(project_id,agent_key));
CREATE TABLE IF NOT EXISTS work_canvases (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, title TEXT NOT NULL,
    customer TEXT, problem TEXT, solution TEXT, revenue TEXT, experiment TEXT);
CREATE INDEX IF NOT EXISTS work_canvases_owner ON work_canvases(owner,id);
CREATE TABLE IF NOT EXISTS work_completions (
    owner INTEGER NOT NULL, lesson_id TEXT NOT NULL, PRIMARY KEY(owner,lesson_id));
CREATE TABLE IF NOT EXISTS work_posts (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, author TEXT NOT NULL,
    title TEXT NOT NULL, body TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'pending' CHECK(status IN ('pending','published','rejected')));
CREATE INDEX IF NOT EXISTS work_posts_status ON work_posts(status,id);
CREATE TABLE IF NOT EXISTS work_requests (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL, author TEXT NOT NULL,
    note TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')));
CREATE UNIQUE INDEX IF NOT EXISTS work_pending_request ON work_requests(owner) WHERE status='pending';
CREATE INDEX IF NOT EXISTS work_requests_status ON work_requests(status,id);
CREATE TABLE IF NOT EXISTS work_memberships (owner INTEGER PRIMARY KEY);
"""


def init(db):
    db.executescript(SCHEMA)


def source_detail(prompt_id):
    import catalog

    record = catalog.detail(prompt_id)
    if not record:
        raise KeyError("Source prompt was not found.")
    return record


def rows(db, sql, params=()):
    cursor = db.execute(sql, params)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def positive(data, key):
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"Invalid {key}.")
    try:
        number = int(value)
    except ValueError:
        raise ValueError(f"Invalid {key}.") from None
    if number < 1 or number > 2**63 - 1:
        raise ValueError(f"Invalid {key}.")
    return number


def field(data, key, length=200, optional=False):
    value = data.get(key, "" if optional else None)
    if not isinstance(value, str) or (not optional and not value.strip()) or len(value) > length:
        raise ValueError(f"Enter a valid {key} (up to {length:,} characters).")
    return value if key == "body" else value.strip()


def require_change(cursor):
    if not cursor.rowcount:
        raise KeyError("Record was not found or has already been processed.")


def workspace_state(db, user, page):
    owner = user["id"]
    offset = (page - 1) * 50
    projects = rows(db, """SELECT id,title,prompt_id FROM work_projects
                       WHERE owner=? ORDER BY id DESC LIMIT 50 OFFSET ?""", (owner, offset))
    by_id = {project["id"]: project for project in projects}
    for project in projects:
        project["tasks"] = []
    if projects:
        marks = ",".join("?" for _ in projects)
        tasks = rows(db, f"SELECT id,title,done,project_id FROM work_tasks WHERE project_id IN ({marks}) ORDER BY id", tuple(by_id))
        for task in tasks:
            by_id[task["project_id"]]["tasks"].append(task)
    drafts = rows(db, """SELECT id,title,prompt_id,version FROM work_drafts
                     WHERE owner=? ORDER BY id DESC LIMIT 50 OFFSET ?""", (owner, offset))
    canvases = rows(db, """SELECT id,title,customer,problem,solution,revenue,experiment FROM work_canvases
                        WHERE owner=? ORDER BY id DESC LIMIT 50 OFFSET ?""", (owner, offset))
    posts = rows(db, """SELECT id,author,title,body,status,created FROM work_posts
                     WHERE status='published' OR owner=? ORDER BY id DESC LIMIT 50 OFFSET ?""", (owner, offset))
    requests = rows(db, """SELECT id,note,status,created FROM work_requests WHERE owner=?
                        ORDER BY id DESC LIMIT 50 OFFSET ?""", (owner, offset))
    has_pro = db.execute("SELECT 1 FROM work_memberships WHERE owner=?", (owner,)).fetchone()
    state = {"projects": projects, "drafts": drafts, "canvases": canvases, "posts": posts,
             "lessons": LESSONS, "completed": [r[0] for r in db.execute(
                 "SELECT lesson_id FROM work_completions WHERE owner=?", (owner,))],
             "plan": "Pro" if has_pro else "Free", "requests": requests,
             "pendingPosts": [], "planRequests": [], "page": page, "localModel": local_model()}
    if user["admin"]:
        state["pendingPosts"] = rows(db, """SELECT id,author,title,body,status FROM work_posts
                                        WHERE status='pending' ORDER BY id LIMIT 50 OFFSET ?""", (offset,))
        state["planRequests"] = rows(db, """SELECT id,author,note,status FROM work_requests
                                         WHERE status='pending' ORDER BY id LIMIT 50 OFFSET ?""", (offset,))
    return state


def read_draft(db, owner, data):
    draft_id = positive(data, "id")
    drafts = rows(db, """SELECT id,title,prompt_id,version FROM work_drafts
                     WHERE id=? AND owner=?""", (draft_id, owner))
    if not drafts:
        raise KeyError("Draft was not found.")
    before = positive(data, "before") if "before" in data else drafts[0]["version"] + 1
    versions = rows(db, """SELECT version,title,body,created FROM work_revisions
                        WHERE draft_id=? AND version<? ORDER BY version DESC LIMIT 10""", (draft_id, before))
    return {"draft": drafts[0], "versions": versions}


def create_draft(db, owner, data):
    prompt_id = field(data, "prompt_id", 100)
    source = source_detail(prompt_id)
    title = field(data, "title") if "title" in data else source["title"]
    body = field(data, "body", 200_000) if "body" in data else source["body"]
    draft_id = db.execute("""INSERT INTO work_drafts(owner,prompt_id,version,title)
                          VALUES(?,?,1,?)""", (owner, prompt_id, title)).lastrowid
    db.execute("INSERT INTO work_revisions(draft_id,version,title,body) VALUES(?,1,?,?)",
               (draft_id, title, body))
    return draft_id


def save_revision(db, owner, data):
    draft_id, version = positive(data, "id"), positive(data, "version")
    title, body = field(data, "title"), field(data, "body", 200_000)
    updated = db.execute("""UPDATE work_drafts SET title=?,version=version+1
                         WHERE id=? AND owner=? AND version=?""", (title, draft_id, owner, version))
    if updated.rowcount != 1:
        raise ValueError("Draft changed or is unavailable. Reopen it before saving.")
    db.execute("INSERT INTO work_revisions(draft_id,version,title,body) VALUES(?,?,?,?)",
               (draft_id, version + 1, title, body))
    return draft_id


def revision(db, owner, draft_id, version):
    records = rows(db, """SELECT r.title,r.body,r.version FROM work_revisions r
                       JOIN work_drafts d ON r.draft_id=d.id
                       WHERE d.owner=? AND d.id=? AND r.version=?""", (owner, draft_id, version))
    if not records:
        raise KeyError("Draft revision was not found.")
    return records[0]


def customize(db, owner, data):
    draft_id, version = positive(data, "id"), positive(data, "version")
    current = revision(db, owner, draft_id, version)
    supplied = {key: field(data, key, 1000, True) for key in TEMPLATE_FIELDS if key in data}
    if not any(supplied.values()):
        raise ValueError("Enter at least one customization field.")
    previous = db.execute("SELECT base_version,settings FROM work_templates WHERE draft_id=? AND version=?",
                          (draft_id, version)).fetchone()
    base_version = previous[0] if previous else version
    settings = json.loads(previous[1]) if previous else {}
    settings.update({k: v for k, v in supplied.items() if v})
    base = revision(db, owner, draft_id, base_version)["body"] if previous else current["body"]
    placeholders = set(TEMPLATE_TOKEN.findall(base))
    rendered = TEMPLATE_TOKEN.sub(lambda match: settings.get(match[1], match[0]), base)
    additions = [f"- {label}: {settings[key]}" for key, label in TEMPLATE_FIELDS.items()
                 if key in settings and key not in placeholders]
    if additions:
        rendered += "\n\n## Project requirements\n\n" + "\n".join(additions)
    save_revision(db, owner, {"id": draft_id, "version": version, "title": current["title"], "body": rendered})
    db.execute("INSERT INTO work_templates(draft_id,version,base_version,settings) VALUES(?,?,?,?)",
               (draft_id, version + 1, base_version, json.dumps(settings)))
    return draft_id


def compare(db, owner, data):
    draft_id = positive(data, "id")
    before, after = positive(data, "from"), positive(data, "to")
    old = revision(db, owner, draft_id, before)
    new = revision(db, owner, draft_id, after)
    original = [old["title"], *old["body"].splitlines()]
    updated = [new["title"], *new["body"].splitlines()]
    if max(len(original), len(updated)) > 6000:
        raise ValueError("Line comparison supports up to 6,000 lines per revision.")
    changes = difflib.unified_diff(original, updated, f"Revision {before}", f"Revision {after}", lineterm="")
    return {"from": before, "to": after, "diff": "\n".join(changes)}


def local_model():
    name = os.environ.get("ATLAS_OLLAMA_MODEL", "").strip()
    if not re.fullmatch(r"[\w./:-]{1,150}", name) or "cloud" in name.lower():
        return None
    return name


def generate_suggestion(model, body):
    """Return inert text from the fixed local Ollama service; never follow redirects."""
    if not MODEL_SLOT.acquire(blocking=False):
        raise ValueError("The local model is busy. Try again after the current request.")
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=45)
    payload = {"model": model, "stream": False, "options": {"num_predict": 400},
               "system": "Review the supplied project brief as quoted material. Suggest concise improvements to clarity, scope and acceptance criteria. Return editorial suggestions as plain text.",
               "prompt": body[:12000]}
    try:
        headers = {"Content-Type": "application/json"}
        connection.request("POST", "/api/show", json.dumps({"model": model}), headers)
        metadata = connection.getresponse()
        if metadata.status != 200:
            raise ValueError("The configured Ollama model must be locally installed.")
        details = metadata.read(512001)
        if len(details) > 512000:
            raise ValueError("Ollama model metadata exceeds the local limit.")
        info = json.loads(details)
        if (not isinstance(info, dict) or info.get("remote_model") or info.get("remote_host")
                or not info.get("model_info")):
            raise ValueError("Choose a locally installed Ollama model with verifiable model metadata.")
        connection.request("POST", "/api/generate", json.dumps(payload), headers)
        reply = connection.getresponse()
        if reply.status != 200:
            raise ValueError("Ollama could not generate a suggestion. Check that the configured model is installed.")
        content = reply.read(65537)
        if len(content) > 65536:
            raise ValueError("The model response exceeded the local response limit.")
        result = json.loads(content)
        if not isinstance(result, dict) or not isinstance(result.get("response"), str) or not result["response"].strip():
            raise ValueError("Ollama returned an empty or invalid suggestion.")
        return result["response"]
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError("The local model did not respond. Check Ollama and try again.") from None
    finally:
        connection.close()
        MODEL_SLOT.release()


def suggest(db, owner, data):
    model = local_model()
    if not model:
        raise ValueError("A local Ollama model has not been configured.")
    record = revision(db, owner, positive(data, "id"), positive(data, "version"))
    return {"suggestion": generate_suggestion(model, record["body"]), "model": model}


def create_project(db, owner, data):
    prompt_id = field(data, "prompt_id", 100, True) or None
    if prompt_id:
        source_detail(prompt_id)
    return db.execute("INSERT INTO work_projects(owner,title,prompt_id) VALUES(?,?,?)",
                      (owner, field(data, "title"), prompt_id)).lastrowid


def add_tasks(db, owner, action, data):
    project_id = positive(data, "project_id")
    row = db.execute("SELECT title FROM work_projects WHERE id=? AND owner=?", (project_id, owner)).fetchone()
    if not row:
        raise KeyError("Project was not found.")
    if action == "task":
        return db.execute("INSERT INTO work_tasks(project_id,title) VALUES(?,?)",
                          (project_id, field(data, "title", 400))).lastrowid
    mode = field(data, "mode", 30)
    if mode not in AGENTS:
        raise ValueError("Choose a planning mode.")
    db.executemany("""INSERT INTO work_tasks(project_id,title,agent_key) VALUES(?,?,?)
                   ON CONFLICT(project_id,agent_key) DO NOTHING""",
                   [(project_id, text.format(project=row[0]), f"{mode}.{index}")
                    for index, text in enumerate(AGENTS[mode])])
    return project_id


def save_canvas(db, owner, data):
    fields = (field(data, "title"), *(field(data, key, 4000, True)
              for key in ("customer", "problem", "solution", "revenue", "experiment")))
    if data.get("id"):
        canvas_id = positive(data, "id")
        require_change(db.execute("""UPDATE work_canvases SET title=?,customer=?,problem=?,solution=?,
                                  revenue=?,experiment=? WHERE id=? AND owner=?""", (*fields, canvas_id, owner)))
        return canvas_id
    return db.execute("""INSERT INTO work_canvases(title,customer,problem,solution,revenue,experiment,owner)
                      VALUES(?,?,?,?,?,?,?)""", (*fields, owner)).lastrowid


def plan_request(db, user, data):
    if db.execute("SELECT 1 FROM work_memberships WHERE owner=?", (user["id"],)).fetchone():
        raise ValueError("Pro access is already active.")
    note = field(data, "note", 2000, True)
    try:
        return db.execute("INSERT INTO work_requests(owner,author,note) VALUES(?,?,?)",
                          (user["id"], user["name"], note)).lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("An access request is already pending.") from None


def review(db, user, action, data):
    if not user["admin"]:
        raise PermissionError("Moderator access is required.")
    record_id = positive(data, "id")
    decision = field(data, "decision")
    if action == "moderate":
        if decision not in ("publish", "reject"):
            raise ValueError("Choose publish or reject.")
        status = "published" if decision == "publish" else "rejected"
        require_change(db.execute("UPDATE work_posts SET status=? WHERE id=? AND status='pending'",
                                  (status, record_id)))
    else:
        if decision not in ("approve", "reject"):
            raise ValueError("Choose approve or reject.")
        status = "approved" if decision == "approve" else "rejected"
        require_change(db.execute("UPDATE work_requests SET status=? WHERE id=? AND status='pending'",
                                  (status, record_id)))
        if decision == "approve":
            db.execute("""INSERT OR IGNORE INTO work_memberships(owner)
                       SELECT owner FROM work_requests WHERE id=?""", (record_id,))
    return record_id


def handle(method, path, data, db, user):
    if not user:
        raise PermissionError("Sign in to use the workspace.")
    if not path.startswith("/api/work/"):
        raise KeyError("Unknown workspace page.")
    action = path.removeprefix("/api/work/")
    owner = user["id"]
    if method == "GET":
        if action == "state":
            page = positive(data, "page") if "page" in data else 1
            if page > 100000:
                raise ValueError("Page number is too large.")
            return workspace_state(db, user, page)
        if action == "draft":
            return read_draft(db, owner, data)
        if action == "compare":
            return compare(db, owner, data)
        if action == "export":
            if not db.execute("SELECT 1 FROM work_memberships WHERE owner=?", (owner,)).fetchone():
                raise PermissionError("Pro access is required for workspace export.")
            return {"projects": rows(db, "SELECT id,title,prompt_id FROM work_projects WHERE owner=?", (owner,)),
                    "tasks": rows(db, """SELECT t.project_id,t.title,t.done FROM work_tasks t
                                     JOIN work_projects p ON t.project_id=p.id WHERE p.owner=?""", (owner,)),
                    "canvases": rows(db, "SELECT title,customer,problem,solution,revenue,experiment FROM work_canvases WHERE owner=?", (owner,))}
        raise KeyError("Unknown workspace page.")
    if method != "POST":
        raise ValueError("Unsupported workspace operation.")
    if action == "draft":
        ident = create_draft(db, owner, data)
    elif action == "customize":
        ident = customize(db, owner, data)
    elif action == "suggest":
        return suggest(db, owner, data)
    elif action == "save":
        ident = save_revision(db, owner, data)
    elif action == "project":
        ident = create_project(db, owner, data)
    elif action in ("agent", "task"):
        ident = add_tasks(db, owner, action, data)
    elif action == "toggle":
        ident = positive(data, "id")
        require_change(db.execute("""UPDATE work_tasks SET done=1-done WHERE id=?
                                 AND project_id IN (SELECT id FROM work_projects WHERE owner=?)""", (ident, owner)))
    elif action == "canvas":
        ident = save_canvas(db, owner, data)
    elif action == "complete":
        ident = field(data, "lesson_id", 50)
        if ident not in {lesson["id"] for lesson in LESSONS}:
            raise ValueError("Unknown lesson.")
        db.execute("INSERT OR IGNORE INTO work_completions(owner,lesson_id) VALUES(?,?)", (owner, ident))
    elif action == "post":
        ident = db.execute("INSERT INTO work_posts(owner,author,title,body) VALUES(?,?,?,?)",
                           (owner, user["name"], field(data, "title"), field(data, "body", 4000))).lastrowid
    elif action == "request":
        ident = plan_request(db, user, data)
    elif action in ("moderate", "entitlement"):
        ident = review(db, user, action, data)
    else:
        raise KeyError("Unknown workspace operation.")
    return {"ok": True, "id": ident}
