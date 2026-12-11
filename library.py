"""Private collections and reusable discovery searches."""
import catalog

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookmarks (
    owner INTEGER NOT NULL REFERENCES users(id), prompt_id TEXT NOT NULL,
    title TEXT NOT NULL, category TEXT NOT NULL, collection TEXT NOT NULL,
    PRIMARY KEY(owner,prompt_id));
CREATE TABLE IF NOT EXISTS saved_searches (
    id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
    label TEXT NOT NULL, q TEXT NOT NULL, category TEXT NOT NULL,
    UNIQUE(owner,q,category));
"""


def field(data,key,limit,default=""):
    value = data.get(key,default)
    if not isinstance(value,str) or len(value)>limit:
        raise ValueError(f"Invalid {key}.")
    return value.strip()


def handle(method,path,data,db,user):
    owner = user["id"]
    if method == "GET" and path == "/api/library":
        saved = db.execute("""SELECT prompt_id AS id,title,category,collection FROM bookmarks
                            WHERE owner=? ORDER BY collection,title""",(owner,))
        searches = db.execute("""SELECT id,label,q,category FROM saved_searches
                              WHERE owner=? ORDER BY label""",(owner,))
        return {"saved":[dict(row) for row in saved],"searches":[dict(row) for row in searches]}
    if method != "POST":
        raise KeyError(path)
    if path == "/api/library/save":
        record = catalog.detail(field(data,"id",32))
        if not record:
            raise KeyError("Prompt")
        collection = field(data,"collection",80) or "Favorites"
        db.execute("""INSERT INTO bookmarks VALUES(?,?,?,?,?)
                   ON CONFLICT(owner,prompt_id) DO UPDATE SET collection=excluded.collection""",
                   (owner,record["id"],record["title"],record["category"],collection))
    elif path == "/api/library/remove":
        db.execute("DELETE FROM bookmarks WHERE owner=? AND prompt_id=?",(owner,field(data,"id",32)))
    elif path == "/api/library/search":
        q, category, label = field(data,"q",240),field(data,"category",200),field(data,"label",100)
        if not (q or category) or not label:
            raise ValueError("Choose a query or category and enter a search name.")
        db.execute("""INSERT INTO saved_searches(owner,label,q,category) VALUES(?,?,?,?)
                   ON CONFLICT(owner,q,category) DO UPDATE SET label=excluded.label""",
                   (owner,label,q,category))
    elif path == "/api/library/forget":
        db.execute("DELETE FROM saved_searches WHERE owner=? AND id=?",(owner,int(data.get("id",""))))
    else:
        raise KeyError(path)
    return {"ok":True}

