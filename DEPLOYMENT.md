# event-custom-data-code Mediator - Production Deployment Guide

## Overview

This mediator transforms DHIS2 events by replacing `orgUnit` UIDs with custom codes (e.g., `code_bunec`). It supports two deployment modes:

1. **OpenHIM Mediator** - Registered as an OpenHIM mediator via stdin/stdout. Registration makes the mediator visible in the OpenHIM console; HTTP routing requires an HTTP wrapper exposing the declared endpoint.
2. **openfn Mediator** - Runs as an openfn job via state-in/state-out interface

Both share the same core transformation logic.

---

## Prerequisites

### Production Server Requirements
- Docker 20.10+
- Docker Compose 2.0+
- Network access to DHIS2 API
- Network access to OpenHIM server (for mediator registration)
- SSH access for deployment script

### Required Configuration
Create `.env` file from `.env.example`:
```bash
cp .env.example .env
# Edit .env with production values
```

**Required variables:**
| Variable | Description | Example |
|----------|-------------|---------|
| `DHIS2_BASE_URL` | DHIS2 API base URL | `https://dhis2.example.org/api` |
| `DHIS2_USER` | DHIS2 username | `mediator_user` |
| `DHIS2_PASS` | DHIS2 password | `secure_password` |
| `EVENTS_QUERY_PARAMS` | DHIS2 events query | `program=xxx&orgUnit=yyy&fields=...` |
| `ATTRIBUTE_CODE` | Org unit attribute code | `code_bunec` |

**Optional variables:**
| Variable | Description | Default |
|----------|-------------|---------|
| `MAPPING_CSV_PATH` | OrgUnit CSV path | `mappings/orgunit_mapping.csv` |
| `MAPPING_CSV_DELIMITER` | CSV delimiter | `,` |
| `MAPPING_CSV_UID_COL` | UID column name | `orgUnit_uid` |
| `MAPPING_CSV_CODE_COL` | Code column name | `custom_code` |
| `CEC_ATTRIBUTE_CODE` | CEC attribute code | `cec` |
| `CEC_ATTRIBUTE_ID` | Explicit CEC attribute UID | (empty) |
| `TRANSFORM_CEC` | Enable CEC enrichment | `true` |
| `DATAELEMENT_MAPPING_CSV_PATH` | DataElement CSV path | (empty - skipped) |
| `OPTION_MAPPING_CSV_PATH` | Option code CSV path | (empty - skipped) |
| `OPENHIM_ADMIN_URL` | OpenHIM admin API URL; use `https://` | `https://openhim:8080` |
| `OPENHIM_ADMIN_USER` | OpenHIM admin email (not a client ID) | `admin@openhim.org` |
| `OPENHIM_ADMIN_PASS` | OpenHIM admin password | (required for registration) |

---

## Deployment Methods

### Method 1: Automated Deployment Script (Recommended)

```bash
# Local build test only
./deploy.sh

# Deploy to production server
./deploy.sh --server user@prod-server --register

# Deploy with custom SSH key and environment file
./deploy.sh --server user@prod-server \
    --ssh-key ~/.ssh/prod_key \
    --env-file .env.prod \
    --register

# Deploy over a non-standard SSH port
./deploy.sh --server user@prod-server --ssh-port 2222 --register

# Deploy with an SSH password prompt (requires sshpass)
./deploy.sh --server user@prod-server --ssh-password --register

# Non-interactive password deployment
SSHPASS='your-password' ./deploy.sh --server user@prod-server

# Deploy with openfn mediator support
./deploy.sh --server user@prod-server --openfn --register
```

Password authentication uses `sshpass -e`, so the password is read from the
`SSHPASS` environment variable and is not exposed in the SSH/rsync command line.
Install `sshpass` first, for example: `sudo apt-get install sshpass`.

Remote deployment installs and enables the systemd timer with `sudo` on the
target server, so the remote deployment user must have sudo privileges. The
script prompts for the remote sudo password when required.

The deployment also creates the external `openhim-network` Docker network if it
does not already exist.

**Script Options:**
| Option | Description |
|--------|-------------|
| `--register` | Register mediator with OpenHIM after deployment |
| `--server USER@HOST` | Remote server for SSH deployment |
| `--path PATH` | Remote deployment path (default: `/opt/openhim-mediators/event-custom-data-code`) |
| `--ssh-key PATH` | SSH private key for authentication |
| `--ssh-port PORT` | SSH port for deployment (default: `22`) |
| `--ssh-password` | Prompt for SSH password (requires `sshpass`; `SSHPASS` can be exported instead) |
| `--env-file PATH` | Local .env file to copy (default: `.env`) |
| `--openfn` | Also deploy openfn mediator configuration |

