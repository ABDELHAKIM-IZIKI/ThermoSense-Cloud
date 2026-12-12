# Temperature alerts — step-by-step guide

## Architecture

![Architecture: simulate.py → Pub/Sub → temp-service → Firestore → temp-dashboard → Browser](images/architecture.png)

1. **simulate.py** (your PC) publishes one message per sensor reading to the Pub/Sub topic `temperatures`.
2. **Pub/Sub** pushes each message (HTTP POST) to the Cloud Run service **temp-service**.
3. **temp-service** saves every reading in Firestore `temperatures/{eventId}` and, if the
   temperature is above 30 °C, creates `alerts/{eventId}` (only once per event).
4. **temp-dashboard** (Cloud Run) reads Firestore and serves the web page + API `/api/data`.
5. The **browser** refreshes every second and only downloads the new readings.

## Message format

Each message sent by `simulate.py` to Pub/Sub contains one reading as JSON:

```json
{
  "eventId": "sensor-2-80f4c932734e",
  "sensorId": "sensor-2",
  "temperature": 22.8,
  "unit": "C",
  "timestamp": "2026-12-12T07:31:49.136+00:00"
}
```

| Field | Meaning |
|---|---|
| `eventId` | Unique ID of the reading (sensor name + random hex). Used as the Firestore document ID, which guarantees **one alert per event** |
| `sensorId` | Which sensor sent the reading (`sensor-1`, `sensor-2`, …) |

The sensor name is also attached as a Pub/Sub attribute (`sensorId`). Pub/Sub gives each
message its own message ID  different even when the same event is republished  so the
service relies on `eventId`, not on the message ID.

---

## Screenshots

### Simulator running on the PC

Each line is one message published to Pub/Sub (`event=` is the eventId, `msg=` is the Pub/Sub message ID).

![simulate.py output](images/simulation.png)

### ThermoAlert web dashboard

Live sensor cards, temperature chart with sensor checkboxes and time window, and searchable alerts and readings tables.

![ThermoAlert dashboard](images/dashboard.png)

### Cloud Run services

The two deployed services: `temp-service` (alert logic) and `temp-dashboard` (web page + API).

![gcloud run services list](images/cloud-run-services.png)


## Where each file goes

**In Cloud Shell** (folder `~/temperature-alerts/`):

```
~/temperature-alerts/
├── service/
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
└── web/
    ├── app.py
    ├── requirements.txt
    ├── Dockerfile
    └── static/
        └── index.html
```

**On your PC** (any folder, for example `C:\temperature-sim\`):

```
C:\temperature-sim\
├── simulate.py
└── requirements-simulator.txt
```

---

# PART 1 — In Cloud Shell

Open https://console.cloud.google.com and click the **`>_`** icon (top right).

### Step 1. Set your project ID ⚠️ most important step

Find your real project ID:

```bash
gcloud projects list
```

Copy the value in the **PROJECT_ID** column (e.g. `my-project-123456`).
**Do not type `your-project-id`** — replace `REAL_ID` below with your own value:

```bash
export PROJECT_ID=REAL_ID
export REGION=europe-west1
gcloud config set project $PROJECT_ID
echo $PROJECT_ID
```

`echo` must print your real ID.

> ⚠️ `export` is lost when Cloud Shell closes or restarts.
> Each time you come back, run the two `export` lines again before anything else.

### Step 2. Enable the services

```bash
gcloud services enable run.googleapis.com pubsub.googleapis.com \
  firestore.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
```

### Step 3. Create the Firestore database

```bash
gcloud firestore databases create --location=$REGION
```

If it says the database already exists, that's fine — continue.

### Step 4. Create the Pub/Sub topic

```bash
gcloud pubsub topics create temperatures
```

### Step 5. Deploy the alert service to Cloud Run

```bash
cd ~/temperature-alerts/service
gcloud run deploy temp-service --source . --region $REGION \
  --no-allow-unauthenticated --set-env-vars THRESHOLD=30
cd ~/temperature-alerts
```

If it asks to create an Artifact Registry repository, answer **Y**.

### Step 6. Connect Pub/Sub to Cloud Run

```bash
gcloud iam service-accounts create pubsub-invoker --display-name "Pub/Sub invoker"

gcloud run services add-iam-policy-binding temp-service --region $REGION \
  --member=serviceAccount:pubsub-invoker@$PROJECT_ID.iam.gserviceaccount.com \
  --role=roles/run.invoker

SERVICE_URL=$(gcloud run services describe temp-service --region $REGION --format='value(status.url)')
echo $SERVICE_URL

gcloud pubsub subscriptions create temperatures-push --topic temperatures \
  --push-endpoint=$SERVICE_URL/ \
  --push-auth-service-account=pubsub-invoker@$PROJECT_ID.iam.gserviceaccount.com \
  --ack-deadline=30
```

### Step 7. Deploy the web dashboard (no Firebase needed)

```bash
cd ~/temperature-alerts/web
gcloud run deploy temp-dashboard --source . --region $REGION \
  --allow-unauthenticated --set-env-vars THRESHOLD=30
cd ~/temperature-alerts
```

At the end it prints a **Service URL** like `https://temp-dashboard-xxxx.run.app`.
Open it: that's your dashboard. It reads Firestore on the server and refreshes
every 2 seconds. The top right shows `Project: <your id> · Live · N readings`.

Keep `THRESHOLD` the same as in step 5.

---

# PART 2 — On your PC

Do this **after Part 1** (the topic must exist).

### Step 9. Install the tools (only once)

1. **Python**: https://www.python.org/downloads/ — tick **"Add Python to PATH"**.
2. **Google Cloud CLI**: https://cloud.google.com/sdk/docs/install

### Step 10. Install and log in (only once)

Open a terminal (cmd or PowerShell) in `C:\temperature-sim\`:

```bash
pip install -r requirements-simulator.txt
gcloud auth application-default login
```

The browser opens: sign in with **the same Google account** as in Cloud Shell.

### Step 11. Run the simulator

Replace `REAL_ID` with your project ID:

```bash
python simulate.py --project REAL_ID
```

Open your dashboard (the Service URL from step 7): temperatures appear live and
alerts appear when a value goes above 30 °C. Stop with **Ctrl+C**.

Options:

```bash
python simulate.py --project REAL_ID --sensors 5 --interval 1   # more sensors, faster
python simulate.py --project REAL_ID --spike-chance 0.3         # more alerts
python simulate.py --project REAL_ID --count 10                 # stop after 10 rounds
```

---

---

