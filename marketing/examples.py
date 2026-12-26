"""Recréation avec une archive officielle, sans accès social."""

import sys, json
from pathlib import Path
from prices import parse, datetime, PARIS, stories, FUELS
from media import produce, caption
from app import DEFAULT

if __name__ == "__main__":
    rows = parse(Path(sys.argv[1]).read_bytes(), datetime.now(PARIS))
    opts = stories(rows, dict(DEFAULT, fuels=FUELS), {})
    story = next(s for s in opts if s["k"] == 0)
    story["cta"] = DEFAULT["cta"]
    folder = Path("examples")
    produce(story, folder)
    (folder / "description.txt").write_text(caption(story, "facebook") + "\n")
    (folder / "prix.json").write_text(
        json.dumps(story["proof"], ensure_ascii=False, indent=2)
    )
