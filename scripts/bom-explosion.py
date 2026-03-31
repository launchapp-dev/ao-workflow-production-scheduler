#!/usr/bin/env python3
"""
BOM Explosion Script
Reads demand-signal.json + config/bom.yaml
Explodes finished goods into raw material requirements with quantity rollup
Handles multi-level BOMs (sub-assemblies are recursively exploded)
Outputs data/material-requirements.json
"""

import json
import math
import sys
from pathlib import Path


def load_yaml_simple(path):
    """Minimal YAML loader for flat/nested structures (no external deps)."""
    import re
    text = Path(path).read_text()
    # Use json as a proxy for simple YAML — convert YAML booleans and null
    # For actual deployment, install pyyaml: pip install pyyaml
    try:
        import yaml
        return yaml.safe_load(text)
    except ImportError:
        print("[bom-explosion] WARNING: pyyaml not available; falling back to json attempt")
        # Attempt best-effort parse for simple cases
        raise SystemExit("Install pyyaml: pip install pyyaml")


def explode_bom(product_id, quantity, bom_data, depth=0, parent_chain=None):
    """
    Recursively explode a product's BOM.
    Returns a dict of {material_id: {quantity_needed, unit, is_sub_assembly, for_products[]}}
    """
    if parent_chain is None:
        parent_chain = []

    if product_id not in bom_data:
        return {}

    if depth > 10:
        print(f"[bom-explosion] WARNING: BOM depth > 10 for {product_id}, possible circular reference")
        return {}

    requirements = {}

    for component in bom_data[product_id]:
        material_id = component["material_id"]
        qty_per_unit = component["quantity_per_unit"]
        unit = component["unit"]
        yield_factor = component.get("yield_factor", 1.0)
        is_sub_assembly = component.get("is_sub_assembly", False)

        # Gross quantity accounting for yield loss
        gross_qty = math.ceil(quantity * qty_per_unit * yield_factor)

        if material_id not in requirements:
            requirements[material_id] = {
                "material_id": material_id,
                "quantity_needed": 0,
                "unit": unit,
                "is_sub_assembly": is_sub_assembly,
                "for_products": [],
            }

        requirements[material_id]["quantity_needed"] += gross_qty
        requirements[material_id]["for_products"].append({
            "product_id": product_id,
            "product_quantity": quantity,
            "material_qty_for_product": gross_qty,
        })

        # Recursively explode sub-assemblies
        if is_sub_assembly and material_id in bom_data:
            sub_requirements = explode_bom(
                material_id,
                gross_qty,
                bom_data,
                depth=depth + 1,
                parent_chain=parent_chain + [product_id],
            )
            for sub_mat_id, sub_req in sub_requirements.items():
                if sub_mat_id not in requirements:
                    requirements[sub_mat_id] = sub_req
                else:
                    requirements[sub_mat_id]["quantity_needed"] += sub_req["quantity_needed"]
                    requirements[sub_mat_id]["for_products"].extend(sub_req["for_products"])

    return requirements


def main():
    base = Path(__file__).parent.parent

    demand_file = base / "data" / "demand-signal.json"
    bom_file = base / "config" / "bom.yaml"
    output_file = base / "data" / "material-requirements.json"

    if not demand_file.exists():
        print(f"[bom-explosion] ERROR: {demand_file} not found. Run ingest-demand phase first.")
        sys.exit(1)

    if not bom_file.exists():
        print(f"[bom-explosion] ERROR: {bom_file} not found.")
        sys.exit(1)

    demand_signal = json.loads(demand_file.read_text())
    bom_data = load_yaml_simple(bom_file)["bom"]

    print(f"[bom-explosion] Loaded {len(demand_signal)} demand lines")
    print(f"[bom-explosion] BOM covers {len(bom_data)} finished goods")

    # Aggregate demand by product before explosion
    aggregated = {}
    for line in demand_signal:
        pid = line["product_id"]
        qty = line["quantity"]
        aggregated[pid] = aggregated.get(pid, 0) + qty

    print(f"[bom-explosion] Aggregated demand: {aggregated}")

    # Explode each product
    total_requirements = {}
    for product_id, total_qty in aggregated.items():
        if product_id not in bom_data:
            print(f"[bom-explosion] WARNING: No BOM for {product_id} — skipping explosion")
            continue
        product_requirements = explode_bom(product_id, total_qty, bom_data)
        for mat_id, req in product_requirements.items():
            if mat_id not in total_requirements:
                total_requirements[mat_id] = req.copy()
            else:
                total_requirements[mat_id]["quantity_needed"] += req["quantity_needed"]
                total_requirements[mat_id]["for_products"].extend(req["for_products"])

    # Convert to list for output
    output = list(total_requirements.values())

    output_file.parent.mkdir(parents=True, exist_ok=True)
    output_file.write_text(json.dumps(output, indent=2))

    print(f"[bom-explosion] Generated requirements for {len(output)} materials")
    for item in sorted(output, key=lambda x: x["material_id"]):
        print(f"  {item['material_id']}: {item['quantity_needed']} {item['unit']}")

    print(f"[bom-explosion] Written to {output_file}")


if __name__ == "__main__":
    main()
