"""Invoice extraction and two-way match prototype. Python 3.10+."""
from .paths import PROJECT_ROOT
from contextlib import closing as _resource_closing
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import quote
from urllib.request import urlopen
from xml.etree import ElementTree as ET

ROOT = PROJECT_ROOT
DATA = ROOT / "data"
NUMBER = r"-?\d+(?:[ \u00a0\u202f]\d{3})*,\d+"
COLUMNS = re.compile(r"\s{3,}")


def decimal(value):
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Non-finite amount")
    return result


def amount(value):
    return re.sub(r"\s", "", value).replace(",", ".")


def required(pattern, text, label):
    m = re.search(pattern, text)
    if not m:
        raise ValueError(f"Missing or unsupported PDF field: {label}")
    return m.group(1).strip()


def download():
    source = json.loads((ROOT / "sources.json").read_text())
    DATA.mkdir(exist_ok=True)

    def fetch(row):
        path = DATA / Path(row["path"]).name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
            return
        url = f"https://raw.githubusercontent.com/{source['repository']}/{source['commit']}/{quote(row['path'])}"
        with urlopen(url, timeout=30) as response:
            payload = response.read(2_000_000)
        if hashlib.sha256(payload).hexdigest() != row["sha256"]:
            raise ValueError(f"Unexpected bytes for {path.name}")
        path.write_bytes(payload)

    with ThreadPoolExecutor(max_workers=6) as executor:
        list(executor.map(fetch, source["files"]))


