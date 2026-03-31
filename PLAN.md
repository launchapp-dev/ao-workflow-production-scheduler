# Production Scheduling Pipeline — Plan

## Overview

Manufacturing production scheduling pipeline that ingests demand forecasts, explodes BOMs,
checks material availability, optimizes production sequences, balances capacity across lines,
and generates shift-based work orders. Routes escalations for infeasible schedules, material
shortages, and rush orders impacting existing commitments.

---

## Agents

| Agent | Model | Role |
|---|---|---|
| **demand-reader** | claude-haiku-4-5 | Ingests demand forecasts and customer orders, normalizes into a unified demand signal |
| **bom-exploder** | claude-haiku-4-5 | Explodes finished-good demand into raw material and sub-assembly requirements |
| **material-checker** | claude-sonnet-4-6 | Checks material availability against inventory and lead times, flags shortages |
| **sequence-optimizer** | claude-sonnet-4-6 | Optimizes production sequence to minimize changeovers, meet due dates, respect dependencies |
| **capacity-balancer** | claude-sonnet-4-6 | Balances work across production lines, shifts, and machines within capacity constraints |
| **work-order-generator** | claude-haiku-4-5 | Generates formatted shift-based work orders from the optimized schedule |
| **schedule-reviewer** | claude-opus-4-6 | Quality gate — validates feasibility, constraint satisfaction, and flags risks |
| **variance-tracker** | claude-sonnet-4-6 | Compares actual vs planned production, generates variance reports and alerts |
| **reporter** | claude-haiku-4-5 | Produces final dashboards, shift handoff reports, and management summaries |

## MCP Servers

| Server | Purpose |
|---|---|
| **filesystem** | Read/write all data files — demand, BOM, inventory, schedules, work orders, reports |
| **sequential-thinking** | Complex reasoning for sequence optimization, capacity trade-offs, feasibility analysis |

## Phase Pipeline

### Primary Workflow: `generate-schedule`

```
ingest-demand
  → explode-bom (command: python3 scripts/bom-explosion.py)
    → check-materials
      → evaluate-material-status [DECISION]
        ├─ available/partial → optimize-sequence
        └─ shortage → escalate-procurement (END)
      → optimize-sequence
        → balance-capacity
          → evaluate-feasibility [DECISION]
            ├─ on-track/tight → generate-work-orders
            ├─ infeasible → request-overtime (→ rework to balance-capacity, max 2)
            └─ fail → escalate-infeasible (END)
          → generate-work-orders (command: python3 scripts/format-work-orders.py)
            → review-schedule [DECISION]
              ├─ approve → generate-reports
              ├─ revise → rework to optimize-sequence (max 2)
              └─ reject → escalate-infeasible (END)
            → generate-reports
```

### Variance Workflow: `track-variance`

```
collect-actuals
  → compute-variance (command: python3 scripts/variance-calc.py)
    → analyze-variance
      → evaluate-variance [DECISION]
        ├─ within-tolerance → generate-variance-report
        ├─ drifting → generate-variance-report (with alerts)
        └─ critical → escalate-variance (END with alert)
      → generate-variance-report
```

### Weekly Workflow: `weekly-capacity-review`

```
aggregate-weekly-data
  → analyze-capacity-trends
    → generate-capacity-dashboard
```

## Phases (Detail)

### ingest-demand
- **Mode:** agent
- **Agent:** demand-reader
- **Directive:** Read demand forecasts from `data/input/demand-forecast.csv` and customer orders from `data/input/customer-orders.json`. Normalize into unified demand signal at `data/demand-signal.json` with fields: product_id, quantity, due_date, priority (standard/rush/emergency), customer_id. Validate dates, quantities > 0, product IDs exist in `config/products.yaml`.
- **Output:** `data/demand-signal.json`

### explode-bom
- **Mode:** command
- **Command:** `python3 scripts/bom-explosion.py`
- **What it does:** Takes `data/demand-signal.json` + `config/bom.yaml`, explodes finished goods into raw materials and sub-assemblies with quantities. Outputs `data/material-requirements.json` (material_id, quantity_needed, unit, lead_time_days, for_product).

