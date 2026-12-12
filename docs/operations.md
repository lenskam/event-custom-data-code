# Operations & Maintenance

Operational procedures for the `event-custom-data-code` mediator interop
platform. Covers daily runs, backups, watchdog, troubleshooting, and
maintenance recommendations.

This document corresponds to **Section 4 (DEVOPS & MAINTENANCE)** of the
technical documentation plus the L4 monitoring stack.

## Daily Export (run_daily.sh)

The daily batch job runs `event-orgunit-custom-code.py` as a one-shot container
via Docker Compose. It fetches yesterday's events (`updatedAfter` = yesterday,
`updatedBefore` = today) and transforms them.

### Manual run

```bash
# Yesterday → today (default)
./run_daily.sh

# Last 7 days → today
./run_daily.sh --days-back 7

# Specific date (YYYYMMDD)
./run_daily.sh --date 20261110

# Cron mode (silent, for systemd/cron)
./run_daily.sh --cron

# Multiple program stages
./run_daily.sh --cron --program-stage k0wtavEb314 --program-stage abc123
```

### Systemd timer (daily at 02:00)

```bash
sudo cp systemd/event-orgunit-custom-code.service /etc/systemd/system/
sudo cp systemd/event-orgunit-custom-code.timer /etc/systemd/system/
sudo sed -i "s|/opt/openhim-mediators/event-custom-data-code|$(pwd)|g" \
    /etc/systemd/system/event-orgunit-custom-code.service
sudo systemctl daemon-reload
sudo systemctl enable --now event-orgunit-custom-code.timer
```

Verify:
```bash
systemctl status event-orgunit-custom-code.timer
systemctl list-timers event-orgunit-custom-code.timer
```

## Sync Log (sync_log.db)

SQLite database at `sync_log.db` (or `/app/state/sync_log.db` in Docker).
Tracks each sync attempt with deduplication by `event_uid` + `org_unit_uid` +
`content_hash`.

### Tables

| Table | Purpose |
|-------|---------|
| `sync_log` | Per-event sync status (pending/synced/failed/skipped) |
| `runs` | Per-run aggregates (fetched/transformed/sent/skipped/error counts) |
| `audit_log` | Administrative actions (mapping uploads, config reloads) |

### Rotation

- Triggered when DB exceeds `SYNC_LOG_ROTATION_SIZE_MB` (default 10 MB)
- Moves DB → timestamped file → gzip compress
- Retains rotated logs for `SYNC_LOG_RETENTION_DAYS` (default 30 days)

### Duplicate modes

| Mode | Behavior |
|------|----------|
| `prompt` | Interactive confirmation per duplicate |
| `skip` | Auto-skip duplicates (default over HTTP) |
| `update` | Auto-re-sync duplicates |
| `force` | Bypass duplicate check |

## Backup (backup_mongo.sh)

Backs up OpenHIM MongoDB volumes. Located on the remote server at
`/home/minsantebunec/backup_mongo.sh`.

### What it does

1. Stops MongoDB containers (`mapper-mongo-1/2/3`) for data consistency
2. Compresses MongoDB volumes into `mongo_backup_YYYYMMDD_HHMMSS.tar.gz`
3. Restarts containers
4. Deletes backups older than 7 days

### Cron

```
0 2 * * * /home/minsantebunec/backup_mongo.sh
```

### Manual

```bash
~/backup_mongo.sh
ls -la ~/openhim-backups/
```

### Restore

```bash
cd ~/openhim_installation
docker compose down
tar -xzvf ~/openhim-backups/mongo_backup_YYYYMMDD_HHMMSS.tar.gz
docker compose up -d
```

## Watchdog (watchdog_openhim.sh)

Proactively monitors OpenHIM Core. Located on the remote server at
`/home/minsantebunec/watchdog_openhim.sh`.

### What it does

1. Checks if `openhim-core` container is running (restarts if not)
2. Tests `/heartbeat` on port 8080 (restarts if failing)
3. Sends email alert on prolonged unavailability

### Cron

```
*/5 * * * * /home/minsantebunec/watchdog_openhim.sh
```

## Monitoring Stack (L4)

Prometheus + Grafana + Alertmanager deployed via
`docker-compose.monitoring.yml`. All services on `openhim-network`.

### Start

```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

### Services

| Service | Port | Purpose |
|---------|------|---------|
| Prometheus | 9090 | Metrics collection and storage (15-day retention) |
| Grafana | 3000 | Dashboards (Infrastructure, OpenHIM, ETL) |
| Alertmanager | 9093 | Email alert notifications |
| Blackbox Exporter | 9115 | HTTP/HTTPS probing (OpenHIM /heartbeat) |
| Node Exporter | 9100 | Host CPU/memory/disk metrics |
| cAdvisor | 8080 | Container resource metrics |

### Verify

```bash
curl -s http://localhost:9090/-/healthy
curl -s http://localhost:3000/api/health
curl -s http://localhost:9093/-/healthy
```

### Alert rules

| Alert | Condition | Severity |
|-------|-----------|----------|
| `MediatorDown` | `up{job="mediator"} == 0` for 2m | critical |
| `OpenHIMDown` | `probe_success == 0` for 2m | critical |
| `SyncFailed` | `increase(sync_runs_total{status="failed"}[15m]) > 0` for 1m | critical |
| `HighErrorRate` | error/fetch rate > 10% for 5m | warning |
| `LowDailyVolume` | `< 10 events/24h` | warning |

Alerts are delivered via email (SMTP, Gmail App Password).

## Useful Commands

```bash
# View all containers
docker compose ps

# View OpenHIM Core logs
docker compose logs -f openhim-core

# View MongoDB logs
docker compose logs -f mapper-mongo-1

# Check OpenHIM heartbeat
curl -sk https://localhost:8080/heartbeat
# Expected: {"status":"OK"}

# Test OpenHIM API authentication
curl -sk https://localhost:8080/authenticate/user \
  -H "Authorization: Basic $(echo -n root@openhim.org:openhim-password \| base64)"

# Manual backup
~/backup_mongo.sh

# Check available backups
ls -la ~/openhim-backups/

# Check disk space
df -h

# Check container memory
docker stats
```

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Alerts not sent | Check SMTP configuration in OpenHIM `default.json` |
| Emails not received | Check spam folder and user email address |
| SMTP failure | Verify credentials (use Gmail App Password) |
| OpenHIM Core won't start | `docker compose logs openhim-core` |
| MongoDB auth fails | Verify `.env` credentials |
| Ports already in use | Modify ports in `docker-compose.yml` |
| Healthcheck fails | Verify container responds on `localhost:8080` |
| Backups not running | Check volume permissions and script |
| Mediator `/metrics` 500 | Verify `sync_log.db` exists and is readable |

## Recommendations

### Security
- Keep `.env` out of version control (`.gitignore`)
- Use Gmail App Passwords (not primary password)
- Limit exposed ports via firewall

### Performance
- Check disk space regularly (backups, logs)
- Monitor container memory with `docker stats`
- Weekly maintenance: clean old logs and backups

### Monitoring
- Enable OpenHIM alerts for critical channels
- Configure external watchdog for outage detection
- Centralize logs (ELK Stack, Grafana Loki) if possible
