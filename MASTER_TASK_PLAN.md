# Master Task Plan - event-orgunit-custom-code Mediator

## Executive Summary

| Phase | Duration | Parallelizable | Agents Required |
|-------|----------|----------------|-----------------|
| **Completed (1-4)** | Done | - | - |
| **Phase 5: CEC Attribute** | 2-3 days | Partial | 2 agents |
| **Phase 6: DataElement/Option Transform** | 3-4 days | Partial | 2 agents |
| **Phase 7: OpenFn Adapter** | 2-3 days | No | 1 agent |
| **Phase 8: Deployment & CI/CD** | 3-4 days | Partial | 2 agents |
| **Total** | **10-14 days** | **~60% parallelizable** | **4-5 agents** |

---

## Phase 5: CEC Attribute Mapping (2-3 days)

### Task Breakdown

| Task ID | Description | Est. Time | Agent | Dependencies |
|---------|-------------|-----------|-------|--------------|
| 5.1 | Add CEC config to `config.py` | 2h | config-agent | - |
| 5.2 | Add CEC fetching to `mapping.py` | 6h | mapping-agent | 5.1 |
| 5.3 | Add CEC field to `transformer.py` | 4h | transform-agent | 5.2 |
| 5.4 | Update `openhim_adapter.py` integration | 3h | adapter-agent | 5.3 |
| 5.5 | Unit tests for CEC mapping | 4h | test-agent | 5.2, 5.3 |
| 5.6 | Integration test with DHIS2 | 4h | test-agent | 5.4 |

### Parallel Execution Groups

```
Group A (sequential): 5.1 → 5.2 → 5.3 → 5.4
Group B (parallel after 5.3): 5.5, 5.6
```

### Agent Assignment

| Agent | Tasks | Total Time |
|-------|-------|------------|
| config-agent | 5.1 | 2h |
| mapping-agent | 5.2, 5.5 | 10h |
| transform-agent | 5.3 | 4h |
| adapter-agent | 5.4, 5.6 | 7h |

**Critical Path:** 5.1 → 5.2 → 5.3 → 5.4 = **15h (2 days)**

---

## Phase 6: DataElement & Option Transformation (3-4 days)

### Task Breakdown

| Task ID | Description | Est. Time | Agent | Dependencies |
|---------|-------------|-----------|-------|--------------|
| 6.1 | Design CSV schemas & create sample files | 3h | data-agent | - |
| 6.2 | Add mapping loaders to `mapping.py` | 8h | mapping-agent | 6.1 |
| 6.3 | Add transformation logic to `transformer.py` | 8h | transform-agent | 6.2 |
| 6.4 | Add config options to `config.py` | 2h | config-agent | 6.1 |
| 6.5 | Update `openhim_adapter.py` integration | 4h | adapter-agent | 6.3 |
| 6.6 | Unit tests for dataelement/option mapping | 6h | test-agent | 6.2, 6.3 |
| 6.7 | Integration test with sample data | 4h | test-agent | 6.5 |

### Parallel Execution Groups

```
Group A (sequential): 6.1 → 6.2 → 6.3 → 6.5
Group B (parallel after 6.1): 6.4
Group C (parallel after 6.3): 6.6, 6.7
```

### Agent Assignment

| Agent | Tasks | Total Time |
|-------|-------|------------|
| data-agent | 6.1 | 3h |
| mapping-agent | 6.2, 6.6 | 14h |
| transform-agent | 6.3, 6.7 | 12h |
| config-agent | 6.4 | 2h |
| adapter-agent | 6.5 | 4h |

**Critical Path:** 6.1 → 6.2 → 6.3 → 6.5 = **23h (3 days)**

---

## Phase 7: OpenFn Adapter (2-3 days)

### Task Breakdown

| Task ID | Description | Est. Time | Agent | Dependencies |
|---------|-------------|-----------|-------|--------------|
| 7.1 | Design OpenFn state schema | 3h | adapter-agent | - |
| 7.2 | Implement `openfn_adapter.py` core | 8h | adapter-agent | 7.1 |
| 7.3 | Add state management (cursor, lastSync) | 6h | adapter-agent | 7.2 |
| 7.4 | Implement incremental sync logic | 4h | adapter-agent | 7.3 |
| 7.5 | Unit tests for OpenFn adapter | 4h | test-agent | 7.2, 7.3 |
| 7.6 | Integration test with OpenFn | 4h | test-agent | 7.4 |

### Agent Assignment (Single Stream)

| Agent | Tasks | Total Time |
|-------|-------|------------|
| adapter-agent | 7.1, 7.2, 7.3, 7.4 | 21h |
| test-agent | 7.5, 7.6 | 8h |

