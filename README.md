# Production Scheduling Pipeline

Manufacturing production scheduling pipeline — ingests demand forecasts, explodes BOMs, checks
material availability, optimizes production sequences, balances capacity across lines, and
generates shift-based work orders with full variance tracking.

## Workflow Diagram

```
                    GENERATE-SCHEDULE (runs 4am weekdays)
                    ─────────────────────────────────────

  demand-forecast.csv ─┐
  customer-orders.json  ├──► [ingest-demand]
                        │        │ data/demand-signal.json
                        │        ▼
                        │   [explode-bom] ← python3 scripts/bom-explosion.py
                        │        │ data/material-requirements.json
                        │        ▼
                        │   [check-materials]
                        │        │ data/material-status.json
                        │        ▼
                        │   [evaluate-material-status] ──► shortage ──► [escalate-procurement] ⚠
                        │        │ available/partial
                        │        ▼
                        │   [optimize-sequence] ← sequential-thinking MCP
                        │        │ data/production-sequence.json
                        │        ▼
                        │   [balance-capacity]
                        │        │ data/capacity-plan.json
                        │        ▼
                        │   [evaluate-feasibility]
                        │        ├── on-track/tight ──────────────────────────────┐
                        │        └── infeasible ──► [request-overtime]            │
                        │                              │ (rework → balance-cap,   │
                        │                              │  max 2 attempts)         │
                        │                              └── still infeasible ──►   │
                        │                                  [escalate-infeasible] ⚠│
                        │                                                          ▼
                        │                                          [generate-work-orders] ← python3
                        │                                                │ data/work-orders/
                        │                                                ▼
                        │                                          [review-schedule] ← Opus
                        │                                                ├── approve ──────────────┐
                        │                                                ├── revise ──► back to    │
                        │                                                │   optimize-sequence     │
                        │                                                │   (max 2 reworks)       │
                        │                                                └── reject ──► escalate ⚠│
                        │                                                                          ▼
                        │                                                              [generate-reports]
                        │                                                         output/production-schedule.md
                        │                                                         output/shift-handoff.md
                        └────────────────────────────────────────────────         output/capacity-dashboard.md


  TRACK-VARIANCE (runs 6am, 2pm, 10pm weekdays)        WEEKLY-CAPACITY-REVIEW (Monday 7am)
  ─────────────────────────────────────────────         ──────────────────────────────────
  production-actuals.csv                                [aggregate-weekly-data]
       │                                                        │
       ▼                                                        ▼
  [collect-actuals]                                     [analyze-capacity-trends]
       │                                                        │
       ▼                                                        ▼
  [compute-variance] ← python3 scripts/variance-calc.py [generate-capacity-dashboard]
       │                                                 output/weekly-capacity-review.md
       ▼
  [analyze-variance]
       │
       ▼
  [evaluate-variance]
       ├── within-tolerance / drifting ──► [generate-variance-report]
       └── critical ──► [escalate-variance] ⚠
```

## Quick Start

```bash
cd examples/production-scheduler
ao daemon start

# Generate today's production schedule (or wait for 4am cron)
ao workflow run generate-schedule

# Check variance after a shift
ao workflow run track-variance

# Weekly capacity review
ao workflow run weekly-capacity-review
```

## Agents

| Agent | Model | Role |
|---|---|---|
| **demand-reader** | claude-haiku-4-5 | Ingests demand forecasts + customer orders, normalizes to unified demand signal |
| **bom-exploder** | claude-haiku-4-5 | Validates BOM explosion results from Python script, flags risk materials |
| **material-checker** | claude-sonnet-4-6 | Cross-references material requirements vs inventory + supplier lead times |
| **sequence-optimizer** | claude-sonnet-4-6 | Constraint-satisfaction sequencing using sequential-thinking MCP |
| **capacity-balancer** | claude-sonnet-4-6 | Assigns jobs to shifts/lines, manages overtime authorization |
| **work-order-generator** | claude-haiku-4-5 | Validates and annotates Python-generated work orders |
| **schedule-reviewer** | claude-opus-4-6 | Final quality gate — validates all constraints before schedule is committed |
| **variance-tracker** | claude-sonnet-4-6 | Monitors plan-vs-actual, identifies root causes, flags at-risk orders |
| **reporter** | claude-haiku-4-5 | Produces all human-readable outputs (dashboards, handoffs, alerts) |

## AO Features Demonstrated

| Feature | Where |
|---|---|
| **Scheduled workflows** | Daily schedule at 4am, shift variance checks 3×/day, weekly review Monday 7am |
| **Multi-agent pipeline** | 9 specialized agents across 3 workflows |
| **Command phases** | Python scripts for BOM explosion, work order formatting, variance calculation |
| **Decision contracts** | Material status (available/partial/shortage), feasibility (on-track/tight/infeasible), variance (within-tolerance/drifting/critical) |
| **Rework loops** | Overtime re-balance (max 2×), schedule revision (max 2×), infeasibility escalation |
| **Phase routing** | Material shortage → procurement escalation; infeasible → overtime or escalation |
| **Output contracts** | Typed JSON outputs for every data-producing phase |
| **Mixed models** | Haiku for data I/O, Sonnet for reasoning, Opus for high-stakes review |
| **MCP servers** | filesystem (all file I/O), sequential-thinking (sequence optimization + review) |

## Requirements

### API Keys
None required — uses local filesystem and reasoning only.

### Tools
- `python3` with `pyyaml` (`pip install pyyaml`)
- Node.js / npx (for MCP servers)

### MCP Servers (auto-installed via npx)
- `@modelcontextprotocol/server-filesystem`
- `@modelcontextprotocol/server-sequential-thinking`

## Configuration

| File | Purpose |
|---|---|
| `config/products.yaml` | Product catalog with line compatibility and batch rules |
| `config/bom.yaml` | Multi-level bill of materials with yield factors |
| `config/production-lines.yaml` | Line capacities, OEE factors, changeover matrix |
| `config/supplier-lead-times.yaml` | Supplier contacts, lead times, MOQs |
| `config/sequence-rules.yaml` | Dependency constraints, batch minimums, clean rules |
| `config/calendar.yaml` | Shift schedule, holidays, planned downtime |
| `config/overtime-rules.yaml` | Overtime caps, blackout periods, cost multipliers |

## Input Data

Place in `data/input/` before running:
- `demand-forecast.csv` — Weekly forecast by product
- `customer-orders.json` — Firm customer orders with due dates and priority
- `inventory-snapshot.json` — Current raw material on-hand quantities
- `production-actuals.csv` — Shift-level actual production (for variance workflow)

## Output

| File | Description |
|---|---|
| `output/production-schedule.md` | Master schedule — all jobs by line and shift |
| `output/shift-handoff.md` | Operator guide with materials, setup, and QC |
| `output/capacity-dashboard.md` | Utilization metrics and bottleneck analysis |
| `output/schedule-summary.json` | Machine-readable KPIs |
| `output/variance-report.md` | Shift performance vs plan |
| `output/variance-alert.md` | Critical escalation (when critical variance detected) |
| `output/procurement-alert.md` | Material shortage escalation |
| `output/infeasible-escalation.md` | Schedule infeasibility with resolution options |
| `output/weekly-capacity-review.md` | Management capacity trend dashboard |
