#!/usr/bin/env python3
"""Temperature sensor simulator.

Publishes fake temperature readings to a Pub/Sub topic. Each reading carries a
unique eventId so the backend can deduplicate republished events.

Usage:
    python simulate.py --project MY_PROJECT
    python simulate.py --project MY_PROJECT --sensors 5 --interval 1
    python simulate.py --project MY_PROJECT --duplicate-every 5   # test dedup
"""
import argparse
import json
import random
import time
import uuid
from datetime import datetime, timezone

from google.cloud import pubsub_v1


class Sensor:
    """A sensor whose temperature drifts slowly, with occasional spikes."""

    def __init__(self, sensor_id: str, base: float, spike_chance: float):
        self.sensor_id = sensor_id
        self.base = base
        self.temp = base
        self.spike_chance = spike_chance

    def read(self) -> dict:
        if random.random() < self.spike_chance:
            self.temp += random.uniform(6, 12)          # sudden overheating
        else:
            self.temp += random.uniform(-0.8, 0.8)      # normal drift
            self.temp += (self.base - self.temp) * 0.2  # slowly return to normal
        self.temp = max(-10.0, min(80.0, self.temp))

        return {
            "eventId": f"{self.sensor_id}-{uuid.uuid4().hex[:12]}",
            "sensorId": self.sensor_id,
            "temperature": round(self.temp, 1),
            "unit": "C",
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        }


def publish(publisher, topic_path: str, reading: dict) -> str:
    data = json.dumps(reading).encode("utf-8")
    future = publisher.publish(topic_path, data=data, sensorId=reading["sensorId"])
    return future.result()  # Pub/Sub message ID


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish simulated temperatures to Pub/Sub.")
    parser.add_argument("--project", required=True, help="Google Cloud project ID")
    parser.add_argument("--topic", default="temperatures", help="Pub/Sub topic name")
    parser.add_argument("--sensors", type=int, default=3, help="number of simulated sensors")
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between rounds")
    parser.add_argument("--count", type=int, default=0, help="number of rounds (0 = forever)")
    parser.add_argument("--spike-chance", type=float, default=0.1,
                        help="probability that a reading spikes above normal")
    parser.add_argument("--duplicate-every", type=int, default=0,
                        help="republish the same event every N readings (0 = never)")
    args = parser.parse_args()

    publisher = pubsub_v1.PublisherClient()
    topic_path = publisher.topic_path(args.project, args.topic)

    sensors = [
        Sensor(f"sensor-{i + 1}", base=random.uniform(20, 25), spike_chance=args.spike_chance)
        for i in range(args.sensors)
    ]

    print(f"Publishing to {topic_path} (Ctrl+C to stop)")
    sent = 0
    rounds = 0
    try:
        while args.count == 0 or rounds < args.count:
            for sensor in sensors:
                reading = sensor.read()
                msg_id = publish(publisher, topic_path, reading)
                sent += 1
                print(f"[{reading['timestamp']}] {reading['sensorId']}: "
                      f"{reading['temperature']:>5} C  event={reading['eventId']}  msg={msg_id}")

                if args.duplicate_every and sent % args.duplicate_every == 0:
                    dup_id = publish(publisher, topic_path, reading)
                    print(f"    ↳ republished same event {reading['eventId']} (msg={dup_id})")
            rounds += 1
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped.")
    print(f"Published {sent} readings.")


if __name__ == "__main__":
    main()
