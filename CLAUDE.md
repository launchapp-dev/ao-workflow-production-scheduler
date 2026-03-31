# Production Scheduling Pipeline — Agent Context

## What This Project Does

This is a manufacturing production scheduling pipeline built on AO. It automates the
full planning cycle from demand ingestion through work order generation and shift reporting.

Three workflows run on schedule:
- `generate-schedule` — daily at 4am, generates the next day's production schedule
- `track-variance` — 3× daily at shift changes, compares actuals to plan
- `weekly-capacity-review` — Monday 7am, management capacity trend analysis

## Data Flow

```
data/input/demand-forecast.csv  ──► demand-signal.json
data/input/customer-orders.json ─┘

demand-signal.json ──► [bom-explosion.py] ──► material-requirements.json
                                              ──► [material-checker] ──► material-status.json
                                                  ──► [sequence-optimizer] ──► production-sequence.json
                                                      ──► [capacity-balancer] ──► capacity-plan.json
                                                          ──► [format-work-orders.py] ──► work-orders/
                                                              ──► [reporter] ──► output/
```

## Key Files to Know

- `config/bom.yaml` — Bill of materials (multi-level). Products → components with yield factors.
- `config/production-lines.yaml` — Line capabilities, OEE, changeover matrix.
- `config/sequence-rules.yaml` — Dependencies (COMP-001 must run before WIDGET-A/B), batch minimums.
- `data/demand-signal.json` — Normalized demand (written by ingest-demand phase).
- `data/capacity-plan.json` — Shift assignments (written by balance-capacity phase).
- `data/work-order-manifest.json` — Index of all generated work orders.
- `output/` — All human-readable outputs written here.

## Important Constraints

1. **COMP-001 is a prerequisite** for WIDGET-A and WIDGET-B. It must be scheduled and
   complete at least 1 hour before any WIDGET-A or WIDGET-B job starts.

2. **Cross-family changeovers require 60+ minutes** of clean time. The changeover matrix
   in production-lines.yaml has exact times per product pair.

3. **LINE-2 cannot run night overtime** (equipment heat constraint). Check overtime-rules.yaml.

4. **GADGET-Y is under a quality hold** — 100% inspection required, QC supervisor must
   authorize before production starts. Work orders for GADGET-Y get extra checkpoints.

5. **Emergency orders = hard constraints**. They must be scheduled first and their due dates
   treated as immovable. If an emergency order cannot be met, escalate immediately.

6. **Material shortage short-circuits the pipeline**. If evaluate-material-status returns
   `shortage`, escalate to procurement and stop — do not attempt to optimize an unschedulable plan.

## Escalation Outputs

The pipeline produces structured escalations when it cannot proceed autonomously:
- `output/procurement-alert.md` — on material shortage
- `output/infeasible-escalation.md` — on irrecoverable capacity overflow
- `output/variance-alert.md` — on critical production variance

These files are intended for human review and decision-making.

## Scripts

- `scripts/bom-explosion.py` — Deterministic BOM math. Requires `pyyaml`.
- `scripts/format-work-orders.py` — Generates WO JSON files from capacity-plan.json.
- `scripts/variance-calc.py` — Plan-vs-actual math. OEE computation.

All scripts read/write relative to the project root. Run them from the project root or
via `ao workflow run` which sets cwd_mode: project_root.

## Model Selection Rationale

- **Haiku** for demand-reader, work-order-generator, reporter: high-volume, structured I/O tasks
- **Sonnet** for material-checker, sequence-optimizer, capacity-balancer, variance-tracker:
  reasoning-intensive tasks that need constraint analysis
- **Opus** for schedule-reviewer only: the final quality gate is the highest-stakes decision
  in the pipeline — a bad schedule means production chaos and missed shipments
