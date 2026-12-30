# Product Review Sorter

Paste product reviews or upload a CSV, and see at a glance how customers feel and what they complain about: price, quality or delivery.

![Dashboard](image_2.png)

## Features

- Sentiment for every review (positive, neutral, negative) with a confidence score
- Complaint detection for price, quality and delivery
- Low-confidence reviews are flagged for a person to check
- Filters and CSV download of the results
- Two engines: the TypeSafe Jev API, or a simple offline keyword engine for testing without a key

## Run

```bash
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy env.example .env          # macOS/Linux: cp env.example .env
python app.py
```

Open http://127.0.0.1:5000. Put your key in `.env` as `TYPESAFE_API_KEY`. Without a key, delete that line and the offline engine is used.

## Structure

- `app.py`: Flask routes
- `analyzer.py`: input parsing, both engines and the summary
- `templates/`, `static/`: the dashboard
- `sample_reviews.csv`, `reviews.txt`: made-up reviews to try
