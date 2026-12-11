"""Editorial selections and nearby source variants for the supplied Studio editions."""
from contextlib import closing

import catalog


def ventures(page):
    with closing(catalog.connect()) as db:
        # These ten archives comprise the new startup collection within the cumulative edition.
        where = " WHERE number BETWEEN 100001 AND 200000 AND source GLOB 'Project_Prompt_Studio_200000_Part_*.zip'"
        count = db.execute("SELECT count(*) FROM prompts"+where).fetchone()[0]
        rows = db.execute("SELECT "+catalog.FIELDS+" FROM prompts"+where+
                          " ORDER BY number LIMIT ? OFFSET ?", (catalog.SIZE,(page-1)*catalog.SIZE))
        return {"items":[dict(row) for row in rows],"page":page,"page_size":catalog.SIZE,"total":count}


def featured():
    selected = ("P100001","P050001","P148001","P176001","P0001","P199901")
    with closing(catalog.connect()) as db:
        items = []
        for prompt_id in selected:
            row = db.execute("SELECT "+catalog.FIELDS+" FROM prompts WHERE id=?", (prompt_id,)).fetchone()
            if row:
                items.append(dict(row))
    return {"items":items}


def related(prompt_id):
    with closing(catalog.connect()) as db:
        record = db.execute("SELECT number,category,concept FROM prompts WHERE id=?", (prompt_id,)).fetchone()
        if not record:
            raise KeyError("Prompt")
        number,category,concept = record
        # Source bundles group variants by concept. Nearby IDs bound the comparison cost.
        rows = db.execute("SELECT "+catalog.FIELDS+""" FROM prompts
            WHERE number BETWEEN ? AND ? AND number<>? AND category=?
            ORDER BY CASE WHEN concept=? THEN 0 ELSE 1 END,abs(number-?),number LIMIT 6""",
            (number-120,number+120,number,category,concept,number))
        return {"items":[dict(row) for row in rows]}

