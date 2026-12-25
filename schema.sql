CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  category TEXT NOT NULL CHECK (category IN ('Oberteil','Hose/Rock','Schuhe','Jacke','Layering','Accessoire')),
  color_hex TEXT NOT NULL DEFAULT '#808080',
  color_name TEXT NOT NULL DEFAULT 'grau',
  warmth INTEGER NOT NULL DEFAULT 3 CHECK (warmth BETWEEN 1 AND 5),
  formality INTEGER NOT NULL DEFAULT 3 CHECK (formality BETWEEN 1 AND 5),
  in_laundry INTEGER NOT NULL DEFAULT 0,
  wear_count INTEGER NOT NULL DEFAULT 0,
  image_path TEXT,
  notes TEXT NOT NULL DEFAULT ''
);
