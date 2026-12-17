"""Write docs/data_dictionary.md from the dbt manifest (run `dbt parse` first).

Descriptions come from the model YAML, so the dictionary cannot drift from the
documented models.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "dbt_premiumiq" / "target" / "manifest.json"
OUT = ROOT / "docs" / "data_dictionary.md"
LAYERS = [
    ("staging", "Staging"),
    ("intermediate", "Intermediate"),
    ("marts/dimensions", "Dimensions"),
    ("marts/facts", "Facts"),
    ("marts/premium", "Premium marts"),
    ("marts/billing", "Billing marts"),
    ("marts/commissions", "Commission marts"),
    ("marts/accounting", "Accounting marts"),
]


def main() -> None:
    manifest = json.loads(MANIFEST.read_text())
    models = [n for n in manifest["nodes"].values() if n["resource_type"] == "model"]
    tests_by_model: dict[str, list[str]] = {}
    for node in manifest["nodes"].values():
        if node["resource_type"] == "test" and node.get("attached_node"):
            meta = node.get("test_metadata") or {}
            column = node.get("column_name")
            if meta and column:
                tests_by_model.setdefault(f"{node['attached_node']}.{column}", []).append(
                    meta["name"]
                )
    lines = [
        "# Data dictionary",
        "",
        "Generated from the dbt manifest by `scripts/generate_data_dictionary.py`; edit the",
        "model YAML, not this file. All data is synthetic.",
        "",
        "Contents: "
        + " · ".join(f"[{title}](#{title.lower().replace(' ', '-')})" for _, title in LAYERS),
        "",
        "See [the entity relationship diagram](architecture.md#entity-relationships) for how",
        "the dimensional models join.",
    ]
    for folder, title in LAYERS:
        layer = sorted(
            (
                m
                for m in models
                if m["original_file_path"].startswith(f"models/{folder}/")
                and m["original_file_path"].count("/") == folder.count("/") + 2
            ),
            key=lambda m: m["name"],
        )
        if not layer:
            continue
        lines += ["", f"## {title}", ""]
        for model in layer:
            materialized = model["config"].get("materialized", "")
            lines += [
                f"### `{model['name']}`",
                "",
                f"*{materialized}* · `{model['original_file_path']}`",
                "",
                " ".join(model["description"].split()) or "_No description._",
                "",
            ]
            if model["columns"]:
                lines += ["| column | description | tests |", "|---|---|---|"]
                for name, column in model["columns"].items():
                    tests = ", ".join(
                        sorted(set(tests_by_model.get(f"{model['unique_id']}.{name}", [])))
                    )
                    desc = " ".join(column.get("description", "").split()).replace("|", "\\|")
                    lines.append(f"| `{name}` | {desc} | {tests} |")
                lines.append("")
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(models)} models)")


if __name__ == "__main__":
    main()
