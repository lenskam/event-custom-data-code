#!/usr/bin/env python3
"""
event-custom-data-code Mediator (slimmed for OpenFN Approach B).

Runs as an HTTP service exposing only registration, configuration, health,
and run-status endpoints:

- GET /health — heartbeat (OpenHIM uses this to show the mediator online)
- GET /version — git SHA, build date, per-mapping-file sha256
- GET /metrics — Prometheus metrics
- GET /runs/{id} — structured run status
- GET/PUT /admin/mappings/{type} — mapping version admin (admin bearer token)
- POST /admin/reload — reload config + mappings without restart

Extract + Transform + Load are owned by OpenFN (see openfn/).

Usage:
    python3 event-orgunit-custom-code.py
"""

import logging
import sys

from adapters.http_adapter import run_http_server

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)

if __name__ == '__main__':
    sys.exit(run_http_server())
