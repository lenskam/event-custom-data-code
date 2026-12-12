# Installation

Deploy the `event-custom-data-code` mediator locally or on the remote VPS
(`165.211.23.6`). The mediator runs as a Docker container on the external
`openhim-network` so OpenHIM can route `POST /event-custom-data-code` to it.

## Prerequisites

- Python 3.11+
- Docker Engine and Docker Compose v2
- DHIS2 server with API access (production or DHIS2 PLAY for testing)
- OpenHIM Core (for mediator channel routing)
- `curl`, `jq`, `docker-compose` (see Table 14 in the technical documentation)

## Step 1 — Clone the repository

```bash
git clone <repository-url>
cd event-custom-data-code
git checkout dev/mediator-openfn-integration
```

## Step 2 — Configure environment

Copy the environment template and fill in real values:

```bash
cp .env.example .env
```

Edit `.env` with your configuration. Mandatory settings:

| Variable | Description | Example |
|----------|-------------|---------|
| `DHIS2_BASE_URL` | DHIS2 server base URL (no `/api` path) | `http://165.211.23.6:5001` |
| `OPENHIM_DHIS2_CHANNEL` | OpenHIM channel path forwarding to DHIS2 | `/dhis2-api` |
| `ATTRIBUTE_CODE` | DHIS2 attribute holding the custom code | `code_bunec` |
| `EVENTS_QUERY_PARAMS` | DHIS2 event query parameters | `orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS&programStage=k0wtavEb314&fields=...` |
| `DHIS2_USER` / `DHIS2_PASS` | DHIS2 Basic Auth credentials | `mhealth-api` / `...` |
| `DHIS2_PAT` | DHIS2 Personal Access Token (recommended, takes priority) | `your_pat_token` |

Authentication: choose **either** Basic Auth (`DHIS2_USER`/`DHIS2_PASS`) **or**
a Personal Access Token (`DHIS2_PAT`). If the PAT is set, it takes priority.

## Step 3 — Configure mapping files

OrgUnit → custom code mapping (mandatory by default):

```bash
MAPPING_CSV_PATH=mappings/orgunit_mapping.csv
MAPPING_CSV_DELIMITER=,
MAPPING_CSV_UID_COL=orgUnit_uid
MAPPING_CSV_CODE_COL=custom_code
```

The shipped `mappings/orgunit_mapping.csv` contains headers only. Populate it
with real orgUnit UID → custom code pairs before running in production.

Optional DataElement and Option mapping files live in `mappings/` and are
enabled via `TRANSFORM_DATAELEMENTS` / `TRANSFORM_OPTIONS`.

## Step 4 — Build and run

### Docker Compose (recommended)

```bash
docker compose --env-file .env up -d
```

The service runs `http_mediator.py` on port `3005` inside the
`openhim-network` (not published to the host). OpenHIM routes
`POST /event-custom-data-code` to it.

Verify the container is running:

```bash
docker compose ps
```

### Direct installation (no Docker)

```bash
pip install -r requirements.txt

# One-shot CLI/stdin mediator
echo '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}' | python3 event-orgunit-custom-code.py

# Long-running HTTP service
HTTP_HOST=0.0.0.0 HTTP_PORT=3005 python3 http_mediator.py
```

## Step 5 — Verify it works

Health check:

```bash
# From inside the container or via OpenHIM channel
curl -s http://event-custom-data-code:3005/health
# {"status": "ok", "service": "event-custom-data-code"}

# Prometheus metrics endpoint (L4 monitoring)
curl -s http://event-custom-data-code:3005/metrics
```

Run a daily export:

```bash
./run_daily.sh --days-back 1
```

## Step 6 — Daily batch job (systemd timer)

Install and enable the systemd timer for daily exports at 02:00:

```bash
sudo cp systemd/event-orgunit-custom-code.service /etc/systemd/system/
sudo cp systemd/event-orgunit-custom-code.timer /etc/systemd/system/
sudo sed -i "s|/opt/openhim-mediators/event-custom-data-code|$(pwd)|g" \
    /etc/systemd/system/event-orgunit-custom-code.service
sudo systemctl daemon-reload
sudo systemctl enable --now event-orgunit-custom-code.timer
```

## Step 7 — Monitoring stack (L4)

Start the full monitoring stack alongside the mediator:

```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

Services: Prometheus (9090), Grafana (3000), Alertmanager (9093),
Blackbox Exporter (9115), Node Exporter (9100), cAdvisor (8080).

Verify:

```bash
curl -s http://localhost:9090/-/healthy
curl -s http://localhost:3000/api/health
curl -s http://localhost:9093/-/healthy
```

## Remote VPS deployment (165.211.23.6)

The remote server already has the monitoring stack deployed at
`/home/minsantebunec/monitoring/deploy/`. To redeploy:

```bash
ssh -p 3122 minsantebunec@165.211.23.6
cd /home/minsantebunec/monitoring/deploy
./deploy-monitoring.sh
```

The deploy script creates the `monitoring-net` network, substitutes SMTP
variables via `envsubst`, and runs `docker compose up -d`.
