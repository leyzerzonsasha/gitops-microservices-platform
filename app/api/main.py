from __future__ import annotations

import os
import random
import time
from typing import Callable

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

APP_VERSION = os.getenv("APP_VERSION", "0.1.0")
GIT_SHA = os.getenv("GIT_SHA", "local")
ENV_NAME = os.getenv("ENV_NAME", "local")

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests processed",
    ["method", "path", "status", "version"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path", "version"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)

# Runtime chaos state (used to trigger Argo Rollouts canary auto-rollback in demos)
chaos_state = {
    "error_rate": float(os.getenv("CHAOS_ERROR_RATE", "0.0")),
    "latency_ms": int(os.getenv("CHAOS_LATENCY_MS", "0")),
}

app = FastAPI(title="GitOps Order API", version=APP_VERSION)


@app.middleware("http")
async def record_red_metrics(request: Request, call_next: Callable) -> Response:
    start = time.perf_counter()
    path = request.url.path
    status_code = "500"
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    finally:
        if path not in ("/metrics", "/healthz", "/readyz"):
            duration = time.perf_counter() - start
            REQUEST_COUNT.labels(
                method=request.method,
                path=path,
                status=status_code,
                version=APP_VERSION,
            ).inc()
            REQUEST_LATENCY.labels(
                method=request.method,
                path=path,
                version=APP_VERSION,
            ).observe(duration)


@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict:
    return {"status": "ready", "version": APP_VERSION}


@app.get("/version")
def version() -> dict:
    return {
        "service": "order-api",
        "version": APP_VERSION,
        "git_sha": GIT_SHA,
        "environment": ENV_NAME,
    }


@app.get("/api/orders")
def list_orders() -> dict:
    if chaos_state["latency_ms"] > 0:
        time.sleep(chaos_state["latency_ms"] / 1000.0)
    if chaos_state["error_rate"] > 0.0 and random.random() < chaos_state["error_rate"]:
        raise HTTPException(status_code=500, detail="Injected chaos failure")

    return {
        "version": APP_VERSION,
        "git_sha": GIT_SHA,
        "orders": [
            {"id": "ord-101", "item": "cluster-node", "status": "shipped"},
            {"id": "ord-102", "item": "gateway-route", "status": "processing"},
        ],
    }


@app.post("/chaos")
def configure_chaos(error_rate: float = 0.0, latency_ms: int = 0) -> dict:
    if not 0.0 <= error_rate <= 1.0:
        raise HTTPException(status_code=400, detail="error_rate must be between 0.0 and 1.0")
    if latency_ms < 0 or latency_ms > 5000:
        raise HTTPException(status_code=400, detail="latency_ms must be between 0 and 5000")

    chaos_state["error_rate"] = error_rate
    chaos_state["latency_ms"] = latency_ms
    return {"chaos": chaos_state, "version": APP_VERSION}


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)