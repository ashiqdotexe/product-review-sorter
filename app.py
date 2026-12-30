from pathlib import Path

from flask import Flask, jsonify, render_template, request

from analyzer import (
    ASPECTS,
    COMPLAINT_THRESHOLD,
    LOW_CONFIDENCE,
    analyze_reviews,
    has_jev_key,
    parse_csv,
    parse_pasted,
)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB upload cap


@app.get("/")
def index():
    return render_template(
        "index.html",
        aspects=list(ASPECTS),
        threshold=COMPLAINT_THRESHOLD,
        low_confidence=LOW_CONFIDENCE,
        jev_key=has_jev_key(),
    )


@app.post("/api/analyze")
def analyze():
    """Accepts a form with: engine, and either `text` (pasted reviews) or `file` (CSV)."""
    engine = request.form.get("engine", "auto")
    text = request.form.get("text", "")
    upload = request.files.get("file")
    try:
        if upload and upload.filename:
            reviews = parse_csv(upload.read())
        else:
            reviews = parse_pasted(text)
        return jsonify(analyze_reviews(reviews, engine))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:
        app.logger.exception("analysis failed")
        return jsonify(error=f"Analysis failed: {e}"), 500


@app.get("/api/sample")
def sample():
    path = Path(__file__).resolve().parent / "sample_reviews.csv"
    return jsonify(reviews=parse_csv(path.read_bytes()))


@app.errorhandler(413)
def too_large(_):
    return jsonify(error="File too large (max 5 MB)."), 413


if __name__ == "__main__":
    # use_reloader=False: the reloader watches venv/ and restarts mid-request when the
    # Jev SDK is first imported (new .pyc files), which kills the upload.
    app.run(debug=True, use_reloader=False, port=5000)