**Critical Path:** 7.1 → 7.2 → 7.3 → 7.4 → 7.5 → 7.6 = **29h (3.5 days)**

*Note: This phase has limited parallelism due to sequential state management logic.*

---

## Phase 8: Deployment & CI/CD (3-4 days)

### Task Breakdown

| Task ID | Description | Est. Time | Agent | Dependencies |
|---------|-------------|-----------|-------|--------------|
| 8.1 | Create Dockerfile | 2h | deploy-agent | - |
| 8.2 | Create docker-compose.yml | 3h | deploy-agent | 8.1 |
| 8.3 | Create systemd service + timer | 2h | deploy-agent | 8.2 |
| 8.4 | Expand test suite (all phases) | 8h | test-agent | 5.5, 6.6, 7.5 |
| 8.5 | Create GitHub Actions CI/CD | 4h | ci-agent | 8.4 |
| 8.6 | Write DEPLOYMENT.md documentation | 4h | doc-agent | 8.3 |
| 8.7 | Write README.md | 3h | doc-agent | 8.6 |
| 8.8 | VPS staging deployment & verification | 4h | deploy-agent | 8.2, 8.5 |

### Parallel Execution Groups

```
Group A: 8.1 → 8.2 → 8.3 (sequential)
Group B: 8.4 (after Phases 5-7 tests complete)
Group C: 8.5 (after 8.4)
Group D: 8.6, 8.7 (parallel, after 8.3)
Group E: 8.8 (after 8.2, 8.5)
```

### Agent Assignment

| Agent | Tasks | Total Time |
|-------|-------|------------|
| deploy-agent | 8.1, 8.2, 8.3, 8.8 | 11h |
| test-agent | 8.4 | 8h |
| ci-agent | 8.5 | 4h |
| doc-agent | 8.6, 8.7 | 7h |

**Critical Path:** 8.1 → 8.2 → 8.3 → 8.8 = **11h (1.5 days)** + test suite wait

---

## Overall Timeline (Gantt-Style)

```
Week 1                    Week 2                    Week 3
═══════════════════════════════════════════════════════════════════════════════

Phase 5: CEC              ████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  5.1-5.4 (critical)      ████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  5.5-5.6 (tests)             ████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░

Phase 6: DataElement        ░░░░░░░░████████████████░░░░░░░░░░░░░░░░░░░░
  6.1-6.3 (critical)        ░░░░░░░░████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  6.4-6.7 (tests)                   ░░░░░░░░████████░░░░░░░░░░░░░░░░░░░░

Phase 7: OpenFn              ░░░░░░░░░░░░░░░░░░░░████████████░░░░░░░░░░░
  7.1-7.4 (core)            ░░░░░░░░░░░░░░░░░░░░██████████░░░░░░░░░░░░░
  7.5-7.6 (tests)                       ░░░░░░░░░░░░░░░░░░░░░██████░░░░░

Phase 8: Deploy             ░░░░░░░░░░░░░░░░░░░░░░░░░░██████████████░░░
  8.1-8.3 (docker)          ░░░░░░░░░░░░░░░░░░░░░░░░░░████░░░░░░░░░░░░░
  8.4 (tests)                            ░░░░░░░░░░░░░░░░░░░░░░██████░░░░
  8.5 (CI/CD)                                        ░░░░░░░░░░░░████░░░
  8.6-8.7 (docs)                       ░░░░░░░░░░░░░░░░░░████████░░░░░
  8.8 (staging)                                             ░░░░░░██████░░

Legend: █ = Active work  ░ = Waiting/Idle
```

---

## Agent Resource Plan

| Agent | Role | Skills Required | Phases | Total Hours |
|-------|------|-----------------|--------|-------------|
| config-agent | Configuration | Python, env patterns | 5, 6 | 4h |
| mapping-agent | DHIS2/CSV mapping | Python, DHIS2 API | 5, 6 | 24h |
| transform-agent | Event transformation | Python, data processing | 5, 6 | 16h |
| adapter-agent | OpenHIM/OpenFn adapters | Python, OpenHIM protocol | 5, 7 | 28h |
| test-agent | Testing | pytest, integration testing | 5, 6, 7, 8 | 28h |
| deploy-agent | Docker, systemd, VPS | Docker, Linux, CI/CD | 8 | 11h |
| ci-agent | GitHub Actions | YAML, CI/CD patterns | 8 | 4h |
| doc-agent | Documentation | Markdown, technical writing | 8 | 7h |
| data-agent | CSV schema design | Data modeling, DHIS2 | 6 | 3h |

