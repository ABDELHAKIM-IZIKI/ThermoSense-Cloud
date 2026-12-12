# Temperature alerts — step-by-step guide

```
YOUR PC                         GOOGLE CLOUD
simulate.py ──publish──▶ Pub/Sub topic "temperatures"
                              │ push (HTTP POST)
                              ▼
                     Cloud Run "temp-service"
                       ├─ every reading     → Firestore  temperatures/{eventId}
                       └─ temp > threshold  → Firestore  alerts/{eventId}  (only once)
                              │
                              ▼ real time
                     Cloud Run "temp-dashboard" (web page)  →  https://temp-dashboard-xxxx.run.app
```

**Why republishing the same event gives only one alert:** the alert's document ID
is the event's `eventId`. The service uses Firestore `create()`, which refuses to
create a document that already exists. A second copy of the same event is ignored.

---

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

# PART 3 — Prove that duplicates give one alert

On your PC:

```bash
python simulate.py --project REAL_ID --sensors 1 --count 1 --spike-chance 1 --duplicate-every 1
```

It publishes one hot reading **twice** (same `eventId`, two different Pub/Sub
message IDs). Result: **only one alert** on the dashboard and in Firestore.

Check in Cloud Shell:

```bash
# service logs: you should see "ALERT ..." then "Duplicate event ... skipping"
gcloud run services logs read temp-service --region $REGION --limit 20

# count alerts in Firestore
curl -s -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  "https://firestore.googleapis.com/v1/projects/$PROJECT_ID/databases/(default)/documents/alerts" \
  | grep -c '"name"'
```

Or look in the console: https://console.cloud.google.com/firestore/databases/-default-/data

---

# Troubleshooting

| Problem | Fix |
|---|---|
| `does not have permission to access projects instance [your-project-id]` | You didn't replace the placeholder. Redo **step 1** with your real ID. |
| `$PROJECT_ID` is empty after reopening Cloud Shell | Run the `export` lines from step 1 again. |
| Simulator: `NotFound: Resource not found (topic)` | Topic not created or wrong ID → step 4, check `--project`. |
| Simulator: `DefaultCredentialsError` | Run `gcloud auth application-default login` on your PC (step 10). |
| Simulator: `PermissionDenied` | Signed in with another account on your PC. Redo step 10 with the right account. |
| No data on the dashboard | Check service logs (Part 3). Check dashboard logs: `gcloud run services logs read temp-dashboard --region $REGION --limit 20`. Press Ctrl+F5. |\n| Subscription sends to the wrong service | `gcloud pubsub subscriptions list --format="table(name,pushConfig.pushEndpoint)"` must show the temp-service URL. Fix with `gcloud pubsub subscriptions modify-push-config temperatures-push --push-endpoint=TEMP_SERVICE_URL/ --push-auth-service-account=pubsub-invoker@$PROJECT_ID.iam.gserviceaccount.com` |\n| Dashboard logs show `403` / `PermissionDenied` on Firestore | Same fix as the service 403 row above (role `roles/datastore.user`). |
| Service logs show `403` when writing to Firestore | Give the service access (needs IAM rights; on a university account ask your teacher):<br>`PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')`<br>`gcloud projects add-iam-policy-binding $PROJECT_ID --member=serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com --role=roles/datastore.user` |
| Push subscription errors (old projects, created before April 2021) | `gcloud projects add-iam-policy-binding $PROJECT_ID --member=serviceAccount:service-$PROJECT_NUMBER@gcp-sa-pubsub.iam.gserviceaccount.com --role=roles/iam.serviceAccountTokenCreator` |
| A command says `permission denied` on a university account | Your account may not be allowed to do that step. Send the error to your teacher / admin. |
