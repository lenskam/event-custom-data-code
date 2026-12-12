# Standard Operating Procedures (SOPs)

Standard operating procedures for the DHIS2 ↔ SIGEC CRVS interoperability
platform. These procedures cover day-to-day operations, incident response,
mapping updates, and the OpenHIM → OpenFN migration.

Audience: MINSANTE (CIS, IT unit) and BUNEC (DSI) technical teams.

---

## SOP-01: Daily Sync Verification

**Objective:** Confirm that birth and death declarations were synced from DHIS2
to SIGEC without errors.

**Frequency:** Every morning

**Procedure:**
1. Check the ETL dashboard in Grafana (http://<host>:3000, folder "DHIS2-SIGEC Mediator").
2. Verify "Sync Runs Timeline" shows completed runs with 0 failed.
3. Verify "Events Fetched vs Sent" shows sent count close to fetched count.
4. Check `sync_log.db` via the mediator API:
   ```bash
   curl -s -H "Authorization: Bearer <token>" \
     http://event-custom-data-code:3005/runs/<latest-run-id>
   ```
5. If `error_count > 0` or `failed` runs exist, escalate per SOP-04.

**Expected result:** All declarations from the previous day are in SIGEC with
status "Reçu" or higher.

---

## SOP-02: Mapping Update (FOSA–CEC / code_bunec)

**Objective:** Update the orgUnit → custom code mapping when new health
facilities (FOSA) are added or civil registration centers (CEC) change.

**Frequency:** As needed (before extending to new communes)

**Procedure:**
1. Obtain the updated mapping from BUNEC/MINSANTE (FOSA UID → code_bunec).
2. Edit `mappings/orgunit_mapping.csv`:
   ```
   orgunit_uid,custom_code
   cfCqpzvsgXZ,BUNEC001
   <new-fosa-uid>,<new-code>
   ```
3. Upload via the mediator admin endpoint:
   ```bash
   curl -s -X PUT \
     -H "Authorization: Bearer <admin-token>" \
     -H 'Content-Type: application/json' \
     -d '{"content": "<full-csv-content>"}' \
     http://event-custom-data-code:3005/admin/mappings/orgunit
   ```
4. Verify the new version is active:
   ```bash
   curl -s -H "Authorization: Bearer <admin-token>" \
     http://event-custom-data-code:3005/admin/mappings/orgunit
   ```
5. Run a test export to confirm new FOSA events transform correctly:
   ```bash
   ./run_daily.sh --date <YYYYMMDD> --dry-run
   ```

**Escalation:** If a FOSA has no `code_bunec`, its declarations cannot be
transformed and will be skipped. Contact BUNEC to assign a code.

---

## SOP-03: OpenHIM → OpenFN Migration (Shadow Mode)

**Objective:** Migrate the ETL layer from OpenHIM to OpenFN without
interrupting data flow.

**Frequency:** One-time migration (semaines 4–18 per plan de travail)

**Procedure:**
1. **Validate OpenFN jobs in test** (semaine 12):
   - Run OpenFn birth and death jobs against DHIS2 PLAY.
   - Compare statistics between OpenHIM and OpenFN exports.
   - Document any gaps (see November 2026 report: "Écart identifié et documenté").
2. **Shadow mode** (semaines 14–16): Run OpenHIM and OpenFN in parallel.
   - Compare event counts daily.
   - Investigate and document discrepancies.
3. **Production cutover** (semaine 17): Switch official routing to OpenFN.
4. **Document participation** (semaine 17): Produce L5 deliverable
   (Rapport de participation au déploiement OpenFN).
5. **Update FOSA–CEC references** (semaine 18): Extend mapping to new communes.

**Rollback:** If OpenFN jobs fail in production, revert routing to OpenHIM
channel and investigate before retrying.

---

## SOP-04: Incident Response

**Objective:** Respond to critical alerts (MediatorDown, OpenHIMDown,
SyncFailed) within the SLA.

**Severity levels:**
- **Critical:** MediatorDown, OpenHIMDown, SyncFailed — respond within 1 hour
- **Warning:** HighErrorRate, LowDailyVolume — respond within 4 hours

**Procedure for critical alerts:**
1. **Acknowledge** the alert email from Alertmanager.
2. **Check mediator health:**
   ```bash
   curl -s http://event-custom-data-code:3005/health
   curl -s http://localhost:8080/heartbeat
   ```
3. **Check container status:**
   ```bash
   docker compose ps
   docker compose logs -f event-custom-data-code
   docker compose logs -f openhim-core
   ```
4. **Restart if needed:**
   ```bash
   docker compose restart event-custom-data-code
   docker compose restart openhim-core
   ```
5. **Check `sync_log.db`** for failed runs:
   ```bash
   curl -s -H "Authorization: Bearer <token>" \
     http://event-custom-data-code:3005/runs/<run-id>
   ```
6. **Re-run failed period:**
   ```bash
   ./run_daily.sh --date <YYYYMMDD>
   ```
7. **Notify stakeholders** (MINSANTE/BUNEC points focaux, Vital Strategies)
   once resolved.
8. **Document** the incident in the monthly report (L3).

---

## SOP-05: Backup Verification

**Objective:** Confirm MongoDB backups are valid and restorable.

**Frequency:** Weekly

**Procedure:**
1. Check that `backup_mongo.sh` ran at 02:00:
   ```bash
   ls -la ~/openhim-backups/
   cat ~/mongo_backup.log
   ```
2. Verify the most recent backup is less than 24 hours old.
3. Quarterly: Perform a test restore to a staging environment:
   ```bash
   cd ~/openhim_installation
   docker compose down
   tar -xzvf ~/openhim-backups/mongo_backup_<latest>.tar.gz
   docker compose up -d
   ```

---

## SOP-06: Credential Rotation

**Objective:** Rotate DHIS2 and OpenHIM credentials periodically.

**Frequency:** Every 90 days or on personnel change

**Procedure:**
1. Generate new DHIS2 PAT or password.
2. Update `.env`:
   - `DHIS2_PAT` or `DHIS2_USER`/`DHIS2_PASS`
3. Update OpenHIM credentials in OpenHIM `default.json` if changed.
4. Restart the mediator:
   ```bash
   docker compose restart event-custom-data-code
   ```
5. Verify sync continues:
   ```bash
   curl -s http://event-custom-data-code:3005/health
   ./run_daily.sh --cron
   ```
6. Revoke old credentials in DHIS2/OpenHIM.

---

## SOP-07: Documentation & Training (L6–L8)

**Objective:** Maintain SOPs and train national teams.

**Frequency:** Semaines 19–22 per plan de travail

**Procedure:**
1. Review and update this SOP document (L6 — SOPs finales).
2. Update the technical documentation (L7 — architecture, flows, configs,
   admin guide).
3. Conduct training sessions for MINSANTE (CIS, CI) and BUNEC (DSI) teams.
4. Administer proficiency tests (semaine 22).
5. Produce training report (L8 — semaine 22).

---

## Escalation Contacts

| Role | Contact | When to escalate |
|------|---------|------------------|
| Consultant IT | Kamdem Noubissi Lens Steve | All technical incidents |
| Contract Manager | Benjamin Clapham | Deliverable validation, contract issues |
| MINSANTE point focal | CIS / IT unit | DHIS2-side issues |
| BUNEC point focal | DSI | SIGEC-side issues, code_bunec assignments |
| Vital Strategies | Regional Deputy Director | Program-level escalation |

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-11 | Claude Code | Initial SOP document based on technical documentation and L4 implementation |