**Total Agent-Hours: ~125h** (across 9 specialized agents)

---

## Parallelization Strategy

### Maximally Parallelizable (Run Concurrently)

1. **Phase 5 Tests + Phase 6 Start** - After 5.3 completes, Phase 6.1 can start while 5.5/5.6 run
2. **Phase 6 Tests + Phase 7 Start** - After 6.3 completes, Phase 7.1 can start while 6.6/6.7 run
3. **Docs + Deploy Config** - 8.6/8.7 (docs) and 8.1-8.3 (docker) can run in parallel
4. **CI/CD + Staging Deploy** - 8.5 and 8.8 after test suite ready

### Sequential Dependencies (Cannot Parallelize)

1. **Config → Mapping → Transform → Adapter** (each phase)
2. **Docker → Systemd → Staging** (8.1 → 8.2 → 8.3 → 8.8)
3. **Test Suite → CI/CD** (8.4 → 8.5)

---

## Risk Buffers

| Risk | Buffer | Applied To |
|------|--------|------------|
| DHIS2 API changes | +1 day | Phase 5, 6 |
| CSV schema iterations | +0.5 day | Phase 6 |
| OpenFn state complexity | +1 day | Phase 7 |
| VPS deployment issues | +1 day | Phase 8 |
| Integration test flakiness | +0.5 day | All phases |

**Total Buffer: ~4 days** → **Plan for 14-18 days total**

---

## Execution Commands

### Start Phase 5 (CEC)
```bash
# Agent 1: config
echo "Task 5.1: Add CEC config to config.py" | agent config-agent

# Agent 2: mapping (after 5.1)
echo "Task 5.2: Add CEC fetching to mapping.py" | agent mapping-agent

# Agent 3: transform (after 5.2)
echo "Task 5.3: Add CEC field to transformer.py" | agent transform-agent

# Agent 4: adapter (after 5.3)
echo "Task 5.4: Update openhim_adapter.py" | agent adapter-agent

# Tests (parallel after 5.3)
echo "Task 5.5: Unit tests for CEC" | agent test-agent
echo "Task 5.6: Integration test" | agent test-agent
```

### Start Phase 6 (DataElement/Option)
```bash
# After Phase 5.3 completes
echo "Task 6.1: Design CSV schemas" | agent data-agent

# After 6.1
echo "Task 6.2: Add mapping loaders" | agent mapping-agent
echo "Task 6.4: Add config options" | agent config-agent

# After 6.2
echo "Task 6.3: Add transform logic" | agent transform-agent

# After 6.3
echo "Task 6.5: Update adapter" | agent adapter-agent

# Tests (parallel after 6.3)
echo "Task 6.6: Unit tests" | agent test-agent
echo "Task 6.7: Integration test" | agent test-agent
```

### Start Phase 7 (OpenFn)
```bash
# After Phase 6.3 completes
echo "Task 7.1: Design state schema" | agent adapter-agent
echo "Task 7.2: Implement openfn_adapter.py" | agent adapter-agent
echo "Task 7.3: Add state management" | agent adapter-agent
echo "Task 7.4: Incremental sync logic" | agent adapter-agent

# Tests (after 7.4)
echo "Task 7.5: Unit tests" | agent test-agent
echo "Task 7.6: Integration test" | agent test-agent
```

### Start Phase 8 (Deploy)
```bash
# Can start anytime after Phase 6.3
echo "Task 8.1: Dockerfile" | agent deploy-agent
echo "Task 8.2: docker-compose.yml" | agent deploy-agent
echo "Task 8.3: systemd service" | agent deploy-agent

# After test suites from Phases 5-7
echo "Task 8.4: Expand test suite" | agent test-agent
echo "Task 8.5: GitHub Actions" | agent ci-agent
echo "Task 8.6: DEPLOYMENT.md" | agent doc-agent
echo "Task 8.7: README.md" | agent doc-agent
echo "Task 8.8: Staging deploy" | agent deploy-agent
```

---

## Success Metrics

| Metric | Target |
|--------|--------|
| Unit test coverage | >80% |
| Integration tests | All pass |
| Security scan | Zero critical/high |
| Staging deployment | Green health checks |
| Documentation | Complete (README, DEPLOYMENT.md) |
| CI/CD pipeline | Green on main branch |

---

## Notes for Agent Orchestration

1. **Use `ecc:orch-pipeline`** for multi-agent coordination
2. **Use `ecc:save-session`** between phases to preserve context
3. **Use `ecc:quality-gate`** before merging each phase
4. **Use `ecc:code-reviewer`** for all PRs (mandatory)
5. **Monitor with `ecc:loop-operator`** for long-running phases