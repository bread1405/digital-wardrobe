"""KI-Aufrufe (Google Gemini) und Regel-Fallback."""
import colorsys, itertools, json, os, re
from PIL import Image

CATEGORIES = ["Oberteil", "Hose/Rock", "Schuhe", "Jacke", "Layering", "Accessoire"]
OCCASIONS = {"formell": 5, "arbeit": 4, "date": 4, "entspannt": 2, "outdoor": 2, "sport": 1}
COLORS = {"schwarz": "#1a1a1a", "weiß": "#f5f5f5", "grau": "#808080", "navy": "#1f2a44",
          "blau": "#2f6fb0", "rot": "#b3312c", "grün": "#3f7d4f", "oliv": "#6b6b3a",
          "gelb": "#e3c033", "orange": "#d9772b", "rosa": "#e59ab0", "lila": "#73519c",
          "braun": "#6f4a31", "beige": "#cdb994"}
KEYWORDS = {"Schuhe": "schuh|sneaker|stiefel|boots|sandale|loafer|pumps",
            "Jacke": "jacke|mantel|parka|blazer|anorak",
            "Layering": "pullover|hoodie|cardigan|strick|weste|sweat",
            "Hose/Rock": "hose|jeans|rock|shorts|chino|leggings",
            "Accessoire": "schal|mütze|gürtel|uhr|tasche|kette|brille|cap"}

def has_ai():
    return bool(os.getenv("GEMINI_API_KEY"))

def ask_json(prompt, image_path=None):
    """Schickt Text (und optional ein JPEG) an Gemini und liest das JSON-Objekt."""
    from google import genai
    from google.genai import types
    contents = [prompt]
    if image_path:
        with open(image_path, "rb") as f:
            contents.insert(0, types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))
    with genai.Client(api_key=os.getenv("GEMINI_API_KEY"),
                      http_options=types.HttpOptions(timeout=90_000)) as client:  # ms
        response = client.models.generate_content(
            model=os.getenv("LLM_MODEL", "gemini-3.8-flash"), contents=contents,
            config=types.GenerateContentConfig(response_mime_type="application/json"))
    return json.loads(response.text)

def nearest_color(rgb):
    dist = lambda h: sum((int(h[i:i+2], 16) - c) ** 2 for i, c in zip((1, 3, 5), rgb))
    return min(COLORS, key=lambda n: dist(COLORS[n]))

