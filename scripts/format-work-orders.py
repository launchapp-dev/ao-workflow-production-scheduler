#!/usr/bin/env python3
"""
Work Order Formatter
Reads data/capacity-plan.json + config/bom.yaml + config/production-lines.yaml
Generates individual work orders at data/work-orders/WO-{date}-{seq:04d}.json
Also writes data/work-order-manifest.json listing all generated WOs
"""

import json
import sys
from datetime import datetime, date
from pathlib import Path


def load_yaml_simple(path):
    try:
        import yaml
        return yaml.safe_load(Path(path).read_text())
    except ImportError:
        raise SystemExit("Install pyyaml: pip install pyyaml")


def format_work_order(job, seq, bom_data, lines_data, products_data):
    """Build a complete work order dict for a single job assignment."""
    product_id = job["product_id"]
    line_id = job["line_id"]
    shift = job["shift"]
    shift_date = job["shift_date"]
    start_time = job["start_time"]
    end_time = job["end_time"]
    quantity = job["quantity"]
    priority = job.get("priority", "standard")
    changeover_from = job.get("changeover_from")

    # Work order ID: WO-YYYYMMDD-{seq:04d}
    date_str = shift_date.replace("-", "")
    wo_id = f"WO-{date_str}-{seq:04d}"

    # Build materials list from BOM
    materials_list = []
    if product_id in bom_data:
        for component in bom_data[product_id]:
            gross_qty = round(quantity * component["quantity_per_unit"] * component.get("yield_factor", 1.0), 1)
            materials_list.append({
                "material_id": component["material_id"],
                "quantity_required": gross_qty,
                "unit": component["unit"],
                "is_sub_assembly": component.get("is_sub_assembly", False),
                "stage_by": start_time,
            })

    # Setup instructions
    setup_instructions = []

    # Changeover from previous product
    if changeover_from:
        line_cfg = lines_data.get(line_id, {})
        changeover_matrix = line_cfg.get("changeover_matrix", {})
        changeover_mins = changeover_matrix.get(changeover_from, {}).get(product_id, 30)
        setup_instructions.append(
            f"CHANGEOVER: Remove {changeover_from} tooling. Clean line. "
            f"Set up {product_id} tooling. Allow {changeover_mins} minutes."
        )

    # Quality hold check
    product_cfg = products_data.get(product_id, {})
    if product_cfg.get("quality_hold"):
        setup_instructions.append(
            f"QUALITY HOLD ACTIVE: {product_id} requires 100% inspection. "
            "Contact QC supervisor before starting run. Sample every 10th unit."
        )

    setup_instructions.append(f"Verify all materials staged ({len(materials_list)} line items).")
    setup_instructions.append(f"Confirm {line_id} is clear and calibrated.")

    # Quality checkpoints
    quality_checkpoints = [
        {"milestone": "first_article", "at_qty": 1, "action": "Inspect first unit before continuing"},
        {"milestone": "mid_run", "at_qty": quantity // 2, "action": "Random sample inspection (5 units)"},
        {"milestone": "end_of_run", "at_qty": quantity, "action": "Final batch inspection and count"},
    ]
    if product_cfg.get("quality_hold"):
        quality_checkpoints.insert(0, {
            "milestone": "pre_run_authorization",
            "at_qty": 0,
            "action": "QC supervisor must sign off before production starts",
        })

    return {
        "work_order_id": wo_id,
        "sequence": seq,
        "product_id": product_id,
        "product_name": product_cfg.get("name", product_id),
        "line_id": line_id,
        "shift": shift,
        "shift_date": shift_date,
        "start_time": start_time,
        "end_time": end_time,
        "quantity": quantity,
        "priority": priority,
        "changeover_from": changeover_from,
        "materials_list": materials_list,
        "setup_instructions": setup_instructions,
        "quality_checkpoints": quality_checkpoints,
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }


def main():
    base = Path(__file__).parent.parent

    capacity_plan_file = base / "data" / "capacity-plan.json"
    bom_file = base / "config" / "bom.yaml"
    lines_file = base / "config" / "production-lines.yaml"
    products_file = base / "config" / "products.yaml"
    wo_dir = base / "data" / "work-orders"
    manifest_file = base / "data" / "work-order-manifest.json"

    for f in [capacity_plan_file, bom_file, lines_file, products_file]:
        if not f.exists():
            print(f"[format-work-orders] ERROR: {f} not found")
            sys.exit(1)

    capacity_plan = json.loads(capacity_plan_file.read_text())
    bom_raw = load_yaml_simple(bom_file)["bom"]
    lines_raw = load_yaml_simple(lines_file)["production_lines"]
    products_raw = load_yaml_simple(products_file)["products"]

    # Index products by id
    products_data = {p["id"]: p for p in products_raw}

    wo_dir.mkdir(parents=True, exist_ok=True)

    work_orders = []
    seq = 1

    for job in capacity_plan.get("jobs", []):
        wo = format_work_order(job, seq, bom_raw, lines_raw, products_data)
        wo_file = wo_dir / f"{wo['work_order_id']}.json"
        wo_file.write_text(json.dumps(wo, indent=2))
        work_orders.append({
            "work_order_id": wo["work_order_id"],
            "product_id": wo["product_id"],
            "line_id": wo["line_id"],
            "shift": wo["shift"],
            "shift_date": wo["shift_date"],
            "start_time": wo["start_time"],
            "quantity": wo["quantity"],
            "priority": wo["priority"],
            "file": str(wo_file.relative_to(base)),
        })
        print(f"[format-work-orders] Created {wo['work_order_id']} — {wo['product_id']} x{wo['quantity']} on {wo['line_id']} ({wo['shift']} {wo['shift_date']})")
        seq += 1

    manifest = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "total_work_orders": len(work_orders),
        "work_orders": work_orders,
    }
    manifest_file.write_text(json.dumps(manifest, indent=2))

    print(f"[format-work-orders] Generated {len(work_orders)} work orders")
    print(f"[format-work-orders] Manifest written to {manifest_file}")


if __name__ == "__main__":
    main()
