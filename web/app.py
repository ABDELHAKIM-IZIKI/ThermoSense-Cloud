"""Dashboard service (Cloud Run): serves the web page and reads Firestore.

No Firebase needed. The page calls /api/data every 2 seconds; this service
reads the latest readings and alerts from Firestore with its Cloud Run
service account and returns them as JSON.
"""
import logging
import os

from flask import Flask, jsonify, send_from_directory
from google.cloud import firestore

logging.basicConfig(level=logging.INFO)

app = Flask(__name__, static_folder="static")
db = firestore.Client()
THRESHOLD = float(os.environ.get("THRESHOLD", "30"))
MAX_READINGS = int(os.environ.get("MAX_READINGS", "150"))
MAX_ALERTS = int(os.environ.get("MAX_ALERTS", "50"))


def _iso(value):
    return value.isoformat() if value is not None else None


def _reading(doc):
    d = doc.to_dict()
    return {
        "eventId": d.get("eventId", doc.id),
        "sensorId": d.get("sensorId"),
        "temperature": d.get("temperature"),
        "timestamp": _iso(d.get("timestamp")),
    }


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/data")
def data():
    desc = firestore.Query.DESCENDING
    readings = [
        _reading(doc)
        for doc in db.collection("temperatures")
        .order_by("timestamp", direction=desc).limit(MAX_READINGS).stream()
    ]
    alerts = [
        _reading(doc)
        for doc in db.collection("alerts")
        .order_by("timestamp", direction=desc).limit(MAX_ALERTS).stream()
    ]

    total_alerts = len(alerts)
    try:
        total_alerts = int(db.collection("alerts").count().get()[0][0].value)
    except Exception as exc:  # count() not available: fall back to listed alerts
        logging.warning("Alert count failed: %s", exc)

    resp = jsonify({
        "projectId": db.project,
        "threshold": THRESHOLD,
        "readings": readings,
        "alerts": alerts,
        "totalAlerts": total_alerts,
    })
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), debug=True)
