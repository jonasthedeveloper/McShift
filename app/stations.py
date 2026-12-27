"""Station dictionary from the People Scheduler Stations Guide (Combined).

Station codes read from a schedule are looked up here. The dictionary is stored
in the database so it can be updated without changing the OCR logic. Matching
is exact: a code that is not in the guide becomes UNKNOWN STATION. The printer's
code is never changed automatically (for example GRINI is not treated as GRINIV).
"""
from .http_util import Fail

SOURCE = "People Scheduler Stations Guide - Combined"

# (code, station name, area) exactly as listed in the supplied guide.
DEFAULT_STATIONS = [
    ("FCA", "Front Counter Assembly", "Service Area / FC Assembly"),
    ("FCR", "Front Counter Runner", "Service Area / FC Assembly"),
    ("FCP", "Front Counter Presenter", "Service Area / FC Assembly"),
    ("FCEX", "Front Counter Exeditor", "Service Area / FC Assembly"),
    ("FCOT", "Front Counter Order Taker", "Service Area / FC Assembly"),
    ("BC", "Beverages & Dessert", "Service Area / Beverages & Dessert"),
    ("BCA", "Beverage Cell Assembler", "Service Area / Beverages & Dessert"),
    ("BCI", "Beverage Cell Initiator", "Service Area / Beverages & Dessert"),
    ("BCE", "Beverage Cell Expeditor", "Service Area / Beverages & Dessert"),
    ("MCBC", "McCafe Corder", "Service Area / McCafe"),
    ("MCBA", "", "Service Area / McCafe"),
    ("FF", "French Fries", "Service Area / Fries / HB"),
    ("TS", "Table Service", "Service Area / Table Service"),
    ("GR", "Grill", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GRINIV", "Ground Floor Initiator", "Production Area / Grill Breakfast"),
    ("GRFINI", "Grill Initiator", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GREG", "Grill Eggs", "Production Area / Grill Breakfast"),
    ("GRFCX", "Grill Chicken Expert", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GRAS", "Grill Assembler", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GRPREP", "Grill Prepping", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GRHCK", "Grill Hotcake", "Production Area / Grill Breakfast"),
    ("GRFIN", "Grill Finisher / Grill Initiator (VTS)", "Production Area / Grill Breakfast; Grill Regulars"),
    ("GRFP", "Grill Fried Products", "Production Area / Grill Regulars"),
]
# Fix a typo-safe name for FCEX (kept explicit so the guide text is exact).
DEFAULT_STATIONS[3] = ("FCEX", "Front Counter Expeditor", "Service Area / FC Assembly")

UNKNOWN = "UNKNOWN STATION"


def _clean_code(code):
    return " ".join(str(code or "").upper().split())[:20]


def default_map():
    """{code: name} from the built-in guide."""
    return {code: name for code, name, _area in DEFAULT_STATIONS}


def seed(c):
    """Fill the station table with guide entries that are not stored yet."""
    for code, name, area in DEFAULT_STATIONS:
        c.execute("INSERT OR IGNORE INTO stations(code, name, area, active, source) VALUES(?,?,?,1,?)",
                  (code, name, area, SOURCE))


def load(c):
    """Return {code: name} for active stations (database, seeded from the guide)."""
    rows = c.execute("SELECT code, name FROM stations WHERE active=1").fetchall()
    if not rows:
        return default_map()
    return {str(r["code"]).upper(): str(r["name"] or "") for r in rows}


def list_all(c):
    return [dict(r) for r in c.execute(
        "SELECT code, name, area, active, source, updated FROM stations ORDER BY area, code")]


def lookup(station_map, code):
    """Return (name, known). Known means the code is in the guide; name may be blank."""
    key = _clean_code(code)
    if not key or not station_map:
        return None, False
    if key in station_map:
        return station_map[key], True
    # A cell can join station labels for one continuous shift: "GRINI / GR".
    parts = [p.strip() for p in key.replace("|", "/").split("/") if p.strip()]
    if len(parts) > 1 and all(p in station_map for p in parts):
        names = [station_map[p] for p in parts if station_map[p]]
        return " / ".join(dict.fromkeys(names)) or None, True
    return None, False


def route(c, method, path, query, body, user, need):
    if path == "/api/stations":
        if method == "GET":
            need(user["role"] in ("admin", "manager"), 403, "Administrators and managers only.")
            return {"source": SOURCE, "stations": list_all(c)}
        need(method == "POST", 405, "Method not allowed.")
        need(user["role"] == "admin", 403, "Administrators only.")
        code = _clean_code(body.get("code"))
        need(1 <= len(code) <= 20 and all(ch.isalnum() or ch in "-_." for ch in code), 400,
             "Station code must be 1 to 20 letters, digits, dash, dot or underscore.")
        name = " ".join(str(body.get("name", "")).split())[:80]
        area = " ".join(str(body.get("area", "")).split())[:80]
        need(name, 400, "Enter the station name.")
        old = c.execute("SELECT name, area FROM stations WHERE code=?", (code,)).fetchone()
        c.execute("INSERT INTO stations(code, name, area, active, source, updated) VALUES(?,?,?,1,?,CURRENT_TIMESTAMP) "
                  "ON CONFLICT(code) DO UPDATE SET name=excluded.name, area=excluded.area, active=1, updated=CURRENT_TIMESTAMP",
                  (code, name, area or (old["area"] if old else "Added by administrator"), "Administrator"))
        from . import db
        db.log(c, user["id"], "Updated station dictionary", f"{code} -> {name}")
        return {"ok": True, "stations": list_all(c)}
    return None