---

### Method 2: Manual Docker Deployment

#### 1. Build the Image
```bash
cd /path/to/event-custom-data-code
docker build -t event-custom-data-code:latest .
```

#### 2. Configure Environment
```bash
# Copy and edit environment file
cp .env.example .env
# Edit .env with production values
```

#### 3. Deploy with Docker Compose
```bash
# Start in background
docker compose --env-file .env up -d

# Check status
docker compose ps

# View logs
docker compose logs -f
```

#### 4. Verify Deployment
```bash
# Test mediator endpoint
curl -X POST http://localhost:8080/event-custom-data-code \
  -H "Content-Type: application/json" \
  -d '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}'
```

---

### Method 3: Manual Server Deployment (Without Docker Compose)

#### On Production Server:
```bash
# Create deployment directory
mkdir -p /opt/openhim-mediators/event-custom-data-code
cd /opt/openhim-mediators/event-custom-data-code

# Copy files from build machine (or clone git repo)
# See "Git-based Deployment" section below

# Create .env file
cat > .env << 'EOF'
DHIS2_BASE_URL=https://your-dhis2.org/api
DHIS2_USER=mediator_user
DHIS2_PASS=secure_password
EVENTS_QUERY_PARAMS=program=xxx&orgUnit=yyy&fields=event,orgUnit,program,programStage,dataValues,status
ATTRIBUTE_CODE=code_bunec
EOF

# Build and run
docker build -t event-custom-data-code:latest .
docker run -d \
  --name event-custom-data-code \
  --restart unless-stopped \
  --env-file .env \
  event-custom-data-code:latest
```

---

## OpenHIM Mediator Registration

### Automatic (via deploy.sh)
```bash
./deploy.sh --server user@prod-server --register
```

### Manual Registration
```bash
# Load OpenHIM settings without executing .env as shell code
OPENHIM_URL="$(sed -n 's/^OPENHIM_ADMIN_URL=//p' .env | tr -d '\r')"
OPENHIM_USER="$(sed -n 's/^OPENHIM_ADMIN_USER=//p' .env | tr -d '\r')"

# Register mediator. Curl prompts for the password.
curl -k -X POST \
  -u "$OPENHIM_USER" \
  -H "Content-Type: application/json" \
  --data-binary @event-orgunit-custom-code-mediator.json \
  "$OPENHIM_URL/mediators"
```

`OPENHIM_ADMIN_USER` must be an OpenHIM admin email, not a client ID. `deploy.sh` first tries Basic auth, then falls back to local auth (`POST /authenticate/local`) and reuses the session cookie. If the manual command returns `401`, Basic auth is disabled or the credentials are wrong.

### Verify Registration
1. Open OpenHIM Console and go to **Mediators** → Verify `Event OrgUnit Custom Code Mediator` is listed
2. The default channel is stored in the mediator config. Install it from the mediator page when needed.
3. HTTP routing only works after the mediator exposes the endpoint declared in `event-orgunit-custom-code-mediator.json` (currently `event-custom-data-code:3000`).

---

## openfn Mediator Deployment

The mediator can also run as an openfn job, allowing management via openfn UI/CLI.

### Option 1: openfn Language-Python (Recommended)

```bash
# Install openfn language-python
npm install -g @openfn/cli @openfn/language-python

# Create openfn project
openfn init my-project
cd my-project

# Create job using the adapter
cat > jobs/transform-events.js << 'EOF'
const { run_openfn_job } = require('event-custom-data-code/adapters/openfn_adapter');

module.exports = async (state, configuration) => {
  return await run_openfn_job(state, configuration);
};
EOF

# Deploy to openfn
openfn deploy --server https://your-openfn.org --user admin@example.com
```

### Option 2: Shell Adaptor (Simple)

```yaml
# openfn-job.yml
job:
  name: "event-custom-data-code"
  triggers:
    - type: "webhook"
  steps:
    - name: "transform-events"
      language: "shell"
      code: |
        echo '{"state": {}, "configuration": {...}}' | python3 /opt/openhim-mediators/event-custom-data-code/openfn-event-orgunit-custom-code.py
```

### Option 3: Direct Python (Using @openfn/language-python)

```python
# In openfn job code
from adapters.openfn_adapter import run_openfn_job

state = {}
configuration = {
    "DHIS2_BASE_URL": "https://dhis2.example.org/api",
    "DHIS2_USER": "user",
    "DHIS2_PASS": "pass",
    "EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy&fields=event,orgUnit,program,programStage,dataValues,status"
}

result = await run_openfn_job(state, configuration)
# result contains transformed events in result.data
```