### check-materials
- **Mode:** agent
- **Agent:** material-checker
- **Directive:** Compare `data/material-requirements.json` against `data/input/inventory-snapshot.json` and `config/supplier-lead-times.yaml`. For each material, compute: available_qty, shortfall, earliest_available_date (considering lead times and in-transit). Write `data/material-status.json` with per-material status (available/partial/shortage) and overall assessment.

### evaluate-material-status
- **Mode:** agent
- **Agent:** material-checker
- **Decision contract:** `verdict` (available | partial | shortage), `reasoning`, `critical_shortages[]`
- **Routing:** available/partial → optimize-sequence; shortage → escalate-procurement

### escalate-procurement
- **Mode:** agent
- **Agent:** reporter
- **Directive:** Generate procurement escalation report at `output/procurement-escalation.json` listing all shortage materials, quantities needed, suggested suppliers from `config/supplier-lead-times.yaml`, and recommended expedite actions. Also write human-readable `output/procurement-alert.md`.

### optimize-sequence
- **Mode:** agent
- **Agent:** sequence-optimizer
- **Directive:** Using sequential-thinking, determine optimal production sequence. Inputs: `data/demand-signal.json`, `data/material-status.json`, `config/production-lines.yaml` (line capabilities, changeover times), `config/sequence-rules.yaml` (dependency constraints, batch minimums). Optimize for: (1) meet due dates, (2) minimize changeovers, (3) group similar products, (4) respect batch minimums. Output `data/production-sequence.json` with ordered list of jobs: product_id, line_id, start_slot, duration_hours, changeover_from, priority_score.

### balance-capacity
- **Mode:** agent
- **Agent:** capacity-balancer
- **Directive:** Take `data/production-sequence.json` and balance across available capacity. Read `config/production-lines.yaml` for line capacities (hours/shift, shifts/day, maintenance windows). Read `config/calendar.yaml` for holidays and planned downtime. Assign jobs to specific shifts (day/swing/night). Flag overloaded shifts. Compute utilization % per line per day. Write `data/capacity-plan.json` with shift assignments and `data/capacity-utilization.json` with utilization metrics.

### evaluate-feasibility
- **Mode:** agent
- **Agent:** capacity-balancer
- **Decision contract:** `verdict` (on-track | tight | infeasible), `reasoning`, `overloaded_shifts[]`, `utilization_summary`
- **Routing:** on-track/tight → generate-work-orders; infeasible → request-overtime (rework to balance-capacity, max 2); fail → escalate-infeasible

### request-overtime
- **Mode:** agent
- **Agent:** capacity-balancer
- **Directive:** The schedule is infeasible within normal capacity. Review overloaded shifts and determine which can absorb overtime (max 4 hours/shift from `config/overtime-rules.yaml`). Update `config/calendar.yaml` capacity accordingly and write `data/overtime-requests.json`. Then re-attempt capacity balancing.

### generate-work-orders
- **Mode:** command
- **Command:** `python3 scripts/format-work-orders.py`
- **What it does:** Takes `data/capacity-plan.json` + `config/bom.yaml` + `config/production-lines.yaml`. Generates individual work orders at `data/work-orders/WO-{date}-{seq}.json` with: work_order_id, product_id, line_id, shift, start_time, end_time, materials_list, setup_instructions, quality_checkpoints. Also writes `data/work-order-manifest.json` listing all generated WOs.

### review-schedule
- **Mode:** agent
- **Agent:** schedule-reviewer
- **Decision contract:** `verdict` (approve | revise | reject), `reasoning`, `issues[]`, `risk_level` (low | medium | high)
- **Directive:** Validate the complete schedule: (1) All demand met by due dates? (2) No capacity overflows? (3) Material availability confirmed? (4) Changeover times realistic? (5) Maintenance windows respected? (6) Rush orders properly prioritized? Use sequential-thinking for thorough analysis.
- **Routing:** approve → generate-reports; revise → rework to optimize-sequence (max 2); reject → escalate-infeasible

### escalate-infeasible
- **Mode:** agent
- **Agent:** reporter
- **Directive:** Generate infeasible schedule escalation at `output/infeasible-escalation.md` with root cause analysis, impacted orders, suggested resolutions (outsource, delay, split batch).

### generate-reports
- **Mode:** agent
- **Agent:** reporter
- **Directive:** Generate final outputs: (1) `output/production-schedule.md` — human-readable master schedule, (2) `output/shift-handoff.md` — per-shift instructions, (3) `output/capacity-dashboard.md` — utilization charts in markdown tables, (4) `output/schedule-summary.json` — machine-readable summary with KPIs (on-time %, utilization %, changeover hours).

