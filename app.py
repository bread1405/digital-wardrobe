"""Smart Wardrobe: Routen, Datenbank, Wetter."""
import os, sqlite3, uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, send_from_directory, url_for
from PIL import Image, ImageOps
import ai

load_dotenv()
BASE = Path(__file__).parent
DB, UPLOADS = BASE / "wardrobe.db", BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)
app = Flask(__name__)
app.config.update(SECRET_KEY=os.urandom(24), MAX_CONTENT_LENGTH=15 * 1024 * 1024)

def query(sql, args=()):
    with closing(sqlite3.connect(DB)) as con, con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, args).fetchall()]

with closing(sqlite3.connect(DB)) as con:
    con.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))

def get_weather(city):
    """OpenWeatherMap, ohne Key oder bei Fehler Mock-Wetter."""
    w = {"city": city, "temp": 12.0, "rain": False, "wind": 3.0, "desc": "bewölkt", "mock": True}
    offset = None
    if key := os.getenv("OPENWEATHER_API_KEY"):
        try:
            r = requests.get("https://api.openweathermap.org/data/2.5/weather", timeout=6,
                             params={"q": city, "appid": key, "units": "metric", "lang": "de"})
            r.raise_for_status()
            d = r.json()
            w.update(city=d["name"], temp=d["main"]["temp"], wind=d["wind"]["speed"],
                     rain=d["weather"][0]["main"] in ("Rain", "Drizzle", "Thunderstorm"),
                     desc=d["weather"][0]["description"], mock=False)
            offset = timezone(timedelta(seconds=d["timezone"]))
        except (requests.RequestException, KeyError, ValueError):
            pass
    hour = datetime.now(offset).hour
    w["daytime"] = "Morgen" if 5 <= hour < 11 else "Tag" if hour < 17 else "Abend" if hour < 22 else "Nacht"
    return w

@app.before_request
def same_origin():
    """Blockt POSTs von fremden Webseiten auf die lokale App."""
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and origin != request.host_url.rstrip("/"):
        abort(403)

@app.context_processor
def constants():
    return {"categories": ai.CATEGORIES, "occasions": ai.OCCASIONS}

@app.route("/", methods=["GET", "POST"])
def index():
    city = request.values.get("city") or os.getenv("CITY", "Frankfurt am Main")
    weather, outfits, note = get_weather(city), None, None
    occasion = request.form.get("occasion", "entspannt")
    if request.method == "POST":
        if occasion not in ai.OCCASIONS: abort(400)
        clean = query("SELECT * FROM items WHERE in_laundry = 0")  # harte Filterregel
        raw, note = ai.suggest(clean, occasion, request.form.get("wish", "")[:300], weather)
        by_id = {i["id"]: i for i in clean}
        outfits = [{**o, "parts": [by_id[i] for i in o["ids"]]} for o in raw]
    return render_template("index.html", weather=weather, outfits=outfits, note=note,
                           occasion=occasion, city=city)

@app.post("/wear")
def wear():
    ids = request.form.getlist("ids", type=int)
    washing = set(request.form.getlist("wash", type=int))
    for i in ids:
        query("UPDATE items SET wear_count = wear_count + 1, in_laundry = ? WHERE id = ? AND in_laundry = 0",
              (int(i in washing), i))
    flash("Outfit angezogen. Wear-Count und Wäsche sind aktualisiert.")
    return redirect(url_for("index"))

def clean_fields(data):
    """Validiert Werte aus Formular oder KI."""
    def level(v):
        try: return min(5, max(1, int(v)))
        except (TypeError, ValueError): return 3
    hexval = str(data.get("color_hex", ""))
    valid_hex = len(hexval) == 7 and hexval[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in hexval[1:])
    category = data.get("category")
    return (str(data.get("name") or "Unbenannt")[:80],
            category if category in ai.CATEGORIES else "Oberteil",
            hexval if valid_hex else "#808080", str(data.get("color_name") or "grau")[:30],
            level(data.get("warmth")), level(data.get("formality")))

@app.route("/wardrobe", methods=["GET", "POST"])
def wardrobe():
    if request.method == "POST":
        text = request.form.get("description", "").strip()
        file, filename = request.files.get("image"), None
        if file and file.filename:
            filename = f"{uuid.uuid4().hex}.jpg"
            try:
                img = ImageOps.exif_transpose(Image.open(file.stream)).convert("RGB")
                img.thumbnail((1200, 1200))
                img.save(UPLOADS / filename, quality=85)
            except (OSError, Image.DecompressionBombError):
                flash("Bild nicht lesbar. Nutze JPG, PNG oder WebP.")
                return redirect(url_for("wardrobe"))
        if not (text or filename):
            flash("Lade ein Bild hoch oder beschreibe das Teil.")
            return redirect(url_for("wardrobe"))
        data, note = ai.analyze_item(text, UPLOADS / filename if filename else None)
        # Eigene Angaben haben Vorrang vor der KI
        data.update({k: v for k in ("name", "category") if (v := request.form.get(k))})
        query("INSERT INTO items (name,category,color_hex,color_name,warmth,formality,image_path,notes)"
              " VALUES (?,?,?,?,?,?,?,?)", (*clean_fields(data), filename, text))
        flash(note or "Teil hinzugefügt.")
        return redirect(url_for("wardrobe"))
    cat = request.args.get("category")
    items = query("SELECT * FROM items WHERE ? IS NULL OR category = ? ORDER BY id DESC", (cat, cat))
    return render_template("wardrobe.html", items=items, cat=cat)

@app.post("/item/<int:item_id>/<action>")
def item_action(item_id, action):
    if action == "laundry":
        query("UPDATE items SET in_laundry = 1 - in_laundry WHERE id = ?", (item_id,))
    elif action == "edit":
        query("UPDATE items SET name=?,category=?,color_hex=?,color_name=?,warmth=?,formality=?,notes=? WHERE id=?",
              (*clean_fields(request.form), request.form.get("notes", "")[:500], item_id))
    elif action == "delete":
        rows = query("SELECT image_path FROM items WHERE id = ?", (item_id,))
        query("DELETE FROM items WHERE id = ?", (item_id,))
        if rows and rows[0]["image_path"]:
            (UPLOADS / rows[0]["image_path"]).unlink(missing_ok=True)
    else:
        abort(404)
    return redirect(request.referrer or url_for("wardrobe"))

@app.route("/uploads/<path:name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