---

## Git-based Deployment

### Initialize Git Repository
```bash
cd /path/to/event-custom-data-code
git init
git add .
git commit -m "Initial commit: event-custom-data-code mediator"

# Add remote (GitHub, GitLab, etc.)
git remote add origin https://github.com/yourorg/event-custom-data-code.git
git push -u origin main
```

### Tagging Releases
```bash
# Create version tag
git tag -a v1.0.0 -m "Release v1.0.0"
git push origin v1.0.0
```

### Deploy Specific Version
```bash
# On production server
cd /opt/openhim-mediators/event-custom-data-code
git fetch --tags
git checkout v1.0.0
docker compose build && docker compose up -d
```

### CI/CD Pipeline Example (GitHub Actions)
```yaml
# .github/workflows/deploy.yml
name: Deploy to Production

on:
  push:
    tags:
      - 'v*'

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Build Docker image
        run: docker build -t event-custom-data-code:${{ github.ref_name }} .
      
      - name: Deploy to server
        uses: appleboy/ssh-action@v1
        with:
          host: ${{ secrets.PROD_HOST }}
          username: ${{ secrets.PROD_USER }}
          key: ${{ secrets.PROD_SSH_KEY }}
          script: |
            cd /opt/openhim-mediators/event-custom-data-code
            git fetch --tags
            git checkout ${{ github.ref_name }}
            docker compose build && docker compose up -d
```

---

## Configuration Management

### Environment-Specific Configs
```bash
# Development
.env.development

# Staging  
.env.staging

# Production
.env.production
```

Deploy with specific config:
```bash
./deploy.sh --server user@prod-server --env-file .env.production --register
```

### Secrets Management
For production, consider using:
- **Docker Secrets**: `echo "password" | docker secret create dhis2_pass -`
- **HashiCorp Vault**: Integrate with Vault for dynamic secrets
- **AWS Secrets Manager**: Use ECS task definitions with secrets
- **Kubernetes Secrets**: If deploying to K8s

Example with Docker Secrets:
```yaml
# docker-compose.yml
services:
  event-custom-data-code:
    secrets:
      - dhis2_pass
    environment:
      - DHIS2_PASS_FILE=/run/secrets/dhis2_pass

secrets:
  dhis2_pass:
    external: true
```

---

## Monitoring & Health Checks

### Health Check Endpoint
The container includes a health check:
```bash
docker compose ps
# Should show "healthy" status
```

### Logs
```bash
# View logs
docker compose logs -f

# Last 100 lines
docker compose logs --tail=100

# Follow with timestamps
docker compose logs -f -t
```

### Metrics to Monitor
- Container uptime/restart count
- DHIS2 API response times
- Event transformation success rate (replacedCount vs totalEvents)
- Memory/CPU usage
- OpenHIM channel throughput

---

## Troubleshooting

### Common Issues

| Issue | Solution |
|-------|----------|
| `ModuleNotFoundError: adapters` | Ensure `COPY adapters/ ./adapters/` in Dockerfile |
| `DHIS2 connection timeout` | Check network/firewall, verify `DHIS2_BASE_URL` |
| `401 Unauthorized` | Verify `DHIS2_USER` and `DHIS2_PASS` |
| `No attribute mapping` | Check `MAPPING_CSV_PATH` or verify org units have `code_bunec` attribute |
| `OpenHIM registration fails` | Verify `OPENHIM_ADMIN_*` credentials; use `$OPENHIM_ADMIN_URL/mediators` and do not append `/api` |
| `curl: (52) Empty reply from server` | Change `OPENHIM_ADMIN_URL` from `http://` to `https://`; OpenHIM's API is normally HTTPS |
| `401` from `/mediators` or `/authenticate/local` | Use the OpenHIM admin email, not a client ID; verify the password. If Basic auth is disabled, `deploy.sh` falls back to local auth |

### Debug Commands
```bash
# Enter container for debugging
docker compose exec event-custom-data-code bash

# Test DHIS2 connectivity from container
docker compose exec event-custom-data-code python3 -c "
import requests
r = requests.get('https://your-dhis2.org/api/me', auth=('user', 'pass'))
print(r.status_code, r.json())
"

# Test mediator directly
echo '{"config": {"EVENTS_QUERY_PARAMS": "..."}}' | docker compose exec -T event-custom-data-code python3 event-orgunit-custom-code.py

# Check CSV mapping
docker compose exec event-custom-data-code python3 -c "
from core.mapping import load_csv_mapping
config = {'mapping_csv_path': '/app/mappings/orgunit_mapping.csv', 'mapping_csv_delimiter': ',', 'mapping_csv_uid_col': 'orgUnit_uid', 'mapping_csv_code_col': 'custom_code'}
print(load_csv_mapping(config))
"
```

