# Glove Line Monitor — Learning & Project Roadmap

A week-by-week plan to go from "this stack is new to me" to a working end-to-end project you can
demo in an interview. Each phase ends with a checkpoint — do not move on until the checkpoint works.

Total: ~6–8 weeks at 8–10 hours/week. Compress or stretch as needed.

---

## Phase 0 — Concepts (Week 1) · 4–6 hrs

**Goal:** Understand *why* each tool exists before touching any of it.

| Tool | What it is | Why manufacturing uses it |
|---|---|---|
| MQTT | Lightweight pub/sub messaging protocol | Sensors broadcast readings without knowing who's listening; tiny footprint for edge devices |
| Node-RED | Low-code flow editor for wiring data/automation | Engineers wire sensor → alert → database flows without writing code; industry standard for IoT glue |
| InfluxDB | Time-series database | Production data is timestamped readings; optimized for "show me temperature for the last 3 hours", not relational joins |
| Grafana | Visualization/alerting layer | The shop-floor screen everyone watches — KPIs, trends, alarms |
| Time-series basics | Timestamps, windows, downsampling, retention | You can't keep raw 5-second data forever; you aggregate and age it out |
| Model drift | Live data distribution shifts away from training data | ML models silently rot in production; drift metrics (like PSI) are how you detect it |

**Do:**
1. Watch Node-RED's official intro video (~5 min).
2. Skim InfluxDB's "Key concepts" doc page (data model: bucket → measurement → field/tag).
3. Read about the **Population Stability Index (PSI)** — one or two blog posts. This is your drift metric.
4. Read up on **Isolation Forest** (how anomalies are detected without labels).
5. Learn manufacturing vocabulary: **OEE** (Availability × Performance × Quality), defect rate,
   control limits, downtime. You'll use these words in every interview answer.

**Checkpoint:** You can explain in 2–3 sentences each: what MQTT pub/sub is, why InfluxDB
instead of Postgres for sensor data, and what model drift means.

---

## Phase 1 — Get the skeleton running (Week 1–2) · 6–8 hrs

**Goal:** The whole stack running with zero understanding — correctness comes later.

**Do (in order, fix problems as they appear):**
1. Install Docker Desktop (if not installed). Confirm with `docker --version`.
2. `cd glove-line-monitor && docker compose up -d --build`
   — starts mosquitto, InfluxDB, Node-RED, Grafana, and builds the ML container.
3. In a second terminal: `cd simulator && pip install -r requirements.txt && python simulator.py`
   — you should see JSON sensor readings printed every 5 seconds.
4. Open http://localhost:8086 → log in (`admin`/`adminpassword`) → Data Explorer →
   check `line_sensors` fields are arriving.
5. Open http://localhost:1880 (Node-RED). **Important:** the hand-written `flows.json` may not
   import cleanly. If the MQTT-in node shows a red square or "disconnected" indicator, rebuild the
   flow manually — it's only 4 nodes: `mqtt in (factory/line1/sensors)` →
   `function: threshold alerts` → split to `debug` + `influxdb out`. You'll need to create the
   MQTT broker connection (host: `mosquitto`, port 1883) and the InfluxDB connection
   (host: `influxdb`, org `glove-line`, token `glove-line-token`, bucket `line1`) inside Node-RED's
   UI — this 20-minute exercise is itself valuable learning.
6. Open http://localhost:3000 (Grafana, `admin`/`admin`) → dashboard "Glove Line 1 — Operations
   & ML". If any panel is red, open the panel → edit → run the Flux query → fix errors one by one
   (typical issues: wrong bucket name, org mismatch, token missing).

**Checkpoint:** Grafana panels fill with live data as the simulator runs. One KPI stat tile
moving + one time-series panel drawing. Take a screenshot — this is your first portfolio artifact.

---

## Phase 2 — Understand what you just ran (Week 2–3) · 8–10 hrs

**Goal:** Be able to explain every wire in the system.

**Do:**
1. **MQTT:** In Node-RED, add a second `mqtt in` node subscribing to `factory/line1/#` with a
   debug node. See raw payloads. Then run `mosquitto_pub` (or another small script) to publish
   your own fake machine `line2` — verify it appears.
2. **InfluxDB data model:** Use the InfluxDB UI to run Flux queries yourself:
   ```flux
   from(bucket: "line1")
     |> range(start: -1h)
     |> filter(fn: (r) => r._measurement == "line_sensors" and r._field == "oven_temp_c")
   ```
   Then add `|> aggregateWindow(every: 5m, fn: mean)` and see what changes.
3. **Node-RED:** Read the threshold-alert function code line by line. Add a new rule
   (e.g., output_per_hour < 2000 → alert). Verify it fires.
4. **Simulator:** Open `simulator.py` and trace each injected fault: viscosity drift, temp spikes,
   bearing degradation. Change a parameter (e.g., make the bearing fail faster), restart, and
   watch the effect in Grafana.
5. **Grafana:** Edit one existing panel, then build one new panel from scratch —
   "Latex viscosity over time" with a threshold line at 45.

**Checkpoint:** You can whiteboard the full data path (sensor → MQTT → Node-RED → InfluxDB →
Grafana) and answer "what happens at each arrow?"

---

## Phase 3 — ML service (Week 3–5) · 10–12 hrs

