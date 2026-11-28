"""Re-evaluate the four saved layout trial outputs without running a model."""
from .paths import PROJECT_ROOT

import argparse
import copy
import hashlib
import json
import logging
from pathlib import Path

from . import review_flow
from . import vision_backend
from . import workflow
ROOT = PROJECT_ROOT
CASES = (
    ("UC2_F202500004_00-INV_20250701_EN16931_FX", "headers_and_lines", False, False),
    ("Facture_F20260023-LE_FOURNISSEUR-POUR-LE_CLIENT_BASICWL_FX", "headers_only", True, False),
    ("UC12_F202600025_SOUS-LIGNE_EXTENDED_FX", "headers_and_lines", True, True),
    ("UC13_F202600037_EN16931_FX", "headers_and_lines", True, True),
)


def separate_description(invoice, enabled):
    result = copy.deepcopy(invoice)
    changes = []
    if not enabled:
        return result, changes
    for index, line in enumerate(result["lines"], 1):
        original = line.get("item")
        if not isinstance(original, str):
            continue
        name, separator, description = original.partition(" - ")
        if not separator or not name.strip() or not description.strip():
            continue
        line["item"] = name.strip()
        if not line.get("description"):
            line["description"] = description.strip()
        changes.append({"field": f"line[{index}].item", "before": original, "after": line["item"]})
    return result, changes


def score(reference, prediction, scope):
    if scope == "headers_only":
        differences = vision_backend.compare_fields(reference, prediction, vision_backend.FIELDS)
    else:
        differences = vision_backend.evaluate(reference, prediction)
    return {"status": "mismatch" if differences else "pass", "differences": differences}


def replay(folder):
    sources = json.loads((ROOT / "sources.json").read_text(encoding="utf-8"))
    hashes = {Path(entry["path"]).name: entry["sha256"] for entry in sources["files"]}
    report = {
        "method": "post-hoc replay of saved predictions; no new inference",
        "source_commit": sources["commit"],
        "results": [],
    }
    for stem, scope, comma, split in CASES:
        candidates = sorted(folder.rglob(stem + ".json"))
        if len(candidates) != 1:
            raise ValueError(f"Expected exactly one saved JSON for {stem}, found {len(candidates)}")
        path = candidates[0]
        raw = path.read_bytes()
        prediction = json.loads(raw)
        pdf = workflow.DATA / (stem + ".pdf")
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if digest != hashes[pdf.name]:
            raise ValueError(f"PDF does not match pinned source: {pdf.name}")
        reference = workflow.reference_invoice(pdf)
        normalized, changes = review_flow.normalize(prediction, comma)
        # Supplier and other generic normalization must not affect this comparison.
        decimal_only = copy.deepcopy(prediction)
        decimal_only["gross_total"] = normalized.get("gross_total")
        for target, source in zip(decimal_only["lines"], normalized["lines"], strict=True):
            for key in review_flow.NUMBERS:
                if key in source:
                    target[key] = source[key]
        changes = [change for change in changes if change["field"] != "supplier"]
        combined, item_changes = separate_description(decimal_only, split)
        report["results"].append({
            "file": pdf.name,
            "pdf_sha256": digest,
            "prediction": str(path.relative_to(folder)),
            "prediction_sha256": hashlib.sha256(raw).hexdigest(),
            "scope": scope,
            "reference_line_count": len(reference["lines"]) if scope != "headers_only" else None,
            "predicted_line_count": len(prediction["lines"]),
            "numeric_convention": "decimal_comma" if comma else "decimal_point",
            "split_displayed_item_and_description": split,
            "raw": score(reference, prediction, scope),
            "decimal_normalized": score(reference, decimal_only, scope),
            "decimal_and_item_normalized": score(reference, combined, scope),
            "numeric_changes": changes,
            "item_changes": item_changes,
        })
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--output", type=Path, help="New report path")
    args = parser.parse_args()
    # Invalid raw numerics are recorded in the report, without repeated warnings.
    logging.basicConfig(level=logging.ERROR)
    output = args.output or args.folder / "replay-evaluation.json"
    try:
        report = replay(args.folder)
        with output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Re-evaluation failed: {exc}\n")
    print("PDF | scope | raw | decimal | decimal+item")
    for row in report["results"]:
        scores = [str(len(row[key]["differences"])) for key in
                  ("raw", "decimal_normalized", "decimal_and_item_normalized")]
        print(" | ".join([row["file"], row["scope"], *scores]))
        remaining = row["decimal_and_item_normalized"]["differences"]
        if remaining:
            print("  remaining: " + ", ".join(remaining))
    print(f"Report: {output}")


if __name__ == "__main__":
    main()