---

## Rollback Procedure

```bash
# On production server
cd /opt/openhim-mediators/event-custom-data-code

# Check git history
git log --oneline -10

# Rollback to previous version
git checkout v0.9.0  # or commit hash
docker compose build && docker compose up -d

# Verify
docker compose ps
docker compose logs -f
```

---

## Security Checklist

- [ ] Use strong, unique passwords for DHIS2 and OpenHIM
- [ ] Store `.env` files securely (not in git)
- [ ] Use SSH keys for deployment (not passwords)
- [ ] Enable TLS for DHIS2 and OpenHIM connections
- [ ] Restrict network access to mediator port (only OpenHIM should access)
- [ ] Regularly update base Docker image (`python:3.11-slim`)
- [ ] Scan image for vulnerabilities: `docker scan event-custom-data-code:latest`
- [ ] Rotate credentials periodically

---

## File Structure Reference

```
event-custom-data-code/
├── core/                      # Core transformation logic
│   ├── __init__.py
│   ├── config.py
│   ├── dhis2_client.py
│   ├── mapping.py
│   └── transformer.py
├── adapters/                  # Platform adapters
│   ├── __init__.py
│   ├── openhim_adapter.py
│   └── openfn_adapter.py
├── tests/                     # Test suite
│   ├── fixtures/
│   ├── conftest.py
│   └── test_*.py
├── mappings/                        # All CSV mapping files
│   ├── orgunit_mapping.csv
│   ├── dataelement_mapping.csv
│   └── option_mapping.csv
├── event-orgunit-custom-code.py        # OpenHIM entry point
├── openfn-event-orgunit-custom-code.py # openfn entry point
├── test_script.py                       # Test script
├── deploy.sh                            # Deployment script
├── Dockerfile
├── docker-compose.yml
├── event-orgunit-custom-code-mediator.json
├── openfn-job.example.yml
├── requirements.txt
├── requirements-test.txt
├── pytest.ini
├── .env.example
├── .env                    # NOT in git - create on each server
└── DEPLOYMENT.md           # This file
```

---

## Support

For issues or questions:
1. Check logs: `docker compose logs -f`
2. Run test script: `python3 test_script.py --csv mappings/orgunit_mapping.csv`
3. Verify DHIS2 connectivity and credentials
4. Check OpenHIM mediator/channel status

---

## Scheduling with systemd Timers (Recommended)

The project includes systemd service and timer units for scheduled event exports. These are installed automatically via the `deploy.sh --register` command.

### systemd Service Unit

The service runs the mediator with `run_daily.sh` using yesterday's dates (default) or custom options:

```ini
[Unit]
Description=Event OrgUnit Custom Code Mediator - Daily Export
After=network.target docker.service
Requires=docker.service

[Service]
Type=oneshot
WorkingDirectory=/opt/openhim-mediators/event-custom-data-code
ExecStart=/usr/bin/env bash /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron
# Run with specific days back (e.g., last 7 days)
# ExecStart=/usr/bin/env bash /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron --days-back 7
# Run for specific date (YYYYMMDD format)
# ExecStart=/usr/bin/env bash /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron --date 20261114
# Run with multiple program stages
# ExecStart=/usr/bin/env bash /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron --program-stage k0wtavEb314 --program-stage abc123
Restart=no
```

### systemd Timer Unit

Runs the service daily at 2:00 AM, with persistent history:

```ini
[Unit]
Description=Daily event export timer for event-custom-data-code mediator

[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true

# Alternative: Run every 6 hours
# OnCalendar=*:00/6

# Randomized delay to avoid stampede (0-30 min after 2 AM)
# RandomizedDelaySec=300

[Install]
WantedBy=timers.target
```

### Enable the Timer (on VPS)

After deployment, enable the timer:

```bash
systemctl daemon-reload
systemctl enable --now event-orgunit-custom-code.timer

# Check status
systemctl status event-orgunit-custom-code.timer
systemctl list-timers --all

# View logs
journalctl -u event-orgunit-custom-code.timer -f
```

### Alternative: Cron (Still Supported)

If you prefer cron over systemd, you can still use the classic cron approach:

```bash
# Edit crontab
crontab -e

# Add this line (runs daily at 2:00 AM):
0 2 * * * /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron >> /var/log/event-custom-data-code.log 2>&1
```
*Last updated: 2026-11-14*
*Version: 1.0.3*