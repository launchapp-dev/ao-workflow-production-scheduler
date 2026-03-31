#!/usr/bin/env python3
"""
Variance Calculation Script
Reads data/capacity-plan.json (planned) vs data/actuals.json (actual)
Computes plan-vs-actual variance metrics per shift/line
Outputs data/variance-data.json
"""

import json
import sys
from pathlib import Path
from datetime import datetime


def compute_oee(row):
    """
    Compute OEE components from a shift record.
    OEE = Availability * Performance * Quality
    """
    planned_hours = row.get("planned_hours", 8.0)
    actual_hours = planned_hours - (row.get("downtime_minutes", 0) / 60)
    availability = actual_hours / planned_hours if planned_hours > 0 else 0

    planned_qty = row.get("planned_qty", 0)
    actual_qty = row.get("actual_qty", 0)
    if planned_qty > 0 and actual_hours > 0:
        # Performance: actual output rate vs theoretical rate
        theoretical_rate = planned_qty / planned_hours
        actual_rate = actual_qty / actual_hours
        performance = min(actual_rate / theoretical_rate, 1.0) if theoretical_rate > 0 else 0
    else:
        performance = 0.0

    defect_qty = row.get("defect_qty", 0)
    quality = 1.0 - (defect_qty / actual_qty) if actual_qty > 0 else 1.0
    quality = max(quality, 0.0)

    oee = availability * performance * quality
    return {
        "availability": round(availability, 4),
        "performance": round(performance, 4),
        "quality": round(quality, 4),
        "oee": round(oee, 4),
    }


def main():
    base = Path(__file__).parent.parent

    capacity_plan_file = base / "data" / "capacity-plan.json"
    actuals_file = base / "data" / "actuals.json"
    output_file = base / "data" / "variance-data.json"

    if not actuals_file.exists():
        print(f"[variance-calc] ERROR: {actuals_file} not found. Run collect-actuals phase first.")
        sys.exit(1)

    actuals = json.loads(actuals_file.read_text())

    # Load capacity plan if available; gracefully handle absence
    planned_map = {}
    if capacity_plan_file.exists():
        plan = json.loads(capacity_plan_file.read_text())
        for job in plan.get("jobs", []):
            key = f"{job.get('shift_date','')}-{job.get('shift','')}-{job.get('line_id','')}"
            planned_map[key] = job
    else:
        print("[variance-calc] WARNING: capacity-plan.json not found — computing actuals-only metrics")

    shift_variances = []
    total_planned = 0
    total_actual = 0
    total_defects = 0

    for row in actuals:
        shift_id = row.get("shift_id", "UNKNOWN")
        line_id = row.get("line_id")
        product_id = row.get("product_id")
        planned_qty = row.get("planned_qty", 0)
        actual_qty = row.get("actual_qty", 0)
        downtime_mins = row.get("downtime_minutes", 0)
        defect_qty = row.get("defect_qty", 0)
        reason_code = row.get("reason_code", "NONE")

        # Volume variance
        volume_variance = actual_qty - planned_qty
        volume_variance_pct = (volume_variance / planned_qty * 100) if planned_qty > 0 else 0

        # Timing variance
        start_planned = row.get("start_planned", "")
        start_actual = row.get("start_actual", "")
        end_planned = row.get("end_planned", "")
        end_actual = row.get("end_actual", "")

        row["planned_hours"] = 8.0  # default shift length
        oee = compute_oee(row)

        # Classify variance severity for this shift
        abs_pct = abs(volume_variance_pct)
        if abs_pct >= 15:
            severity = "critical"
        elif abs_pct >= 5:
            severity = "drifting"
        else:
            severity = "within-tolerance"

        shift_variances.append({
            "shift_id": shift_id,
            "line_id": line_id,
            "product_id": product_id,
            "planned_qty": planned_qty,
            "actual_qty": actual_qty,
            "volume_variance": volume_variance,
            "volume_variance_pct": round(volume_variance_pct, 2),
            "downtime_minutes": downtime_mins,
            "defect_qty": defect_qty,
            "reason_code": reason_code,
            "start_planned": start_planned,
            "start_actual": start_actual,
            "end_planned": end_planned,
            "end_actual": end_actual,
            "oee": oee,
            "severity": severity,
        })

        total_planned += planned_qty
        total_actual += actual_qty
        total_defects += defect_qty

    # Summary
    overall_pct = ((total_actual - total_planned) / total_planned * 100) if total_planned > 0 else 0
    overall_quality = 1.0 - (total_defects / total_actual) if total_actual > 0 else 1.0

    # Overall verdict
    critical_count = sum(1 for s in shift_variances if s["severity"] == "critical")
    drifting_count = sum(1 for s in shift_variances if s["severity"] == "drifting")

    if critical_count > 0:
        overall_severity = "critical"
    elif drifting_count > 0:
        overall_severity = "drifting"
    else:
        overall_severity = "within-tolerance"

    output = {
        "computed_at": datetime.utcnow().isoformat() + "Z",
        "summary": {
            "total_planned_qty": total_planned,
            "total_actual_qty": total_actual,
            "overall_volume_variance_pct": round(overall_pct, 2),
            "total_defects": total_defects,
            "overall_quality_rate": round(overall_quality, 4),
            "shifts_analyzed": len(shift_variances),
            "critical_shifts": critical_count,
            "drifting_shifts": drifting_count,
            "overall_severity": overall_severity,
        },
        "shift_variances": shift_variances,
    }

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(output, indent=2))

    print(f"[variance-calc] Analyzed {len(shift_variances)} shifts")
    print(f"[variance-calc] Overall volume variance: {overall_pct:+.1f}%")
    print(f"[variance-calc] Overall severity: {overall_severity}")
    print(f"[variance-calc] Written to {output_file}")


if __name__ == "__main__":
    main()
