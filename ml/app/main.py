"""
ML service for the glove line monitor.

- Isolation Forest anomaly scoring on the latest sensor window (per poll)
- Population Stability Index (PSI) drift score: live feature distribution vs
  the training reference distribution
- Writes anomaly_score + psi back to InfluxDB under measurement `ml_predictions`
  so Grafana can overlay them on sensor trends.

Endpoints:
  GET /health          -> service up, model loaded?
  POST /train          -> fit Isolation Forest on recent normal-ish history
  POST /score          -> score latest reading, write to InfluxDB
"""
import os
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS
from pydantic import BaseModel
from sklearn.ensemble import IsolationForest

INFLUX_URL = os.getenv("INFLUX_URL", "http://localhost:8086")
INFLUX_TOKEN = os.getenv("INFLUX_TOKEN", "glove-line-token")
INFLUX_ORG = os.getenv("INFLUX_ORG", "glove-line")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "line1")

FEATURES = [
    "conveyor_speed_mps",
    "oven_temp_c",
    "latex_viscosity",
    "output_per_hour",
    "defects_per_hour",
    "motor_vibration_mm_s",
    "motor_temp_c",
]

CONTAMINATION = 0.05
WINDOW_MINUTES = 120  # training window
DRIFT_BINS = 10

app = FastAPI(title="Glove Line ML Service")
_state = {"model": None, "reference_hist": None}


def influx() -> InfluxDBClient:
    return InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG)


def fetch_window(minutes: int) -> pd.DataFrame:
    stop = datetime.now(timezone.utc)
    start = stop - timedelta(minutes=minutes)
    with influx() as client:
        tables = client.query_api().query(
            f'''
            from(bucket: "{INFLUX_BUCKET}")
              |> range(start: {start.isoformat()}, stop: {stop.isoformat()})
              |> filter(fn: (r) => r._measurement == "line_sensors")
            ''',
            org=INFLUX_ORG,
        )
    frames = []
    for t in tables:
        df = t.to_dataframe()
        if not df.empty:
            frames.append(df.set_index("_time")[["_value"]].rename(columns={"_value": t.records[0].get_field()}))
    if not frames:
        raise HTTPException(503, "No sensor data in InfluxDB yet — is the simulator + Node-RED running?")
    return pd.concat(frames, axis=1).dropna()


class TrainResult(BaseModel):
    trained_points: int
    features: list[str]


@app.post("/train", response_model=TrainResult)
def train() -> TrainResult:
    df = fetch_window(WINDOW_MINUTES)[FEATURES]
    if len(df) < 50:
        raise HTTPException(400, f"Need >=50 points to train, got {len(df)}. Let the simulator run longer.")

    model = IsolationForest(contamination=CONTAMINATION, random_state=42)
    model.fit(df.values)

    # Reference histograms for PSI (drift) comparison
    reference_hist = {f: np.histogram(df[f], bins=DRIFT_BINS, density=True)[0] for f in FEATURES}

    _state["model"] = model
    _state["reference_hist"] = reference_hist
    return TrainResult(trained_points=len(df), features=FEATURES)


def psi(expected: np.ndarray, actual: np.ndarray) -> float:
    expected = np.clip(expected, 1e-6, None)
    actual = np.clip(actual, 1e-6, None)
    expected = expected / expected.sum()
    actual = actual / actual.sum()
    return float(np.sum((actual - expected) * np.log(actual / expected)))


@app.post("/score")
def score() -> dict:
    model, ref = _state["model"], _state["reference_hist"]
    if model is None:
        raise HTTPException(409, "Model not trained. POST /train first.")

    latest = fetch_window(10).iloc[-1:]
    feats = latest[FEATURES]

    # Isolation Forest decision_function: more negative = more anomalous.
    # Normalise to 0-1 score for Grafana.
    raw = model.decision_function(feats.values)[0]
    anomaly_score = float(np.clip(-raw * 5, 0, 1))

    drift = {
        f: psi(ref[f], np.histogram(feats[f], bins=DRIFT_BINS, density=True)[0])
        for f in FEATURES
    }
    psi_mean = float(np.mean(list(drift.values())))

    ts = latest.index[0].to_pydatetime()
    point = (
        Point("ml_predictions")
        .time(ts, WritePrecision.S)
        .field("anomaly_score", anomaly_score)
        .field("psi", psi_mean)
    )
    with influx() as client:
        client.write_api(write_options=SYNCHRONOUS).write(
            bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point
        )

    return {
        "timestamp": ts.isoformat(),
        "anomaly_score": anomaly_score,
        "psi": psi_mean,
        "per_feature_psi": drift,
        "flagged": anomaly_score > 0.6 or psi_mean > 0.2,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model_trained": _state["model"] is not None}
