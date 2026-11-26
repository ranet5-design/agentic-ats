"""Build the OCR post-correction lexicon (app/parsing/lexicon.txt).

Sources: job descriptions, digital (non-scanned) resumes OUTSIDE the parsing golden set, and the
scikit-learn English stop-word list. The golden set is excluded so the parsing evaluation stays honest.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS  # noqa: E402

from app.parsing.parser import parse_file  # noqa: E402

golden = set(json.loads((ROOT / "data/golden/parsing_golden.json").read_text()))
manifest = json.loads((ROOT / "data/resumes/manifest.json").read_text())
cnt = Counter()
for m in manifest:
    if m["id"] in golden or m["format"] == "scan":
        continue
    t = parse_file(ROOT / "data/resumes" / m["file"])["text"]
    cnt.update(w.lower() for w in re.findall(r"[A-Za-z]+", t))
for f in (ROOT / "data/jobs").glob("*.txt"):
    cnt.update(w.lower() for w in re.findall(r"[A-Za-z]+", f.read_text(encoding="utf-8")))
for w in ENGLISH_STOP_WORDS:
    cnt[w] += 20
# single letters other than 'a' create spurious splits
for w in list(cnt):
    if len(w) == 1 and w not in ("a",):
        del cnt[w]
out = ROOT / "app/parsing/lexicon.txt"
out.write_text("\n".join(f"{w}\t{c}" for w, c in cnt.most_common()), encoding="utf-8")
print(f"lexicon: {len(cnt)} words -> {out}")
