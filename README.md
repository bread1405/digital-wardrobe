# Smart Wardrobe

## Start (Python 3.10+)
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    cp .env.example .env             # Windows: copy .env.example .env
    python app.py
Dann http://127.0.0.1:5000 öffnen.

## API-Keys (in `.env`)
- `GEMINI_API_KEY`: aus Google AI Studio (aistudio.google.com). Bildanalyse und Outfit-Auswahl.
- `OPENWEATHER_API_KEY`: von openweathermap.org. Neue Keys brauchen teils etwas, bis sie aktiv sind.

Ohne Keys laufen Stichwort-/Farberkennung, Regel-Outfits und Mock-Wetter (12 °C).
Mit KI-Key werden Bilder und Teiledaten an die Gemini-API gesendet.

## Aufbau
`app.py` Routen, DB, Wetter · `ai.py` Prompts und Fallback · `schema.sql` Datenmodell
