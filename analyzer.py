"""
Review analyzer.

For every review we ask 4 typed questions:
  - sentiment : Choice  -> positive / neutral / negative
  - complaint_price, complaint_quality, complaint_delivery : Noul -> probability (0-1)

Two engines with the SAME output format:
  - "jev"  : real TypeSafe Jev API (needs TYPESAFE_API_KEY)
  - "mock" : simple keyword rules, so you can build/test the dashboard offline
"""
import csv
import io
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:  # load TYPESAFE_API_KEY from .env next to this file (not the current dir)
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass

ASPECTS = {
    "price": "Does the review complain about the price, cost, or poor value for money?",
    "quality": "Does the review complain about product quality, defects, or durability?",
    "delivery": "Does the review complain about shipping, late delivery, or damaged packaging?",
}

SENTIMENT_CRITERIA = {
    "positive": "The customer is happy or satisfied overall.",
    "neutral": "Mixed, factual, or no clear feeling either way.",
    "negative": "The customer is unhappy or disappointed overall.",
}

COMPLAINT_THRESHOLD = 0.5   # Noul probability at/above this = "this is a complaint"
LOW_CONFIDENCE = 0.70       # sentiment confidence below this = send to human review
MAX_REVIEWS = 1000
REVIEW_COLUMNS = ("review", "reviews", "review_text", "text", "comment", "comments", "content", "body")


def has_jev_key() -> bool:
    return bool(os.environ.get("TYPESAFE_API_KEY"))


# --------------------------------------------------------------------------- #
# Input parsing (pasted text or CSV)
# --------------------------------------------------------------------------- #
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def parse_pasted(text: str) -> list[str]:
    """Pasted text -> list of reviews.

    Blank lines separate reviews (so a review may span several lines).
    If there are no blank lines, every line is its own review.
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    chunks = re.split(r"\n\s*\n", text) if re.search(r"\n\s*\n", text) else text.split("\n")
    out = []
    for chunk in chunks:
        chunk = " ".join(_BULLET.sub("", line).strip() for line in chunk.split("\n")).strip()
        if chunk:
            out.append(chunk)
    return out


def parse_csv(raw: bytes) -> list[str]:
    """CSV bytes -> list of reviews. Looks for a 'review' column (or a close match)."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    if not text.strip():
        raise ValueError("The CSV file is empty.")

    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("The CSV file has no rows.")

    header = [h.strip().lower() for h in rows[0]]
    idx = next((header.index(c) for c in REVIEW_COLUMNS if c in header), None)
    if idx is not None:
        body = rows[1:]
    elif len(header) == 1:  # single column, no recognisable header -> treat all rows as reviews
        idx, body = 0, rows
        if header[0] in ("", "reviews"):
            body = rows[1:]
    else:
        raise ValueError(
            "Couldn't find a 'review' column. Found columns: " + ", ".join(h for h in rows[0] if h.strip())
        )
    return [r[idx].strip() for r in body if len(r) > idx and r[idx].strip()]


# --------------------------------------------------------------------------- #
# Engine 1: real Jev
# --------------------------------------------------------------------------- #
def _analyze_one_jev(text: str) -> dict:
    # Imported here so the project still runs without the SDK installed (mock mode)
    from typesafe_sdk import Choice, Noul, TypeSafeClient

    questions = {
        "sentiment": Choice(
            instructions="What is the overall sentiment of this product review?",
            criteria=SENTIMENT_CRITERIA,
        )
    }
    for name, question in ASPECTS.items():
        questions[f"complaint_{name}"] = Noul(instructions=question)

    try:
        # One request = all 4 questions answered in parallel by Jev
        with TypeSafeClient() as client:  # reads TYPESAFE_API_KEY from environment
            response = client.system_one(state={"review": text}, questions=questions)
        answers = response.answers
        row = {
            "sentiment": answers["sentiment"].choice,
            "sentiment_confidence": float(answers["sentiment"].confidence),
            "error": None,
        }
        for name in ASPECTS:
            row[f"complaint_{name}"] = float(answers[f"complaint_{name}"].noul)
        return row
    except Exception as e:  # one bad review must not kill the whole batch
        row = {"sentiment": "neutral", "sentiment_confidence": 0.0, "error": f"{type(e).__name__}: {e}"}
        row.update({f"complaint_{name}": 0.0 for name in ASPECTS})
        return row


