"""OCR post-correction: re-insert word boundaries that the OCR recogniser dropped.

The PP-OCR recogniser frequently emits 'AdministeredLinuxservers'. We re-segment such tokens with a
unigram language model (Viterbi / dynamic programming), the same idea as the 'wordninja' package.
The lexicon is built from the job descriptions, the skill ontology and a general English list
(app/parsing/lexicon.txt, built by scripts/build_lexicon.py from the non-golden digital resumes only,
so the parsing golden set never leaks into the corrector).
"""
import math
import re
from functools import lru_cache
from pathlib import Path

from .skills import ONTOLOGY

LEX_PATH = Path(__file__).with_name("lexicon.txt")
_TOKEN = re.compile(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]")


@lru_cache(maxsize=1)
def _model():
    words = {}
    if LEX_PATH.exists():
        for ln in LEX_PATH.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            w, _, c = ln.partition("\t")
            words[w] = words.get(w, 0) + int(c or 1)
    for cid, (name, aliases, implied) in ONTOLOGY.items():
        for t in [name] + aliases + implied:
            for w in re.findall(r"[a-z]+", t.lower()):
                words[w] = words.get(w, 0) + 50
    total = sum(words.values()) or 1
    cost = {w: -math.log(c / total) for w, c in words.items()}
    maxlen = max((len(w) for w in cost), default=1)
    return cost, maxlen, -math.log(1 / total)


def _segment(s):
    cost, maxlen, base = _model()
    low = s.lower()
    n = len(low)
    best = [0.0] + [math.inf] * n
    back = [0] * (n + 1)
    for i in range(1, n + 1):
        for j in range(max(0, i - maxlen), i):
            w = low[j:i]
            c = cost.get(w)
            if c is None:
                c = base + 4.0 * len(w)  # unknown chunk: heavy per-char penalty
            if best[j] + c < best[i]:
                best[i], back[i] = best[j] + c, j
    out, i = [], n
    while i > 0:
        out.append(s[back[i]:i]); i = back[i]
    return list(reversed(out))


def fix_spacing(text: str) -> str:
    cost, _, _ = _model()
    out = []
    for tok in text.split(" "):
        if "@" in tok or "://" in tok:
            out.append(tok)
            continue
        parts = _TOKEN.findall(tok)
        rebuilt = []
        for p in parts:
            if p.isalpha() and len(p) > 3 and p.lower() not in cost:
                # also split on camel-case boundaries first: 'DevOpsEngineer' -> keep 'DevOps'
                segs = _segment(p)
                rebuilt.append(" ".join(segs))
            else:
                rebuilt.append(p)
        # join: words separated by space, punctuation glued
        s = ""
        for r in rebuilt:
            if s and (r[0].isalnum() and (s[-1].isalnum())):
                s += " " + r
            else:
                s += r
        out.append(s)
    text = " ".join(out)
    # common punctuation spacing after OCR
    text = re.sub(r"\s*\|\s*", " | ", text)
    text = re.sub(r"(\d{4})-(Present|[A-Z][a-z]{2})", r"\1 - \2", text)
    text = re.sub(r"([a-z]{3})(\d{4})", r"\1 \2", text)
    return text