### Variance Tracking Phases

**collect-actuals:** agent (variance-tracker) — reads `data/input/production-actuals.csv`, normalizes to `data/actuals.json`

**compute-variance:** command — `python3 scripts/variance-calc.py` — compares `data/capacity-plan.json` vs `data/actuals.json`, outputs `data/variance-data.json`

**analyze-variance:** agent (variance-tracker) — interprets variance data, identifies root causes (machine downtime, material delays, quality holds, absenteeism)

**evaluate-variance:** decision (variance-tracker) — verdict: within-tolerance | drifting | critical

**generate-variance-report:** agent (reporter) — writes `output/variance-report.md` with trends, root causes, corrective actions

**escalate-variance:** agent (reporter) — writes `output/variance-alert.md` for critical deviations requiring immediate intervention

### Weekly Capacity Review Phases

**aggregate-weekly-data:** agent (demand-reader) — consolidates week's schedules and actuals into `data/weekly-summary.json`

**analyze-capacity-trends:** agent (capacity-balancer) — identifies trending bottlenecks, underutilized lines, seasonal patterns

**generate-capacity-dashboard:** agent (reporter) — writes `output/weekly-capacity-review.md`

## Schedules

| Schedule | Cron | Workflow | Purpose |
|---|---|---|---|
| daily-schedule-generation | `0 4 * * 1-5` | generate-schedule | Generate next-day production schedule at 4am weekdays |
| shift-variance-check | `0 6,14,22 * * 1-5` | track-variance | Check variance at each shift change |
| weekly-capacity-review | `0 7 * * 1` | weekly-capacity-review | Monday 7am capacity trend analysis |

## Directory Structure

```
examples/production-scheduler/
├── .ao/workflows/
│   ├── agents.yaml
│   ├── phases.yaml
│   ├── workflows.yaml
│   ├── schedules.yaml
│   └── mcp-servers.yaml
├── config/
│   ├── products.yaml              # Product catalog (id, name, cycle_time, line_compatibility)
│   ├── bom.yaml                   # Bill of materials (product → components with quantities)
│   ├── production-lines.yaml      # Line specs (capacity, changeover matrix, maintenance windows)
│   ├── supplier-lead-times.yaml   # Supplier → material → lead time + MOQ
│   ├── sequence-rules.yaml        # Sequencing constraints (dependencies, batch mins, clean-between)
│   ├── calendar.yaml              # Shift calendar, holidays, planned downtime
│   └── overtime-rules.yaml        # Overtime caps, approval thresholds, cost multipliers
├── scripts/
│   ├── bom-explosion.py           # Deterministic BOM explosion with quantity rollup
│   ├── format-work-orders.py      # Work order formatting and ID generation
│   └── variance-calc.py           # Plan-vs-actual variance computation
├── data/
│   └── input/
│       ├── demand-forecast.csv    # Weekly demand forecast by product
│       ├── customer-orders.json   # Firm customer orders with due dates
│       ├── inventory-snapshot.json # Current raw material inventory
│       └── production-actuals.csv # Shift-level actual production counts
├── output/                        # Generated reports and schedules
├── CLAUDE.md
└── README.md
```

## Key Design Decisions

1. **BOM explosion is a command phase** — deterministic math that doesn't need LLM reasoning. Python script reads BOM tree, multiplies quantities, handles sub-assembly nesting.

2. **Sequence optimization uses sequential-thinking MCP** — this is a complex constraint satisfaction problem where the agent needs to reason through trade-offs (due dates vs changeovers vs batch sizes).

3. **Two-stage feasibility check** — first balance capacity, then evaluate. If infeasible, try overtime before giving up. This mirrors real manufacturing decision-making.

4. **Opus for schedule review only** — the quality gate is the highest-stakes decision (bad schedule = production chaos), so it gets the most capable model.

5. **Variance tracking is a separate workflow** — runs 3x daily at shift changes, independent of schedule generation. Catches drift early.

6. **Work order formatting is a command phase** — deterministic template filling, no LLM needed. Ensures consistent WO format.

7. **Material shortage short-circuits the pipeline** — no point optimizing a schedule if materials aren't available. Escalate immediately to procurement.