def guess_item(text, path):
    """Fallback: Stichwörter aus dem Text, sonst Farbe aus der Bildmitte."""
    t = text.lower()
    category = next((c for c, rx in KEYWORDS.items() if re.search(rx, t)), "Oberteil")
    color = next((c for c in sorted(COLORS, key=len, reverse=True) if c in t), None)
    hexval = COLORS.get(color, "#808080")
    if not color and path:
        with Image.open(path) as im:
            w, h = im.size
            rgb = im.crop((w//4, h//4, w*3//4, h*3//4)).resize((1, 1)).getpixel((0, 0))
        color, hexval = nearest_color(rgb), "#%02x%02x%02x" % rgb
    warm = 5 if re.search("winter|daune|woll|parka|stiefel", t) else 1 if re.search("shorts|sandale|tank|leinen", t) else 3
    formal = 5 if re.search("anzug|sakko|hemd|pumps", t) else 1 if re.search("sport|jogging|lauf", t) else 2 if re.search("shirt|hoodie|sneaker|jeans", t) else 3
    return {"name": text[:60] or f"{category} {color or ''}".strip(), "category": category,
            "color_hex": hexval, "color_name": color or "grau", "warmth": warm, "formality": formal}

def analyze_item(text, path):
    """Kategorisiert ein neues Teil. Rückgabe: (Felder, Hinweis oder None)."""
    if not has_ai():
        return guess_item(text, path), "Ohne KI-Key geschätzt, bitte prüfen."
    prompt = (f"Analysiere dieses Kleidungsstück. Beschreibung: {text!r}. Antworte nur mit JSON: "
              f'{{"name":str,"category":eine von {CATEGORIES},"color_hex":"#rrggbb",'
              '"color_name":str (deutsch),"warmth":1-5,"formality":1-5}')
    try:
        return ask_json(prompt, path), None
    except Exception as e:
        return guess_item(text, path), f"KI nicht erreichbar ({type(e).__name__}), Werte geschätzt."

def hsl(hexval):
    r, g, b = (int(hexval[i:i+2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return h * 360, s, l

def is_neutral(item):
    _, s, l = hsl(item["color_hex"])
    return s < .2 or l < .2 or l > .85 or item["color_name"].lower() in ("navy", "beige")

def harmony(items):
    """Bewertet die Farben: (Punkte, Begründung)."""
    accents = [i for i in items if not is_neutral(i)]
    names = ", ".join(dict.fromkeys(i["color_name"] for i in items))
    if not accents:
        return 3, f"Neutrals ({names}): ruhig und sicher kombinierbar."
    if len(accents) == 1:
        return 4, f"Neutrals + Akzent: {accents[0]['color_name']} ({accents[0]['name']}) setzt den Blickpunkt."
    hues = [hsl(i["color_hex"])[0] for i in accents]
    gaps = [min(abs(a-b), 360-abs(a-b)) for a, b in itertools.combinations(hues, 2)]
    if max(gaps) <= 25:
        return 3, f"Ton-in-Ton ({names}): verwandte Farbtöne wirken geschlossen."
    if max(gaps) <= 60:
        return 2, f"Analog ({names}): benachbarte Farben, harmonisch mit etwas Spannung."
    if len(accents) == 2 and min(gaps) >= 150:
        return 3, f"Komplementär ({names}): bewusster, kräftiger Kontrast."
    return 0, f"Bunter Mix ({names}): mutig, ggf. ein Teil durch ein neutrales ersetzen."

def rule_outfits(items, occasion, w):
    temp = w["temp"]
    warmth = 1 if temp >= 22 else 2 if temp >= 16 else 3 if temp >= 9 else 4 if temp >= 2 else 5
    fit = lambda i: abs(i["formality"] - OCCASIONS[occasion]) * 2 + abs(i["warmth"] - warmth)
    slots = ["Oberteil", "Hose/Rock", "Schuhe"]
    if temp < 16 or w["rain"] or w["wind"] > 8: slots.append("Jacke")
    if temp < 9: slots.append("Layering")
    pools = [sorted((i for i in items if i["category"] == s), key=fit)[:4] for s in slots]
    pools = [p for p in pools if p]
    combos = sorted(itertools.product(*pools), key=lambda c: harmony(c)[0]*2 - sum(map(fit, c)), reverse=True)
    result, used = [], []
    for c in combos:
        ids = {i["id"] for i in c}
        if all(len(ids & u) <= len(ids) - 2 for u in used):  # mind. 2 Teile anders
            used.append(ids)
            result.append({"ids": [i["id"] for i in c], "farbe": harmony(c)[1],
                           "passung": f"Regelbasiert für „{occasion}“ bei {temp:.0f} °C"
                                      + (", Regen: Jacke mitnehmen." if w["rain"] else ".")})
        if len(result) == 3: break
    return result

def suggest(items, occasion, wish, weather):
    """items enthält nur saubere Teile. Rückgabe: (Outfits, Hinweis oder None)."""
    by_id = {i["id"]: i for i in items}
    def valid(o):
        ids = o.get("ids", [])
        if len(set(ids)) != len(ids) or not all(x in by_id for x in ids): return False
        cats = [by_id[x]["category"] for x in ids]
        need = {"Oberteil", "Hose/Rock"} | ({"Schuhe"} & {i["category"] for i in items})
        return need <= set(cats) and all(cats.count(c) == 1 for c in set(cats) - {"Accessoire", "Layering"})
    note = "Ohne KI-Key: Regelmodus (Freitext wird nicht ausgewertet)."
    if has_ai():
        slim = [{k: v for k, v in i.items() if k not in ("image_path", "in_laundry")} for i in items]
        prompt = ("Du bist Stylist. Stelle 1 bis 3 komplette Outfits nur aus diesen Teilen zusammen "
                  "(Oberteil, Hose/Rock, Schuhe falls vorhanden; Jacke/Layering/Accessoire nach Wetter). "
                  f"Anlass: {occasion}. Wunsch: {wish!r}. Wetter: {json.dumps(weather)}. Teile: {json.dumps(slim)}. "
                  'Antworte nur mit JSON: {"outfits":[{"ids":[int],"farbe":"Farbharmonie-Begründung",'
                  '"passung":"Passung zu Anlass und Wetter"}]}')
        try:
            outfits = [o for o in ask_json(prompt)["outfits"] if valid(o)][:3]
            if outfits: return outfits, None
            note = "KI-Antwort war ungültig, Regelmodus verwendet."
        except Exception as e:
            note = f"KI nicht erreichbar ({type(e).__name__}), Regelmodus verwendet."
    return [o for o in rule_outfits(items, occasion, weather) if valid(o)], note
