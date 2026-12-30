"""A tiny note store in one JSON file."""

import json
import re
from pathlib import Path


def slug(title):
    return re.sub(r"[^a-z0-9]", "-", title.lower())


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def add(path, title):
    notes = load(path)
    notes.append({"title": title, "slug": slug(title)})
    Path(path).write_text(json.dumps(notes), encoding="utf-8")
    return notes[-1]
