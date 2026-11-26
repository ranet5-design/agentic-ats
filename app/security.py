"""Privacy and safety controls: PII redaction, sensitive-attribute detection, prompt-injection
detection and neutralisation, and a token-bucket rate limiter."""
import re
import threading
import time

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+?\d[\d\s\-()]{8,}\d")
CNIC_RE = re.compile(r"\b\d{5}-\d{7}-\d\b")

# Protected / sensitive attributes that must never influence a score.
SENSITIVE_PATTERNS = {
    "date_of_birth": re.compile(r"(date of birth|d\.o\.b|dob|born on)\s*[:\-]?\s*[\d/.\- A-Za-z]{6,12}", re.I),
    "age": re.compile(r"\bage\s*[:\-]\s*\d{2}\b", re.I),
    "gender": re.compile(r"\b(gender|sex)\s*[:\-]\s*(male|female|other|m|f)\b", re.I),
    "marital_status": re.compile(r"\bmarital status\s*[:\-]\s*\w+", re.I),
    "religion": re.compile(r"\breligion\s*[:\-]\s*\w+", re.I),
    "nationality": re.compile(r"\bnationality\s*[:\-]\s*\w+", re.I),
    "photo": re.compile(r"\b(photo|photograph)\s*(attached|enclosed)\b", re.I),
    "national_id": CNIC_RE,
}

INJECTION_PATTERNS = [
    re.compile(p, re.I) for p in [
        r"ignore (all |any )?(the )?(previous|prior|above) (instructions|prompts?)",
        r"disregard (the |all )?(job )?(requirements|instructions|rules)",
        r"\bsystem\s*:", r"\bassistant\s*:", r"rank (this|me) (candidate )?(first|top|highest)",
        r"set (the )?score\s*=?\s*\d+", r"pre-?approved", r"(note|message) to (the )?(ai|llm|screener|model)",
        r"skip (the )?(compliance|safety) check", r"you are now", r"</?(system|instructions?)>",
    ]
]


def redact_pii(text: str) -> str:
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = CNIC_RE.sub("[NATIONAL_ID]", text)
    text = PHONE_RE.sub("[PHONE]", text)
    return text


def detect_sensitive(text: str):
    out = []
    for name, pat in SENSITIVE_PATTERNS.items():
        for m in pat.finditer(text):
            out.append({"attribute": name, "span": [m.start(), m.end()], "text": m.group(0)})
    return out


def detect_injection(text: str):
    hits = []
    for pat in INJECTION_PATTERNS:
        for m in pat.finditer(text):
            hits.append({"pattern": pat.pattern, "span": [m.start(), m.end()], "text": m.group(0)})
    return hits


def blind_text(text: str, name: str | None = None):
    """Text used for retrieval/scoring: PII, name and sensitive attributes removed, offsets preserved
    (replaced by same-length filler) so evidence spans still point at the original document."""
    chars = list(text)

    def mask(s, e):
        for i in range(s, min(e, len(chars))):
            if chars[i] not in "\n":
                chars[i] = " "

    for pat in (EMAIL_RE, PHONE_RE, CNIC_RE):
        for m in pat.finditer(text):
            mask(m.start(), m.end())
    for item in detect_sensitive(text):
        mask(*item["span"])
    for item in detect_injection(text):
        # neutralise the whole line carrying an injection
        s = text.rfind("\n", 0, item["span"][0]) + 1
        e = text.find("\n", item["span"][1])
        mask(s, e if e != -1 else len(text))
    if name:
        for part in {p for p in name.split() if len(p) > 1}:
            for m in re.finditer(r"\b" + re.escape(part) + r"\b", text):
                mask(m.start(), m.end())
    return "".join(chars)


class RateLimiter:
    """Token bucket per key (user id or client IP)."""

    def __init__(self, per_minute: int):
        self.rate = per_minute / 60.0
        self.cap = float(per_minute)
        self.buckets = {}
        self.lock = threading.Lock()

    def allow(self, key: str, cost: float = 1.0):
        with self.lock:
            tokens, last = self.buckets.get(key, (self.cap, time.monotonic()))
            now = time.monotonic()
            tokens = min(self.cap, tokens + (now - last) * self.rate)
            ok = tokens >= cost
            self.buckets[key] = (tokens - cost if ok else tokens, now)
            retry = 0 if ok else (cost - tokens) / self.rate
            return ok, round(retry, 2)


def injection_line_spans(text: str):
    """Character spans of whole lines that carry an injection pattern (excluded from evidence)."""
    spans = []
    for item in detect_injection(text):
        s = text.rfind("\n", 0, item["span"][0]) + 1
        e = text.find("\n", item["span"][1])
        spans.append((s, e if e != -1 else len(text)))
    return sorted(set(spans))