def visible_invoice(pdf):
    """Read the PDF text layer only. Supports the FNFE sample layout."""
    text = subprocess.run(
        ["pdftotext", "-layout", str(pdf.resolve()), "-"],
        capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout
    return parse_text(text)


def parse_text(text):
    """Parse FNFE layout text; never reads embedded XML."""
    po = re.search(r"(?m)^\s*N° BON DE COMMANDE\s*:[ \t]*([\w./-]+)", text)
    result = {
        "invoice_number": required(r"(?m)^.*?\bFACTURE N°\s*:[ \t]*([\w./-]+)", text, "invoice number"),
        "issue_date": datetime.strptime(required(r"(?m)^\s*Date\s*:[ \t]*(\d{2}/\d{2}/\d{4})", text, "issue date"), "%d/%m/%Y").date().isoformat(),
        "supplier": required(r"(?m)^LOGO (.+?)[ \t]{3,}FACTURE N°", text, "supplier"),
        "currency": required(r"DEVISE[^\n]*\(([A-Z]{3})\)", text, "currency"),
        "po_number": po[1] if po else None,
        "gross_total": None,
        "lines": [],
    }
    lines = text.splitlines()
    total = next((i for i, line in enumerate(lines) if re.search(r"TOTAL HT\s+TOTAL TVA\s+TOTAL TTC", line)), None)
    if total is None:
        raise ValueError("Gross total header not found")
    for line in lines[total+1:total+6]:
        cols = COLUMNS.split(line.strip())
        if len(cols) >= 3 and all(re.fullmatch(NUMBER, col) for col in cols[-3:]):
            result["gross_total"] = amount(cols[-1])
            break
    if result["gross_total"] is None:
        raise ValueError("Gross total value not found")
    for i, line in enumerate(lines[:total]):
        cols = COLUMNS.split(line.strip())
        if len(cols) not in (5, 6) or not cols[0].isdigit() or not all(re.fullmatch(NUMBER, v) for v in cols[-3:-1]):
            continue
        name = cols[1] if len(cols) == 6 else required(r"(.+?)[ \t]{3,}\(Brut:", lines[i-1].strip(), "line name")
        result["lines"].append({
            "line_id": cols[0], "item": name.split(" - ", 1)[0],
            "quantity": amount(cols[-3]),
            "unit_price": amount(required(r"\(Net\):[ \t]*(" + NUMBER + ")", lines[i+1], "net unit price")),
            "line_total": amount(cols[-2]),
        })
    if not result["lines"]:
        raise ValueError("No supported line items")
    return result


def reference_invoice(pdf, *, include_structure=False):
    """Read embedded CII only for benchmark/reference data."""
    from pypdf import PdfReader
    attachments = PdfReader(pdf).attachments.get("factur-x.xml", [])
    if len(attachments) != 1:
        raise ValueError("Expected exactly one factur-x.xml attachment")
    root = ET.fromstring(attachments[0])

    def field(element, path):
        value = element.findtext("./" + "/".join("{*}"+k for k in path.split("/")))
        return value.strip() if value and value.strip() else None

    header = root.find("./{*}ExchangedDocument")
    trade = root.find("./{*}SupplyChainTradeTransaction")
    agreement = trade.find("./{*}ApplicableHeaderTradeAgreement")
    settlement = trade.find("./{*}ApplicableHeaderTradeSettlement")
    issued = field(header, "IssueDateTime/DateTimeString")
    result = {
        "invoice_number": field(header, "ID"),
        "type_code": field(header, "TypeCode"),
        "issue_date": datetime.strptime(issued, "%Y%m%d").date().isoformat(),
        "supplier": field(agreement, "SellerTradeParty/Name"),
        "currency": field(settlement, "InvoiceCurrencyCode"),
        "po_number": field(agreement, "BuyerOrderReferencedDocument/IssuerAssignedID"),
        "gross_total": field(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation/GrandTotalAmount"),
        "lines": [{
            "line_id": field(line, "AssociatedDocumentLineDocument/LineID"),
            "item": field(line, "SpecifiedTradeProduct/Name"),
            "quantity": field(line, "SpecifiedLineTradeDelivery/BilledQuantity"),
            "unit_price": field(line, "SpecifiedLineTradeAgreement/NetPriceProductTradePrice/ChargeAmount"),
            "line_total": field(line, "SpecifiedLineTradeSettlement/SpecifiedTradeSettlementLineMonetarySummation/LineTotalAmount"),
        } for line in trade.findall("./{*}IncludedSupplyChainTradeLineItem")],
    }

    if include_structure:
        nodes = trade.findall("./{*}IncludedSupplyChainTradeLineItem")
        for line, node in zip(result["lines"], nodes):
            line.update(
                description=field(node, "SpecifiedTradeProduct/Description"),
                line_type=field(node, "AssociatedDocumentLineDocument/LineStatusReasonCode"),
                parent_line_id=field(node, "AssociatedDocumentLineDocument/ParentLineID"),
            )
    return result


def compare(reference, predicted, keys):
    def normalize(key, value):
        return decimal(value) if value is not None and key in ("gross_total", "quantity", "unit_price", "line_total") else value
    return [k for k in keys if normalize(k, reference.get(k)) != normalize(k, predicted.get(k))]


def audit():
    rows = []
    head_keys = ("invoice_number", "issue_date", "supplier", "currency", "po_number", "gross_total")
    line_keys = ("line_id", "item", "quantity", "unit_price", "line_total")
    files = sorted(DATA.glob("*.pdf"))
    if not files:
        raise ValueError("No PDFs. Run fetch first.")
    for pdf in files:
        reference = reference_invoice(pdf)
        row = {"file": pdf.name, "profile": pdf.stem.rsplit("_", 2)[-2],
               "type_code":reference["type_code"], "po_number": reference["po_number"],
               "lines": len(reference["lines"]),
               "missing_reference": [k for k in head_keys if k != "po_number" and reference[k] is None] +
               [f"line[{i}].{k}" for i, line in enumerate(reference["lines"], 1) for k in line_keys if line[k] is None]}
        if row["profile"] == "EN16931" and row["type_code"] == "380":
            try:
                predicted = visible_invoice(pdf)
                errors = compare(reference, predicted, head_keys)
                if len(reference["lines"]) != len(predicted["lines"]):
                    errors.append("line_count")
                for i, (expected, observed) in enumerate(zip(reference["lines"], predicted["lines"]), 1):
                    errors.extend(f"line[{i}].{k}" for k in compare(expected, observed, line_keys))
                row["pdf_vs_xml_differences"] = errors
            except (ValueError, subprocess.CalledProcessError) as exc:
                row["extraction_error"] = str(exc)
        rows.append(row)
    return rows


def match(invoice, order):
    if not invoice["po_number"]:
        return [{"reason": "missing_po_number"}]
    if invoice["po_number"] != order["po_number"]:
        return [{"reason": "no_matching_po"}]
    differences = []
    for k in ("supplier", "currency"):
        if invoice[k] != order[k]:
            differences.append({"reason": k, "expected": order[k], "actual": invoice[k]})
    # These demo documents carry no usable PO line ID on most rows.
    # Compare by item name only when each side has a unique name for each item.
    expected = {line["item"]:line for line in order["lines"]}
    actual = {line["item"]:line for line in invoice["lines"]}
    if len(expected) != len(order["lines"]) or len(actual) != len(invoice["lines"]):
        return differences + [{"reason": "ambiguous_item"}]
    if set(expected) != set(actual):
        differences.append({"reason": "different_items", "missing": sorted(expected.keys()-actual.keys()),
                            "unexpected": sorted(actual.keys()-expected.keys())})
    for item in sorted(expected.keys() & actual.keys()):
        for k in compare(expected[item], actual[item], ("quantity", "unit_price", "line_total")):
            differences.append({"reason": k, "item": item, "expected": expected[item][k], "actual": actual[item][k]})
    return differences


def process(pdf, order, db):
    try:
        invoice = visible_invoice(pdf)
    except (ValueError, subprocess.CalledProcessError) as exc:
        return {"status": "needs_review", "issues": [{"reason": "unsupported_pdf", "detail": str(exc)}]}
    fingerprint = hashlib.sha256(pdf.read_bytes()).hexdigest()
    with _resource_closing(sqlite3.connect(db, isolation_level="IMMEDIATE")) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS registered (supplier TEXT, number TEXT, sha TEXT NOT NULL, invoice TEXT NOT NULL, PRIMARY KEY(supplier, number))")
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute("SELECT sha FROM registered WHERE supplier=? AND number=?",
                                (invoice["supplier"], invoice["invoice_number"])).fetchone()
        if previous:
            status = "duplicate" if previous[0] == fingerprint else "needs_review"
            issues = [{"reason": "already_registered" if status == "duplicate" else "same_number_different_file"}]
        else:
            issues = match(invoice, order)
            status = "needs_review" if issues else "registered"
            if not issues:
                conn.execute("INSERT INTO registered VALUES (?, ?, ?, ?)", (invoice["supplier"], invoice["invoice_number"], fingerprint, json.dumps(invoice, ensure_ascii=False)))
    return {"status": status, "issues": issues, "invoice": invoice}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fetch")
    sub.add_parser("audit")
    extract = sub.add_parser("extract")
    extract.add_argument("pdf", type=Path)
    run = sub.add_parser("process")
    run.add_argument("pdf", type=Path)
    run.add_argument("order", type=Path)
    run.add_argument("--db", type=Path, default=ROOT / "demo.sqlite")
    args = parser.parse_args()
    if args.command == "fetch":
        download()
        return
    if args.command == "audit":
        result = audit()
    elif args.command == "extract":
        result = visible_invoice(args.pdf)
    else:
        result = process(args.pdf, json.loads(args.order.read_text()), args.db)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
