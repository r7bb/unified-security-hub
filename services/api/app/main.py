"""Unified Security Hub REST API and webhook receiver (runs on EC2 behind the ALB)."""

from fastapi import FastAPI

from .routers import findings, health, scans, targets, webhooks

app = FastAPI(title="Unified Security Hub", version="0.1.0")
app.include_router(health.router)
app.include_router(scans.router)
app.include_router(findings.router)
app.include_router(targets.router)
app.include_router(webhooks.router)
