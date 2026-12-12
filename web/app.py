"""ThermoAlert dashboard service (Cloud Run): serves the web page and reads Firestore.

No Firebase needed. The page calls /api/data every second.

To keep Firestore reads low, the page only asks for what is NEW:
  GET /api/data                      -> first load: latest readings and alerts
  GET /api/data?since=<ms>           -> only documents written after <ms>
  GET /api/data?since=<ms>&counts=1  -> same, plus total counts (asked every ~10 s)

"New" is based on receivedAt / createdAt (the server time when the alert service
wrote the document), so late or out-of-order events are never missed. A small
overlap is re-read on purpose; the page de-duplicates by eventId.
"""
import logging
import os
from datetime import datetime, timedelta, timezone

from flask import Flask, jsonify, request, send_from_directory
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

logging.basicConfig(level=logging.INFO)

app = Flask(__name__, static_folder="static")
db = firestore.Client()

THRESHOLD = float(os.environ.get("THRESHOLD", "30"))
INITIAL_READINGS = int(os.environ.get("INITIAL_READINGS", "600"))
INITIAL_ALERTS = int(os.environ.get("INITIAL_ALERTS", "200"))
MAX_NEW = 500                      # cap per incremental request
OVERLAP = timedelta(seconds=2)     # re-read window so nothing slips between polls

DESC = firestore.Query.DESCENDING
ASC = firestore.Query.ASCENDING


def _ms(value):
    return int(value.timestamp() * 1000) if value is not None else None


def _doc(doc, written_field):
    d = doc.to_dict()
    return {
        "eventId": d.get("eventId", doc.id),
        "sensorId": d.get("sensorId"),
        "temperature": d.get("temperature"),
        "ts": _ms(d.get("timestamp")),          # event time (for the chart)
        "written": _ms(d.get(written_field)),   # server write time (for the cursor)
    }


def _count(collection):
    try:
        return int(db.collection(collection).count().get()[0][0].value)
    except Exception as exc:
        logging.warning("count(%s) failed: %s", collection, exc)
        return None


def _latest(collection, written_field, limit):
    query = db.collection(collection).order_by(written_field, direction=DESC).limit(limit)
    return [_doc(d, written_field) for d in query.stream()]


def _since(collection, written_field, since_dt):
    query = (db.collection(collection)
             .where(filter=FieldFilter(written_field, ">", since_dt))
             .order_by(written_field, direction=ASC)
             .limit(MAX_NEW))
    return [_doc(d, written_field) for d in query.stream()]


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/data")
def data():
    since = request.args.get("since", type=int)
    want_counts = since is None or request.args.get("counts") == "1"

    if since is None:
        readings = _latest("temperatures", "receivedAt", INITIAL_READINGS)
        alerts = _latest("alerts", "createdAt", INITIAL_ALERTS)
    else:
        since_dt = datetime.fromtimestamp(since / 1000, tz=timezone.utc) - OVERLAP
        readings = _since("temperatures", "receivedAt", since_dt)
        alerts = _since("alerts", "createdAt", since_dt)

    written = [r["written"] for r in readings + alerts if r["written"]]
    cursor = max(written + ([since] if since else [])) if (written or since) else None

    body = {
        "projectId": db.project,
        "threshold": THRESHOLD,
        "readings": readings,
        "alerts": alerts,
        "cursor": cursor,
        "serverTime": _ms(datetime.now(timezone.utc)),
    }
    if want_counts:
        body["totalReadings"] = _count("temperatures")
        body["totalAlerts"] = _count("alerts")

    resp = jsonify(body)
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), debug=True)