**Goal:** Actually train, score, and monitor the model — and understand it.

**Prerequisite:** ≥1 hour of data accumulated (the simulator publishes every 5s → 720 points/hour).

**Do:**
1. `curl -X POST http://localhost:8000/train` — fit Isolation Forest on the last 2h window.
   Read `/train` in `ml/app/main.py`: what window it uses, the contamination parameter,
   how the reference histograms for PSI are built.
2. `curl -X POST http://localhost:8000/score` — see the JSON response: `anomaly_score`, `psi`,
   `per_feature_psi`, `flagged`.
3. Check Grafana: the "anomaly score overlay" and "drift (PSI)" panels should show a point.
4. **Automate scoring:** extend the Node-RED flow with an `inject` node (every 5 min) →
   `http request` node → POST http://ml-service:8000/score. Now scoring runs itself.
5. **Force a drift event** and watch PSI react:
   - Option A: edit the simulator to make viscosity drift 10× faster.
   - Option B: stop the simulator, change setpoints, restart.
   - Score again → PSI should exceed 0.1 (shift) or 0.2 (major shift) → red on the Grafana panel.
   - Re-train the model (`POST /train`) → PSI returns toward 0. This "drift → retrain → recover"
     story is the single best interview narrative this project gives you.
6. **Write a short validation note** in `docs/validation.md` (this replaces the deleted docs
   folder — just create the file): what the model scores, how PSI thresholds were chosen,
   what a false positive looked like, and one paragraph on the "rigorous test plan" for the
   model (their job-description wording). This document is what separates your project from
   every other tutorial clone.

**Checkpoint:** You can demo live: spike → anomaly score rises → PSI exceeds 0.2 → retrain →
PSI recovers, all visible in Grafana.

---

## Phase 4 — Polish & portfolio (Week 5–6) · 6–8 hrs

**Goal:** Make the repo interview-ready and record the demo.

**Do:**
1. **Demo video** (3–5 min, screen recording, narrate casually): live dashboard → temp spike →
   Node-RED alert → anomaly overlay → drift panel → retrain. Upload to YouTube (unlisted is fine)
   and put the link at the top of the README.
2. **Add architecture diagram** to README — draw.io or even an annotated screenshot of the
   Node-RED flow.
3. **Repo hygiene:** pin the repo, name the project clearly (rename the GitHub repo from
   `ML-project` to something like `industrial-iot-ml-monitor` — descriptions beat generic names),
   add topics (`grafana`, `influxdb`, `node-red`, `mqtt`, `time-series`, `anomaly-detection`,
   `model-drift`).
4. **Resume bullets** (only after everything genuinely works):
   - "Built an end-to-end industrial monitoring stack (MQTT, Node-RED, InfluxDB, Grafana)
     streaming simulated production-line sensor data with KPI dashboards and automated alerting"
   - "Developed ML anomaly detection and PSI-based model-drift monitoring services (FastAPI,
     scikit-learn) with drift-triggered retraining surfaced in Grafana"
5. **Interview prep:** prepare 3 stories from this project — (a) why time-series DB for sensors,
   (b) the drift → retrain story, (c) how you validated the model before "deploying" it.

**Checkpoint:** Repo pinned, video linked, bullets on resume, you can tell story (b) in 90 seconds.

---

## Phase 5 — Stretch goals (optional, Weeks 7–8)

Pick at most one — depth beats breadth:

- **Predictive maintenance:** add a second ML endpoint that predicts remaining useful life from
  the bearing-degradation curve (linear fit or gradient boosting). Then Grafana shows
  "days until failure."
- **Real hardware:** replace the simulator with a ~RM50 ESP32 + DHT22 publishing real MQTT.
  One real sensor in the demo video makes it far more credible.
- **Grafana alerting:** configure native Grafana alert rules (email/webhook) instead of the
  Node-RED threshold flow — learn the alerting side of Grafana, which the Hartalega JD mentions.

---

## Common pitfalls

- **Docker networking:** from the host, services are at `localhost:<port>`; from inside a
  container, they're at `http://<service-name>:<internal-port>`. Node-RED and the ML service
  must use `influxdb:8086`, not `localhost:8086`.
- **InfluxDB token:** if any write fails with 401/403, the token in the config doesn't match
  `DOCKER_INFLUXDB_INIT_ADMIN_TOKEN`. Wipe the volume (`docker compose down -v`) and re-init.
- **Node-RED InfluxDB out node** with InfluxDB 2.x: the node may still ask for a v1-style
  database name. The v2 path is the `influxdb-client` style connection (org + token) —
  check the node's dropdown for "flux" option. If stuck, write to Influx from a small Node-RED
  function node using an HTTP POST to `/api/v2/write`.
- **Impatience:** the ML phase needs ≥1 hour of accumulated data. Start the simulator early,
  let it run, do Phase 2 reading while it fills.

---

## Progress tracker

- [ ] Phase 0 — concepts understood
- [ ] Phase 1 — stack runs, Grafana shows live data
- [ ] Phase 2 — can explain every wire; edited + built a panel
- [ ] Phase 3 — train/score automated; drift → retrain demo works; validation.md written
- [ ] Phase 4 — video, README polish, repo pinned, resume updated
- [ ] Phase 5 (optional) — one stretch goal
