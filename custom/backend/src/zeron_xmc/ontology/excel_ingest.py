"""Real Excel (.xlsx) & CSV tabular parser and AutoOntology -> SHACL -> Entity Graph ingester."""

from __future__ import annotations

import csv
import io
from typing import Any

from zeron_xmc.ontology.auto_ontology import bootstrap_schema_to_ontology
from zeron_xmc.ontology.loader import resolve_trade
from zeron_xmc.ontology.shacl import validate_site_payload_shacl


def _decode_csv_text(raw_bytes: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def parse_tabular_bytes(
    filename: str,
    raw_bytes: bytes,
    *,
    max_rows: int = 2000,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Parse ``.xlsx`` or ``.csv`` bytes into ``(headers, row_dicts)`` safely."""
    lower = (filename or "").strip().lower()
    if lower.endswith(".xlsx"):
        import openpyxl  # noqa: PLC0415

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            ws = wb.active
            if ws is None:
                return [], []
            headers: list[str] = []
            rows: list[dict[str, Any]] = []
            for raw_row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() if c is not None else "" for c in raw_row]
                if not any(cells):
                    continue
                if not headers:
                    headers = [c or f"col_{idx + 1}" for idx, c in enumerate(cells)]
                    continue
                row_dict = {
                    headers[i]: (cells[i] if i < len(cells) else "")
                    for i in range(len(headers))
                }
                rows.append(row_dict)
                if len(rows) >= max_rows:
                    break
            return headers, rows
        finally:
            wb.close()

    # Default: CSV / TSV text decoding with UTF-8 / GB18030 support.
    text = _decode_csv_text(raw_bytes)
    reader = csv.DictReader(io.StringIO(text))
    headers = [str(h).strip() for h in (reader.fieldnames or []) if str(h).strip()]
    rows = []
    for raw_dict in reader:
        clean = {str(k).strip(): str(v or "").strip() for k, v in raw_dict.items() if k is not None}
        if any(clean.values()):
            rows.append(clean)
            if len(rows) >= max_rows:
                break
    return headers, rows


def _to_float_or_none(raw: Any) -> float | None:
    text = str(raw or "").strip().replace(",", "").replace("¥", "").replace("￥", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def map_rows_to_canonical(
    rows: list[dict[str, Any]],
    property_mappings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Project raw tabular row dicts onto canonical ontology field names."""
    col_to_canonical = {
        str(m["source_column"]): str(m["canonical_field"])
        for m in property_mappings
        if m.get("source_column") and m.get("canonical_field")
    }
    numeric_fields = {
        "claimed_workdays",
        "claimed_unit_rate",
        "claimed_amount_cny",
        "verified_workdays",
        "actual_paid_cny",
    }
    projected: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {}
        for src_col, canon in col_to_canonical.items():
            val = row.get(src_col)
            if val is None or str(val).strip() == "":
                continue
            if canon in numeric_fields:
                num = _to_float_or_none(val)
                if num is not None:
                    item[canon] = num
            else:
                item[canon] = str(val).strip()
        if "trade_name" in item:
            tr = resolve_trade(str(item["trade_name"]))
            if tr is not None:
                item["normalized_trade_zh"] = tr.name_zh
                item["bsdd_uri"] = tr.bsdd_uri
        if item:
            projected.append(item)
    return projected


def ingest_tabular_file_to_ontology(
    *,
    filename: str,
    raw_bytes: bytes,
    project_id: str = "default",
    persist_entities: bool = False,
    repo: Any | None = None,
    user_id: int | None = None,
) -> dict[str, Any]:
    """Full AutoOntology -> Canonical Projection -> W3C SHACL -> Optional Entity Graph ingestion."""
    headers, raw_rows = parse_tabular_bytes(filename, raw_bytes)
    bootstrap = bootstrap_schema_to_ontology(
        source_name=filename,
        columns=headers,
        sample_rows=raw_rows[:30],
    )
    inferred_cls = str(bootstrap["inferred_ontology_class"])
    canonical_rows = map_rows_to_canonical(raw_rows, bootstrap["property_mappings"])

    shacl_payload: dict[str, Any] = {"project_id": project_id}
    if inferred_cls == "SiteVisaEvent":
        shacl_payload["visa_events"] = canonical_rows
    elif inferred_cls == "WageDisbursementBatch":
        shacl_payload["wage_records"] = canonical_rows
    elif inferred_cls in {"SiteWorker", "SpecialOperationCert"}:
        shacl_payload["workers"] = canonical_rows
    shacl_report = validate_site_payload_shacl(shacl_payload)

    ingested_count = 0
    if persist_entities and repo is not None and user_id is not None:
        for idx, rec in enumerate(canonical_rows[:500]):
            canon_key = (
                str(
                    rec.get("visa_no")
                    or rec.get("id_card")
                    or rec.get("cert_no")
                    or rec.get("person_name")
                    or f"row_{idx + 1}"
                ).strip()
            )
            display = str(
                rec.get("person_name")
                or rec.get("visa_no")
                or rec.get("project_name")
                or canon_key
            ).strip()
            valid_from = str(rec.get("visa_date") or rec.get("work_date") or rec.get("target_month") or "")
            repo.upsert_entity(
                user_id=int(user_id),
                project_id=project_id,
                ontology_cls=inferred_cls,
                canonical_key=f"{canon_key}#{idx + 1}" if inferred_cls in {"AttendanceRecord", "SiteVisaEvent"} else canon_key,
                display_name=display,
                payload=rec,
                source_uri=f"upload://{filename}#row={idx + 2}",
                fetch_status="success",
                confidence=float(bootstrap["class_confidence"]),
                valid_from=valid_from,
            )
            ingested_count += 1
        repo.record_audit(
            user_id=int(user_id),
            project_id=project_id,
            audit_kind=f"file_ingest:{inferred_cls}",
            conforms=bool(shacl_report["conforms"]),
            violation_count=int(shacl_report["violation_count"]),
            warning_count=int(shacl_report["warning_count"]),
            report={
                "filename": filename,
                "row_count": len(canonical_rows),
                "ingested_entities": ingested_count,
            },
        )

    return {
        "filename": filename,
        "row_count": len(raw_rows),
        "projected_count": len(canonical_rows),
        "ingested_entities": ingested_count,
        "bootstrap": bootstrap,
        "shacl_report": shacl_report,
        "sample_canonical_rows": canonical_rows[:10],
    }
