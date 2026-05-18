from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

CONF_THRESHOLD = 0.75


@dataclass
class ValidationIssue:
    code: str
    message: str
    field: str | None = None
    severity: str = "error"


def _norm_shift(raw: str | int | None) -> str | None:
    if raw is None:
        return None
    s = str(raw).strip().upper().replace(" ", "")
    roman_map = {"I": "I", "II": "II", "III": "III"}
    if s in roman_map:
        return s
    if s in {"1", "2", "3"}:
        return {"1": "I", "2": "II", "3": "III"}[s]
    return str(raw).strip()


def _norm_machine(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw).strip()
    s = re.sub(r"\s*-\s*", "-", s, flags=re.IGNORECASE)
    s = re.sub(r"^mc", "MC", s, flags=re.IGNORECASE)
    return s


def _empty(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        t = val.strip()
        if not t:
            return True
        if t in {"-", "—", "–", "NA", "N/A", ".", ".."}:
            return True
    return False


def validate_row(
    data: dict[str, Any],
    confidence: dict[str, float],
    *,
    sibling_work_orders: list[str | None],
    row_work_order: str | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    issues: list[ValidationIssue] = []
    d = dict(data)
    low: list[str] = []

    fields = [
        "date",
        "shift",
        "employee_no",
        "operation_code",
        "machine_no",
        "work_order_no",
        "quantity_produced",
        "time_taken_hours",
    ]
    for f in fields:
        c = float(confidence.get(f, 0.85))
        if c < CONF_THRESHOLD:
            low.append(f)

    for f in fields:
        if _empty(d.get(f)) and f != "quantity_produced":
            issues.append(
                ValidationIssue("missing_field", f"Missing mandatory field: {f}", field=f, severity="error")
            )
        elif f == "quantity_produced" and _empty(d.get(f)):
            issues.append(
                ValidationIssue(
                    "empty_quantity",
                    "Quantity produced is empty or marked with a dash",
                    field="quantity_produced",
                    severity="error",
                )
            )

    shift_n = _norm_shift(d.get("shift"))
    if not _empty(d.get("shift")) and shift_n and shift_n not in {"I", "II", "III"}:
        issues.append(
            ValidationIssue(
                "invalid_shift",
                f"Shift must be I, II, III (or 1–3). Got: {d.get('shift')}",
                field="shift",
                severity="error",
            )
        )
    elif shift_n and shift_n in {"I", "II", "III"}:
        d["shift"] = shift_n

    emp = d.get("employee_no")
    if not _empty(emp):
        es = str(emp).strip().upper().replace(" ", "")
        if not re.match(r"^BT\d{4}$", es):
            issues.append(
                ValidationIssue(
                    "invalid_employee",
                    "Employee number should match BT####",
                    field="employee_no",
                    severity="error",
                )
            )
        else:
            d["employee_no"] = es

    op = d.get("operation_code")
    if not _empty(op):
        os = re.sub(r"\D", "", str(op))
        if len(os) < 5:
            issues.append(
                ValidationIssue(
                    "invalid_operation_code",
                    "Operation code looks too short (expected ~6 digits)",
                    field="operation_code",
                    severity="error",
                )
            )
        elif len(os) != 6:
            issues.append(
                ValidationIssue(
                    "invalid_operation_code",
                    f"Operation code has {len(os)} digits (expected 6)",
                    field="operation_code",
                    severity="warning",
                )
            )
        else:
            d["operation_code"] = os

    if not _empty(d.get("machine_no")):
        mn = _norm_machine(str(d.get("machine_no")))
        d["machine_no"] = mn
        if not re.match(r"^MC-\d{3}$", mn):
            issues.append(
                ValidationIssue(
                    "invalid_machine",
                    "Machine number should look like MC-### (3 digits)",
                    field="machine_no",
                    severity="warning",
                )
            )

    wo = d.get("work_order_no")
    if not _empty(wo):
        wos = re.sub(r"\D", "", str(wo))
        if len(wos) < 6:
            issues.append(
                ValidationIssue(
                    "invalid_work_order",
                    "Work order number looks too short (expected at least 6 digits)",
                    field="work_order_no",
                    severity="warning",
                )
            )
        else:
            d["work_order_no"] = wos

    qty = d.get("quantity_produced")
    if not _empty(qty):
        try:
            qi = int(float(str(qty).replace(",", "")))
            if qi < 0:
                issues.append(
                    ValidationIssue(
                        "suspicious_quantity",
                        "Quantity should not be negative",
                        field="quantity_produced",
                        severity="error",
                    )
                )
            d["quantity_produced"] = qi
        except ValueError:
            issues.append(
                ValidationIssue(
                    "invalid_quantity",
                    "Quantity produced must be a whole number",
                    field="quantity_produced",
                    severity="error",
                )
            )

    tt = d.get("time_taken_hours")
    if not _empty(tt):
        try:
            tf = float(str(tt).replace(",", ""))
            if tf <= 0:
                issues.append(
                    ValidationIssue(
                        "invalid_time",
                        "Time taken must be positive",
                        field="time_taken_hours",
                        severity="error",
                    )
                )
            elif tf > 24:
                issues.append(
                    ValidationIssue(
                        "suspicious_time",
                        "Time taken exceeds 24 hours — please verify",
                        field="time_taken_hours",
                        severity="warning",
                    )
                )
            elif tf > 12:
                issues.append(
                    ValidationIssue(
                        "long_shift",
                        "Time taken is greater than 12 hours",
                        field="time_taken_hours",
                        severity="warning",
                    )
                )
            d["time_taken_hours"] = round(tf, 2)
        except ValueError:
            issues.append(
                ValidationIssue(
                    "invalid_time_format",
                    "Time taken must be a decimal number (hours)",
                    field="time_taken_hours",
                    severity="error",
                )
            )

    non_null_wos = [w for w in sibling_work_orders if w]
    if row_work_order and non_null_wos.count(row_work_order) > 1:
        issues.append(
            ValidationIssue(
                "duplicate_work_order",
                f"Work order {row_work_order} appears on multiple rows in this upload",
                field="work_order_no",
                severity="warning",
            )
        )

    issue_dicts = [
        {"code": i.code, "message": i.message, "field": i.field, "severity": i.severity} for i in issues
    ]
    return d, issue_dicts, low


def validate_document_records(
    rows: list[dict[str, Any]], confidences: list[dict[str, float]]
) -> list[tuple[dict[str, Any], list[dict[str, Any]], list[str]]]:
    work_orders: list[str | None] = []
    for r in rows:
        wo = r.get("work_order_no")
        if wo is None or _empty(wo):
            work_orders.append(None)
        else:
            work_orders.append(re.sub(r"\D", "", str(wo)))

    if len(confidences) < len(rows):
        confidences = [*confidences, *([{}] * (len(rows) - len(confidences)))]

    out: list[tuple[dict[str, Any], list[dict[str, Any]], list[str]]] = []
    for idx, (r, conf) in enumerate(zip(rows, confidences, strict=False)):
        wo = work_orders[idx]
        normalized, issues, low = validate_row(
            r, conf, sibling_work_orders=work_orders, row_work_order=wo
        )
        out.append((normalized, issues, low))
    return out


def serialize_validation(issues: list[dict[str, Any]]) -> str:
    return json.dumps(issues)
