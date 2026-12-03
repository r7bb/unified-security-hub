"""Unified Security Hub REST API (runs behind the ALB). GitHub webhooks go to a separate Lambda (D18)."""

from fastapi import FastAPI

from .routers import findings, health, projects, scans, targets

app = FastAPI(title="Unified Security Hub", version="0.1.0")
app.include_router(health.router)
app.include_router(scans.router)
app.include_router(findings.router)
app.include_router(targets.router)
app.include_router(projects.router)