def _analyze_jev(reviews: list[str], workers: int = 8) -> list[dict]:
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_analyze_one_jev, reviews))
    if rows and all(r["error"] for r in rows):
        raise RuntimeError("Jev failed for every review. First error: " + rows[0]["error"])
    return rows


# --------------------------------------------------------------------------- #
# Engine 2: offline mock (keyword rules) - NOT smart, just for testing the UI
# --------------------------------------------------------------------------- #
_POS = {"love", "loved", "great", "excellent", "amazing", "perfect", "happy", "good", "fantastic",
        "recommend", "awesome", "best", "satisfied", "works", "nice", "wonderful", "fast"}
_NEG = {"bad", "terrible", "awful", "broke", "broken", "late", "slow", "expensive", "disappointed",
        "disappointing", "worst", "poor", "cheap", "damaged", "refund", "overpriced", "waste",
        "flimsy", "defective", "stopped", "useless", "horrible", "pricey", "delayed", "missing"}
_NEGATORS = {"not", "no", "never", "isn't", "wasn't", "don't", "doesn't", "didn't", "cannot", "can't",
             "won't", "hardly", "nothing"}
_KEYWORDS = {
    "price": {"expensive", "overpriced", "price", "cost", "pricey", "money", "waste", "costly"},
    "quality": {"broke", "broken", "cheap", "defect", "defective", "flimsy", "quality", "poor", "stopped",
                "useless"},
    "delivery": {"late", "delivery", "shipping", "shipped", "damaged", "arrived", "package", "courier",
                 "delayed", "missing"},
}


def _analyze_one_mock(text: str) -> dict:
    tokens = re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())
    pos = neg = 0
    for i, w in enumerate(tokens):
        negated = any(t in _NEGATORS for t in tokens[max(0, i - 2):i])  # "not good", "never arrived"
        if w in _POS:
            neg, pos = (neg + 1, pos) if negated else (neg, pos + 1)
        elif w in _NEG:
            neg, pos = (neg, pos) if negated else (neg + 1, pos)
    words = set(tokens)
    sentiment = "positive" if pos > neg else "negative" if neg > pos else "neutral"
    row = {"sentiment": sentiment, "sentiment_confidence": 0.6 if pos == neg else 0.85, "error": None}
    for name, kws in _KEYWORDS.items():
        row[f"complaint_{name}"] = 0.9 if (words & kws) and neg > 0 else 0.05
    return row


def _analyze_mock(reviews: list[str]) -> list[dict]:
    return [_analyze_one_mock(r) for r in reviews]


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def analyze_reviews(reviews: list[str], engine: str = "auto") -> dict:
    """Returns {"engine", "rows", "summary"}."""
    reviews = [r.strip() for r in reviews if r and r.strip()]
    if not reviews:
        raise ValueError("No reviews to analyze. Paste some reviews or upload a CSV.")
    if len(reviews) > MAX_REVIEWS:
        raise ValueError(f"Too many reviews ({len(reviews)}). The limit is {MAX_REVIEWS} per run.")
    if engine not in ("auto", "jev", "mock"):
        raise ValueError(f"Unknown engine '{engine}'.")

    if engine == "auto":
        engine = "jev" if has_jev_key() else "mock"
    if engine == "jev" and not has_jev_key():
        raise ValueError("TYPESAFE_API_KEY is not set. Add it to .env or choose the mock engine.")

    results = _analyze_jev(reviews) if engine == "jev" else _analyze_mock(reviews)
    rows = []
    for i, (text, r) in enumerate(zip(reviews, results), start=1):
        r["id"] = i
        r["review"] = text
        r["needs_review"] = r["sentiment_confidence"] < LOW_CONFIDENCE
        rows.append(r)
    return {"engine": engine, "rows": rows, "summary": summarize(rows)}


def summarize(rows: list[dict]) -> dict:
    sentiment = {"positive": 0, "neutral": 0, "negative": 0}
    for r in rows:
        sentiment[r["sentiment"]] = sentiment.get(r["sentiment"], 0) + 1
    complaints = {
        name: sum(1 for r in rows if r[f"complaint_{name}"] >= COMPLAINT_THRESHOLD) for name in ASPECTS
    }
    return {
        "total": len(rows),
        "sentiment": sentiment,
        "complaints": complaints,
        "needs_review": sum(1 for r in rows if r["needs_review"]),
        "errors": sum(1 for r in rows if r.get("error")),
    }
