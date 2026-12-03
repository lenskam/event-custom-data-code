#!/usr/bin/env python3
"""
HTTP entrypoint for the event-custom-data-code OpenHIM mediator.

OpenHIM routes POST /event-custom-data-code to this service. The service also
exposes GET /health for container and OpenHIM health checks.
"""

import logging
import sys

from adapters.http_adapter import run_http_server

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr,
)

if __name__ == '__main__':
    sys.exit(run_http_server())
