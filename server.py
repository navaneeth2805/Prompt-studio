"""Local Prompt Atlas HTTP application and account administration."""
import argparse
from getpass import getpass
from contextlib import closing
from hashlib import scrypt, sha256
from hmac import compare_digest
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import traceback
from urllib.parse import parse_qs, urlsplit

import catalog
import discovery
import library
import workspace

ROOT = Path(__file__).resolve().parent
ACCOUNT_DB = ROOT / "private" / "accounts.sqlite3"
SESSION_TIME = 7 * 86400


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
          salt BLOB NOT NULL, password_hash BLOB NOT NULL, admin INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(
          token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), csrf TEXT NOT NULL,
          expires INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
        CREATE TABLE IF NOT EXISTS attempts(at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS attempts_time ON attempts(at);
        """)
        workspace.init(db)
        db.executescript(library.SCHEMA)


def hashed(password, salt):
    return scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64*1024*1024)


def digest(token):
    return sha256(token.encode()).hexdigest()


def replace_password(db, user_id, password):
    if not isinstance(password,str) or not 12 <= len(password) <= 256:
        raise ValueError("Choose a password of 12–256 characters.")
    salt = os.urandom(16)
    db.execute("UPDATE users SET salt=?,password_hash=? WHERE id=?",
               (salt,hashed(password,salt),user_id))
    db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))


class Handler(BaseHTTPRequestHandler):
    server_version = "PromptAtlas"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, fmt, *args):
        # Keep search terms, account identifiers and query parameters out of logs.
        pass

    def send(self, status, payload, media="application/json; charset=utf-8"):
        if media.startswith("application/json"):
            payload = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if self.cookie_out:
            self.send_header("Set-Cookie", f"atlas_session={self.cookie_out}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_TIME}")
        self.end_headers()
        self.wfile.write(payload)

    def session(self, db):
        self.token_hash = ""
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        if "atlas_session" in cookie:
            self.token_hash = digest(cookie["atlas_session"].value)
        row = db.execute("""SELECT s.csrf,u.id,u.name,u.admin FROM sessions s
                          LEFT JOIN users u ON u.id=s.user_id WHERE token=? AND expires>?""",
                         (self.token_hash, time.time())).fetchone()
        self.user = None
        self.csrf = row["csrf"] if row else ""
        if row and row["id"]:
            self.user = {"id":row["id"], "name":row["name"], "admin":bool(row["admin"])}

    def rotate(self, db, user_id=None):
        db.execute("DELETE FROM sessions WHERE token=? OR expires<=?", (self.token_hash,time.time()))
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                   (digest(token), user_id, csrf, int(time.time())+SESSION_TIME))
        self.cookie_out = token
        self.csrf = csrf

    def authenticate(self, db, path, data):
        if path == "/api/logout":
            self.user = None
            self.rotate(db)
        else:
            name, password = data.get("name"), data.get("password")
            if not isinstance(name,str) or not isinstance(password,str) or len(password)>256:
                raise ValueError("Enter a valid account name and password.")
            name = name.strip()
            if path == "/api/register":
                if not re.fullmatch(r"[\w .-]{3,40}",name) or len(password)<12:
                    raise ValueError("Use a 3–40 character account name and at least 12 password characters.")
                salt = os.urandom(16)
                try:
                    db.execute("INSERT INTO users(name,salt,password_hash) VALUES(?,?,?)",
                               (name,salt,hashed(password,salt)))
                except sqlite3.IntegrityError:
                    raise Problem(409,"Choose another account name.")
            row = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
            if path == "/api/login":
                db.execute("DELETE FROM attempts WHERE at<?", (time.time()-60,))
                if db.execute("SELECT count(*) FROM attempts").fetchone()[0] >= 15:
                    raise Problem(429,"Too many login attempts. Try again in a minute.")
                candidate = hashed(password, row["salt"] if row else bytes(16))
                if not row or not compare_digest(candidate,row["password_hash"]):
                    db.execute("INSERT INTO attempts VALUES(?)", (int(time.time()),))
                    db.commit()
                    raise Problem(401,"Account name or password is incorrect.")
            self.user = {"id":row["id"], "name":row["name"], "admin":bool(row["admin"])}
            self.rotate(db, row["id"])
        return {"user":self.user,"csrf":self.csrf}

    def dispatch(self, db, path, data):
        if self.command == "POST":
            if not self.csrf or not compare_digest(self.headers.get("X-CSRF","").encode(), self.csrf.encode()):
                raise Problem(403,"Refresh the page and try again.")
            if path in ("/api/register","/api/login","/api/logout"):
                return self.authenticate(db,path,data)
            if path == "/api/password":
                if not self.user:
                    raise Problem(401,"Sign in to change your password.")
                db.execute("BEGIN IMMEDIATE")
                user_id = self.user["id"]
                row = db.execute("SELECT salt,password_hash FROM users WHERE id=?", (user_id,)).fetchone()
                current = data.get("current")
                if not isinstance(current,str) or len(current)>256 or not compare_digest(hashed(current,row["salt"]),row["password_hash"]):
                    raise Problem(403,"Current password is incorrect.")
                replace_password(db,user_id,data.get("password"))
                self.rotate(db,user_id)
                return {"user":self.user,"csrf":self.csrf}
        if self.command == "GET":
            if path == "/api/me":
                if not self.csrf:
                    self.rotate(db)
                return {"user":self.user,"csrf":self.csrf}
            if path == "/api/stats":
                return catalog.stats()
            if path == "/api/featured":
                return discovery.featured()
            if path == "/api/ventures":
                page = int(data.get("page",1))
                if not 1<=page<=100000:
                    raise ValueError("Invalid results page.")
                return discovery.ventures(page)
            if path == "/api/related":
                return discovery.related(data.get("id",""))
            if path == "/api/search":
                page = int(data.get("page",1))
                if not 1<=page<=100000:
                    raise ValueError("Invalid results page.")
                result = catalog.search(data.get("q","")[:240],data.get("category","")[:200],page)
                return {**result,"page_size":catalog.SIZE}
            if path == "/api/prompt":
                record = catalog.detail(data.get("id",""))
                if not record:
                    raise Problem(404,"Prompt not found.")
                return record
            if path == "/api/admin":
                if not self.user or not self.user["admin"]:
                    raise Problem(403,"Administrator access is required.")
                return {"users":db.execute("SELECT count(*) FROM users").fetchone()[0],
                        "projects":db.execute("SELECT count(*) FROM work_projects").fetchone()[0],
                        "prompts":catalog.stats()["total"],
                        "database_bytes":self.server.db_path.stat().st_size + (ROOT/"catalog.sqlite3").stat().st_size}
        if path.startswith("/api/work/") or path == "/api/library" or path.startswith("/api/library/"):
            if not self.user:
                raise Problem(401,"Sign in to open your workspace.")
            if path.startswith("/api/library"):
                return library.handle(self.command,path,data,db,self.user)
            return workspace.handle(self.command,path,data,db,self.user)
        raise Problem(404,"Page not found.")

    def run_request(self):
        self.cookie_out = ""
        try:
            hosts = {f"{name}:{self.server.server_port}" for name in ("localhost","127.0.0.1")}
            if self.headers.get("Host","").lower() not in hosts:
                raise Problem(403,"Use the local server address.")
            if self.command == "POST" and self.headers.get("Origin") not in (None,*["http://"+h for h in hosts]):
                raise Problem(403,"Cross-origin request rejected.")
            if len(self.path)>4096:
                raise Problem(414,"Address too long.")
            url = urlsplit(self.path)
            if not url.path.startswith("/api/"):
                if self.command != "GET":
                    raise Problem(405,"Method unavailable.")
                base = ROOT/"static"
                asset = (base/url.path.removeprefix("/static/")).resolve() if url.path.startswith("/static/") else base/"index.html"
                if base not in asset.parents or not asset.is_file():
                    raise Problem(404,"File not found.")
                return self.send(200,asset.read_bytes(),mimetypes.guess_type(asset)[0] or "application/octet-stream")
            data = {k:v[0] for k,v in parse_qs(url.query,max_num_fields=32).items()}
            if self.command == "POST":
                if self.headers.get_content_type()!="application/json":
                    raise Problem(415,"Send JSON data.")
                size = int(self.headers.get("Content-Length",0))
                if not 0<size<=1024*1024:
                    raise Problem(413,"Invalid request size.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict):
                    raise ValueError("Expected a JSON object.")
            with closing(connect(self.server.db_path)) as db, db:
                self.session(db)
                result = self.dispatch(db,url.path,data)
            self.send(200,result)
        except Problem as error:
            self.send(error.status,{"error":str(error)})
        except (ValueError,TypeError) as error:
            self.send(400,{"error":str(error)})
        except PermissionError as error:
            self.send(403,{"error":str(error)})
        except KeyError:
            self.send(404,{"error":"Item not found."})
        except (ConnectionError, TimeoutError):
            return
        except Exception:
            traceback.print_exc()
            self.send(500,{"error":"Local request failed. See server console."})

    do_GET = run_request
    do_POST = run_request


def make_server(port, path=ACCOUNT_DB):
    if not catalog.DB.exists():
        with closing(catalog.connect()) as db, db:
            db.executescript(catalog.SCHEMA)
    initialize(path)
    app = ThreadingHTTPServer(("127.0.0.1",port), Handler)
    app.db_path = path
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8765)
    accounts = parser.add_mutually_exclusive_group()
    accounts.add_argument("--grant-admin", metavar="ACCOUNT")
    accounts.add_argument("--reset-password", metavar="ACCOUNT")
    args = parser.parse_args()
    if args.reset_password:
        initialize(ACCOUNT_DB)
        with closing(connect(ACCOUNT_DB)) as db, db:
            row = db.execute("SELECT id FROM users WHERE name=?",(args.reset_password,)).fetchone()
            if not row:
                parser.error("Account not found.")
            password = getpass("New password (12–256 characters): ")
            if password != getpass("Confirm new password: "):
                parser.error("Passwords do not match.")
            try:
                replace_password(db,row["id"],password)
            except ValueError as error:
                parser.error(str(error))
        print("Password reset. Sign in again on each device.")
        return
    if args.grant_admin:
        initialize(ACCOUNT_DB)
        with closing(connect(ACCOUNT_DB)) as db, db:
            if not db.execute("UPDATE users SET admin=1 WHERE name=?", (args.grant_admin,)).rowcount:
                parser.error("Account does not exist. Register it in the app first.")
        print("Administrator access granted.")
        return
    try:
        app = make_server(args.port)
    except OSError as error:
        parser.exit(1,f"Could not start on port {args.port}: {error}. Try --port 8766.\n")
    print(f"Prompt Atlas is running at http://127.0.0.1:{app.server_port}  (Ctrl+C to stop)",flush=True)
    with app:
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

