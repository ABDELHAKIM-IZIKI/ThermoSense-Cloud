"""Cloud Run service: receives Pub/Sub push messages with temperature readings.

- Every reading is stored in   temperatures/{eventId}
- Readings above THRESHOLD create  alerts/{eventId}

Using the eventId as the document ID makes processing idempotent: if the same
event is delivered or republished again, the alert already exists and create()
fails with AlreadyExists, so there is still exactly one alert in Firestore.
"""
import base64
import json
import logging
import os
from datetime import datetime

from flask import Flask, request
from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore

logging.basicConfig(level=logging.INFO)

app = Flask(__name__)
db = firestore.Client()
THRESHOLD = float(os.environ.get("THRESHOLD", "30"))


@app.get("/")
def health():
    return {"status": "ok", "threshold": THRESHOLD}


@app.post("/")
def receive():
    envelope = request.get_json(silent=True)
    if not envelope or "message" not in envelope:
        return "Bad Request: not a Pub/Sub push message", 400

    # Parse and validate. Malformed messages are acknowledged (204) and logged,
    # otherwise Pub/Sub would retry them forever.
    try:
        data = json.loads(base64.b64decode(envelope["message"]["data"]))
        event_id = str(data["eventId"])
        sensor_id = str(data["sensorId"])
        temperature = float(data["temperature"])
        timestamp = datetime.fromisoformat(str(data["timestamp"]).replace("Z", "+00:00"))
        if not event_id or "/" in event_id:
            raise ValueError(f"invalid eventId {event_id!r}")
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        logging.warning("Dropping malformed message: %s", exc)
        return "", 204

    # 1) Store the reading. set() with the same ID is naturally idempotent.
    db.collection("temperatures").document(event_id).set({
        "eventId": event_id,
        "sensorId": sensor_id,
        "temperature": temperature,
        "unit": data.get("unit", "C"),
        "timestamp": timestamp,
        "receivedAt": firestore.SERVER_TIMESTAMP,
    })

    # 2) Create an alert only once per event.
    if temperature > THRESHOLD:
        try:
            db.collection("alerts").document(event_id).create({
                "eventId": event_id,
                "sensorId": sensor_id,
                "temperature": temperature,
                "threshold": THRESHOLD,
                "timestamp": timestamp,
                "createdAt": firestore.SERVER_TIMESTAMP,
            })
            logging.info("ALERT %s: %s at %.1f C (threshold %.1f)",
                         event_id, sensor_id, temperature, THRESHOLD)
        except AlreadyExists:
            logging.info("Duplicate event %s: alert already recorded, skipping", event_id)

    # Any 2xx acknowledges the message. Other errors raise -> 500 -> Pub/Sub retries.
    return "", 204


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")), debug=True)
