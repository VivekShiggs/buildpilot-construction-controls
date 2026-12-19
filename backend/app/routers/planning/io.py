from __future__ import annotations

import io as _io
import re
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

from fastapi import Depends, File, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...database import get_db
from ...deps import CompanyContext, require_permission
from ...models import (
    PlanActivity,
    PlanBaseline,
    PlanCalendar,
    PlanDelayEvent,
    PlanProgressEntry,
    PlanProgressUpdate,
    PlanRelationship,
    PlanResource,
    PlanResourceAssignment,
    PlanWbsNode,
    Project,
)
from ...services.csvutil import csv_response
from ...services.planning import analysis, controls
from ...services.planning.core import (
    activity_dicts,
    calendar_specs,
    ensure_setup,
    schedule_project,
    serialize_relationship,
)
from ...services.scheduling import ActivityInput, RelationshipInput, SchedulingError, run_cpm
from . import router
from ._helpers import audit_record, project_or_404_ctx


# =========================================================================== #
# File builders (stdlib only)
# =========================================================================== #
def _clean_zip_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name) or "report"


def xlsx_response(filename: str, headers: Sequence, rows: Iterable[Sequence], sheet_name: str = "Report") -> Response:
    def cell_value(value):
        if value is None:
            return ("", False)
        if isinstance(value, bool):
            return ("Yes" if value else "No", False)
        if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
            return (str(value), True)
        if isinstance(value, (date, datetime)):
            return (value.isoformat(), False)
        text = str(value)
        if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
            text = "'" + text
        return (text, False)

    def col_letter(idx: int) -> str:
        letters = ""
        n = idx + 1
        while n > 0:
            n, rem = divmod(n - 1, 26)
            letters = chr(65 + rem) + letters
        return letters

    def xml_text(text: str) -> str:
        cleaned = "".join(ch for ch in text if ch in "\t\n\r" or ord(ch) >= 32)
        return xml_escape(cleaned)

    all_rows = [list(headers)] + [list(r) for r in rows]
    max_cols = max([len(h) for h in [list(headers)] + [list(r) for r in rows]] or [1])
    widths = [10] * max_cols
    for row in all_rows:
        for i, val in enumerate(row):
            if i >= max_cols:
                break
            text = "" if val is None else str(val)
            widths[i] = min(48, max(widths[i], min(len(text) + 2, 48)))

    xml_rows = []
    for r_idx, row in enumerate(all_rows, start=1):
        style = ' s="1"' if r_idx == 1 else ""
        cells = []
        for c_idx, val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            text, is_number = cell_value(val)
            if is_number and text not in ("", "None"):
                cells.append(f'<c r="{ref}"{style}><v>{text}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}"{style} t="inlineStr"><is><t xml:space="preserve">{xml_text(text)}</t></is></c>'
                )
        xml_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    cols_xml = "".join(
        f'<col min="{i + 1}" max="{i + 1}" width="{widths[i]}" customWidth="1"/>'
        for i in range(max_cols)
    )
    safe_sheet = re.sub(r"[\[\]:*?/\\]", "", sheet_name)[:31] or "Report"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<cols>{cols_xml}</cols>'
        f'<sheetData>{"".join(xml_rows)}</sheetData></worksheet>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(safe_sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>'
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="10"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF122C44"/><bgColor indexed="64"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )
    buffer = _io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/styles.xml", styles)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    safe = _clean_zip_name(filename)
    if not safe.lower().endswith(".xlsx"):
        safe += ".xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


def _pdf_escape(text: str) -> str:
    cleaned = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(text or ""))
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _truncate(text: str, max_chars: int) -> str:
    value = str(text or "")
    return value if len(value) <= max_chars else value[: max(1, max_chars - 1)] + "…"


def pdf_response(filename: str, title: str, headers: Sequence, rows: Iterable[Sequence], subtitle: str = "") -> Response:
    page_w, page_h = 842.0, 595.0
    margin = 26.0
    usable_w = page_w - 2 * margin
    clean_headers = [str(h) for h in headers]
    clean_rows = [[("" if v is None else str(v)) for v in row] for row in rows]
    ncols = max(1, len(clean_headers))
    col_w = usable_w / ncols
    font_size = 7.0 if ncols <= 8 else 6.2 if ncols <= 12 else 5.4
    max_chars = max(4, int(col_w / (font_size * 0.50)) - 1)
    line_h = font_size + 5.2
    rows_per_page = max(10, int((page_h - margin * 2 - 58) / line_h))

    pages: List[List[str]] = []
    header_rows = [[_truncate(h, max_chars) for h in clean_headers]]
    row_chunks = [clean_rows[i : i + rows_per_page - 1] for i in range(0, len(clean_rows), rows_per_page - 1)] or [[]]
    for chunk in row_chunks:
        cmds: List[str] = []
        # Header band
        cmds.append("0.071 0.173 0.267 rg")
        cmds.append(f"{margin:.1f} {page_h - margin - 30:.1f} {usable_w:.1f} 30 re f")
        cmds.append("1 1 1 rg")
        cmds.append(f"BT /F2 15 Tf 1 0 0 1 {margin + 8:.1f} {page_h - margin - 20:.1f} Tm ({_pdf_escape(title)}) Tj ET")
        cmds.append("0.42 0.50 0.57 rg")
        sub = subtitle or f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
        cmds.append(f"BT /F1 7 Tf 1 0 0 1 {margin + 8:.1f} {page_h - margin - 40:.1f} Tm ({_pdf_escape(sub)}) Tj ET")
        y = page_h - margin - 46
        # Column header
        cmds.append("0.93 0.95 0.97 rg")
        cmds.append(f"{margin:.1f} {y - line_h + 2:.1f} {usable_w:.1f} {line_h + 1:.1f} re f")
        cmds.append("0.07 0.13 0.20 rg")
        x = margin + 3
        y_text = y - font_size + 1
        for h in header_rows[0]:
            cmds.append(f"BT /F2 {font_size:.1f} Tf 1 0 0 1 {x:.1f} {y_text:.1f} Tm ({_pdf_escape(h)}) Tj ET")
            x += col_w
        y -= line_h + 2
        cmds.append("0.80 0.84 0.88 RG 0.5 w")
        cmds.append(f"{margin:.1f} {y + 4:.1f} m {margin + usable_w:.1f} {y + 4:.1f} l S")
        for row in chunk:
            if y < margin + 16:
                break
            cmds.append("0.07 0.13 0.20 rg")
            x = margin + 3
            for idx in range(ncols):
                val = row[idx] if idx < len(row) else ""
                cmds.append(
                    f"BT /F1 {font_size:.1f} Tf 1 0 0 1 {x:.1f} {y - font_size + 1:.1f} Tm ({_pdf_escape(_truncate(val, max_chars))}) Tj ET"
                )
                x += col_w
            y -= line_h
        cmds.append("0.42 0.50 0.57 rg")
        cmds.append(f"BT /F1 6.5 Tf 1 0 0 1 {margin:.1f} 12 Tm (BuildPilot - Construction Controls | Planning & Scheduling) Tj ET")
        cmds.append(f"BT /F1 6.5 Tf 1 0 0 1 {page_w - margin - 50:.1f} 12 Tm (Page {len(pages) + 1}) Tj ET")
        pages.append(cmds)

    objects: List[bytes] = []
    # obj 1 catalog, 2 pages, 3 font, 4 font bold
    page_obj_nums = [5 + i * 2 for i in range(len(pages))]
    kids = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    for i, cmds in enumerate(pages):
        content_obj_num = page_obj_nums[i] + 1
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_obj_num} 0 R >>"
        )
        objects.append(page_dict.encode())
        stream = "\n".join(cmds).encode("latin-1", "replace")
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode())
        out.extend(body)
        out.extend(b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    safe = _clean_zip_name(filename)
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    return Response(
        content=bytes(out),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


def _report_response(filename_base: str, title: str, headers: Sequence, rows: List[Sequence], fmt: str, subtitle: str = "") -> Response:
    if fmt == "csv":
        return csv_response(f"{filename_base}.csv", headers, rows)
    if fmt == "xlsx":
        return xlsx_response(f"{filename_base}.xlsx", headers, rows, sheet_name=title)
    if fmt == "pdf":
        return pdf_response(f"{filename_base}.pdf", title, headers, rows, subtitle=subtitle)
    raise HTTPException(status_code=400, detail="Unsupported format. Use csv, xlsx or pdf.")


# =========================================================================== #
# Reports
# =========================================================================== #
REPORT_CATALOG = [
    {"key": "master-schedule", "name": "Master Project Schedule", "description": "Full activity schedule with logic dates, float, progress and baseline dates."},
    {"key": "critical-path", "name": "Critical Path Report", "description": "Critical and near-critical activities with float and driving logic."},
    {"key": "baseline-comparison", "name": "Baseline Comparison", "description": "Baseline vs current dates, durations and variances for every activity."},
    {"key": "resources", "name": "Resource & Manpower Plan", "description": "Resource assignments with units per day, total units and planned cost."},
    {"key": "progress", "name": "Progress Report", "description": "Planned versus actual progress, remaining duration and status."},
    {"key": "lookahead-2", "name": "Two-Week Lookahead", "description": "Work scheduled in the next two weeks from the data date."},
    {"key": "cost-evm", "name": "Cost & Earned Value Report", "description": "Activity cost loading with PV, EV, AC, SPI, CPI and forecast."},
    {"key": "delay", "name": "Delay, EOT & TIA Register", "description": "Delay events, EOT tracking, cost impact and time impact analysis."},
]


@router.get("/reports/catalog")
def reports_catalog(ctx: CompanyContext = Depends(require_permission("planning.read"))):
    return {"items": REPORT_CATALOG}


def _build_report(db: Session, ctx, project: Project, key: str) -> Tuple[str, List[str], List[list], str]:
    settings, _ = ensure_setup(db, ctx.company.id, project)
    currency = project.currency or "USD"
    acts = db.scalars(
        select(PlanActivity)
        .where(PlanActivity.company_id == ctx.company.id, PlanActivity.project_id == project.id)
        .order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())
    ).all()
    act_map = {a.id: a for a in acts}
    wbs_map = {
        n.id: n
        for n in db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project.id)).all()
    }
    rels = db.scalars(select(PlanRelationship).where(PlanRelationship.project_id == project.id)).all()
    preds_by_succ: Dict[str, List[str]] = {}
    for r in rels:
        if not r.is_driving:
            continue
        pred = act_map.get(r.predecessor_id)
        if pred:
            lag = f"{r.lag_days:+d}" if r.lag_days else ""
            preds_by_succ.setdefault(r.successor_id, []).append(f"{pred.code} {r.rel_type}{lag}")
    subtitle = f"{project.code} - {project.name} | Data date {settings.data_date or date.today()} | Currency {currency}"
    primary = controls.primary_baseline(db, ctx.company.id, project.id)
    baseline_map = {r.source_activity_id: r for r in controls.snapshot_baseline(db, primary)} if primary else {}

    if key == "master-schedule":
        headers = ["WBS", "Activity ID", "Activity Name", "Type", "Duration (d)", "Start", "Finish", "Late Finish", "Total Float", "Free Float", "Critical", "% Complete", "Status", "Baseline Start", "Baseline Finish"]
        rows = []
        for a in acts:
            base = baseline_map.get(a.id)
            rows.append([
                wbs_map[a.wbs_id].code if a.wbs_id in wbs_map else "",
                a.code, a.name, a.activity_type, a.duration_days,
                a.early_start, a.early_finish, a.late_finish, a.total_float, a.free_float,
                "Yes" if a.is_critical else "No", a.percent_complete, a.status,
                base.start_date if base else "", base.finish_date if base else "",
            ])
        return "master-schedule", headers, rows, subtitle

    if key == "critical-path":
        headers = ["Activity ID", "Activity Name", "WBS", "Status", "Duration (d)", "Early Start", "Early Finish", "Total Float", "Free Float", "Criticality", "Driving Predecessors", "% Complete"]
        rows = []
        for a in sorted(acts, key=lambda x: (x.early_start or date.max, x.code)):
            if not (a.is_critical or a.is_near_critical):
                continue
            rows.append([
                a.code, a.name, wbs_map[a.wbs_id].code if a.wbs_id in wbs_map else "",
                a.status, a.duration_days, a.early_start, a.early_finish, a.total_float, a.free_float,
                "Critical" if a.is_critical else "Near-critical",
                ", ".join(preds_by_succ.get(a.id, [])), a.percent_complete,
            ])
        return "critical-path", headers, rows, subtitle

    if key == "baseline-comparison":
        headers = ["Activity ID", "Activity Name", "Status", "Baseline Start", "Baseline Finish", "Current Start", "Current Finish", "Start Var (d)", "Finish Var (d)", "Duration Var (d)", "Float Var (d)", "Cost Var", "Change"]
        rows = []
        if primary:
            comparison = controls.compare_baseline(db, ctx.company.id, project, primary)
            for row in comparison["rows"]:
                current = act_map.get(row["source_activity_id"])
                rows.append([
                    row["code"], row["name"], current.status if current else "removed",
                    row["baseline_start"], row["baseline_finish"],
                    row["current_start"], row["current_finish"], row["start_variance_days"],
                    row["finish_variance_days"], row["duration_variance_days"], row["float_variance_days"],
                    row["cost_variance"], row["status"],
                ])
            subtitle += f" | Baseline: {primary.name} | Project finish variance: {comparison['summary']['project_finish_variance_days']} d"
        else:
            subtitle += " | No approved baseline"
        return "baseline-comparison", headers, rows, subtitle

    if key == "resources":
        headers = ["Resource", "Type", "Unit", "Activity ID", "Activity Name", "Start", "Finish", "Units/Day", "Total Units", "Rate", "Planned Cost"]
        rows = []
        assignments = db.scalars(select(PlanResourceAssignment).where(PlanResourceAssignment.project_id == project.id)).all()
        res_map = {r.id: r for r in db.scalars(select(PlanResource).where(PlanResource.project_id == project.id)).all()}
        for asg in assignments:
            act = act_map.get(asg.activity_id)
            res = res_map.get(asg.resource_id)
            if not act or not res:
                continue
            dur = max(int(act.duration_days or 0), 1) if act.activity_type != "milestone" else 0
            total_units = float(asg.units_per_day or 0) * dur
            rows.append([
                res.name, res.resource_type, res.unit, act.code, act.name, act.early_start, act.early_finish,
                asg.units_per_day, round(total_units, 2), float(res.standard_rate or 0),
                round(total_units * float(res.standard_rate or 0), 2),
            ])
        return "resources", headers, rows, subtitle

    if key == "progress":
        headers = ["Activity ID", "Activity Name", "WBS", "Status", "Duration (d)", "Remaining (d)", "Early Start", "Early Finish", "Planned %", "Actual %", "Variance %", "Actual Start", "Actual Finish", "Total Float"]
        rows = []
        # planned % at data date based on scheduled dates roughly
        dd = settings.data_date or date.today()
        for a in acts:
            planned_pct = 100.0 if a.early_finish and a.early_finish <= dd else 0.0
            if a.early_start and a.early_finish and a.early_start <= dd < a.early_finish and a.status != "not_started":
                planned_pct = 50.0
            actual_pct = float(a.percent_complete or 0)
            rows.append([
                a.code, a.name, wbs_map[a.wbs_id].code if a.wbs_id in wbs_map else "", a.status,
                a.duration_days, a.remaining_duration, a.early_start, a.early_finish,
                planned_pct, actual_pct, round(actual_pct - planned_pct, 1),
                a.actual_start, a.actual_finish, a.total_float,
            ])
        return "progress", headers, rows, subtitle

    if key == "lookahead-2":
        weeks = 2
        data = controls.lookahead(db, ctx.company.id, project.id, weeks=weeks)
        headers = ["Activity ID", "Activity Name", "Status", "Start", "Finish", "Duration (d)", "Remaining (d)", "Total Float", "Critical", "% Complete", "Resources"]
        rows = []
        for r in data["rows"]:
            res_text = ", ".join(
                f"{x['resource_name']} ({x['units_per_day']:g}/day)" for x in r.get("resources", [])
            )
            rows.append([
                r["code"], r["name"], r["status"], r["early_start"], r["early_finish"],
                r["duration_days"], r["remaining_duration"], r["total_float"],
                "Yes" if r["is_critical"] else "No", r["percent_complete"], res_text,
            ])
        return "lookahead-2", headers, rows, subtitle + f" | Lookahead {data['from_date']} to {data['to_date']}"

    if key == "cost-evm":
        evm = controls.evm_data(db, ctx.company.id, project, include_series=False)
        headers = ["Code", "Activity / Metric", "Budget", "PV", "EV", "AC", "SPI", "CPI", "% Complete"]
        rows = []
        for row in evm["activities"]:
            rows.append([
                row["code"], row["name"], row["budget"], row["planned_value"], row["earned_value"],
                row["actual_cost"], row["spi"] or "", row["cpi"] or "", row["percent_complete"],
            ])
        rows.append(["TOTAL", "Project totals", evm["bac"], evm["pv"], evm["ev"], evm["ac"], evm["spi"], evm["cpi"], evm["percent_complete"]])
        rows.append(["EAC", "Estimate at completion", evm["eac"], "", "ETC", evm["etc"], "VAC", evm["vac"], "TCPI"])
        rows.append(["FORECAST", f"TCPI {evm['tcpi']}", "", "", "", "", "", "", ""])
        return "cost-evm", headers, rows, subtitle

    if key == "delay":
        headers = ["Ref", "Title", "Event Date", "Type", "Responsible", "Status", "Days Claimed", "TIA Delay (d)", "Impacted Finish", "EOT Requested", "EOT Granted", "EOT Status", "Cost Impact"]
        rows = []
        events = db.scalars(select(PlanDelayEvent).where(PlanDelayEvent.project_id == project.id).order_by(PlanDelayEvent.event_date.asc())).all()
        for e in events:
            result = e.analysis_result or {}
            rows.append([
                e.ref_number, e.title, e.event_date, e.event_type, e.responsible_party, e.status,
                e.days_claimed, result.get("delay_days", ""), result.get("impacted_project_finish", ""),
                e.eot_requested, e.eot_granted, e.eot_status, float(e.cost_impact or 0),
            ])
        return "delay", headers, rows, subtitle

    raise HTTPException(status_code=404, detail="Report not found")


@router.get("/projects/{project_id}/reports/{report_key}")
def export_report(
    project_id: str,
    report_key: str,
    format: str = Query(default="csv", pattern="^(csv|xlsx|pdf)$"),
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    if report_key not in {r["key"] for r in REPORT_CATALOG}:
        raise HTTPException(status_code=404, detail="Report not found")
    _key, headers, rows, subtitle = _build_report(db, ctx, project, report_key)
    title = next(r["name"] for r in REPORT_CATALOG if r["key"] == report_key)
    return _report_response(f"{project.code}_{report_key}", title, headers, rows, format, subtitle=subtitle)


# =========================================================================== #
# P6 XER export/import (supported subset)
# =========================================================================== #
def _xer_date(value) -> str:
    if value is None:
        return ""
    return f"{value} 08:00"


_CONSTRAINT_TO_XER = {
    "SNET": "CS_SNET", "SNLT": "CS_SNLT", "FNET": "CS_FNET", "FNLT": "CS_FNLT",
    "MSO": "CS_MSO", "MFO": "CS_MFO", "ALAP": "CS_ALAP",
}
_XER_TO_CONSTRAINT = {v: k for k, v in _CONSTRAINT_TO_XER.items()}
_REL_TO_XER = {"FS": "PR_FS", "SS": "PR_SS", "FF": "PR_FF", "SF": "PR_SF"}
_XER_TO_REL = {v: k for k, v in _REL_TO_XER.items()}


def _xer_table(name: str, fields: List[str], rows: List[List]) -> List[str]:
    lines = [f"%T\t{name}", "%F\t" + "\t".join(fields)]
    for row in rows:
        lines.append("%R\t" + "\t".join("" if v is None else str(v).replace("\t", " ").replace("\n", " ") for v in row))
    return lines


def build_xer(db: Session, ctx, project: Project) -> str:
    settings, _ = ensure_setup(db, ctx.company.id, project)
    calendars = db.scalars(
        select(PlanCalendar).where(PlanCalendar.project_id == project.id)
    ).all()
    wbs_nodes = db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project.id).order_by(PlanWbsNode.code.asc())).all()
    acts = db.scalars(select(PlanActivity).where(PlanActivity.project_id == project.id).order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())).all()
    rels = db.scalars(select(PlanRelationship).where(PlanRelationship.project_id == project.id)).all()
    act_idx = {a.id: str(i + 1) for i, a in enumerate(acts)}
    wbs_idx = {w.id: str(i + 1) for i, w in enumerate(wbs_nodes)}
    default_cal = calendars[0].id if calendars else ""
    lines = [
        "ERMHDR\t19.12\t" + date.today().isoformat() + "\tBuildPilot\tBuildPilot\tBuildPilot\tUSD\tBuildPilot\tBuildPilot\tBuildPilot\tBuildPilot",
        "%T\tPROJECT",
        "%F\tproj_id\tproj_short_name\tproj_name\tplan_start_date\tplan_end_date\tlast_recalc_date",
        f"%R\t1\t{project.code}\t{project.name}\t{_xer_date(settings.schedule_start)}\t{_xer_date(settings.must_finish_date)}\t{_xer_date(settings.data_date)}",
    ]
    lines += _xer_table(
        "CALENDAR",
        ["clndr_id", "clndr_name", "default_flag", "clndr_data"],
        [[c.id, c.name, "Y" if c.is_default else "N", ",".join(str(d) for d in (c.workweek or []))] for c in calendars],
    )
    lines += _xer_table(
        "PROJWBS",
        ["wbs_id", "proj_id", "wbs_short_name", "wbs_name", "parent_wbs_id", "seq_num"],
        [[wbs_idx[w.id], "1", w.code, w.name, wbs_idx.get(w.parent_id or "", ""), w.sort_order] for w in wbs_nodes],
    )
    task_rows = []
    for a in acts:
        task_type = "TT_Mile" if a.activity_type == "milestone" else "TT_Task"
        status_code = {"completed": "TK_Complete", "in_progress": "TK_Active"}.get(a.status, "TK_NotStart")
        task_rows.append([
            act_idx[a.id], "1", wbs_idx.get(a.wbs_id or "", ""), a.code, a.name, task_type,
            a.duration_days, a.duration_days * 8,
            _xer_date(a.early_start), _xer_date(a.early_finish),
            _xer_date(a.late_start), _xer_date(a.late_finish),
            _xer_date(a.actual_start), _xer_date(a.actual_finish),
            a.total_float if a.total_float is not None else "",
            status_code, a.percent_complete, a.remaining_duration if a.remaining_duration is not None else a.duration_days,
            _CONSTRAINT_TO_XER.get(a.constraint_type or "", ""), _xer_date(a.constraint_date),
            a.calendar_id or default_cal, "Y" if a.is_critical else "N",
        ])
    lines += _xer_table(
        "TASK",
        [
            "task_id", "proj_id", "wbs_id", "task_code", "task_name", "task_type",
            "duration", "target_drtn_hr_cnt", "early_start_date", "early_end_date",
            "late_start_date", "late_end_date", "act_start_date", "act_end_date",
            "total_float_cnt", "status_code", "phys_complete_pct", "remain_drtn_hr_cnt",
            "cstr_type", "cstr_date", "clndr_id", "critical_flag",
        ],
        task_rows,
    )
    pred_rows = []
    for i, r in enumerate(rels):
        pred_rows.append([
            str(i + 1), act_idx.get(r.successor_id, ""), act_idx.get(r.predecessor_id, ""),
            "1", "1", _REL_TO_XER.get(r.rel_type, "PR_FS"), r.lag_days * 8,
        ])
    lines += _xer_table(
        "TASKPRED",
        ["task_pred_id", "task_id", "pred_task_id", "proj_id", "pred_proj_id", "pred_type", "lag_hr_cnt"],
        pred_rows,
    )
    lines.append("%E")
    return "\r\n".join(lines) + "\r\n"


def parse_xer(content: bytes) -> Dict[str, List[Dict[str, str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("latin-1", "replace")
    tables: Dict[str, List[Dict[str, str]]] = {}
    current_table = None
    fields: List[str] = []
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line:
            continue
        parts = line.split("\t")
        tag = parts[0]
        if tag == "%T":
            current_table = parts[1] if len(parts) > 1 else None
            fields = []
            if current_table:
                tables.setdefault(current_table, [])
        elif tag == "%F":
            fields = parts[1:]
        elif tag == "%R" and current_table and fields:
            values = parts[1:]
            row = {fields[i]: (values[i] if i < len(values) else "") for i in range(len(fields))}
            tables[current_table].append(row)
        elif tag == "%E":
            break
    return tables


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    text = str(value).strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _to_int(value, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(round(float(value)))
    except (TypeError, ValueError):
        return default


def _to_float(value, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _clear_planning_programme(db: Session, project_id: str) -> None:
    from ...models import (
        PlanActivityCodeAssignment,
        PlanCostAllocation,
        PlanDelayEventActivity,
        PlanProgressEntry,
    )

    acts = db.scalars(select(PlanActivity).where(PlanActivity.project_id == project_id)).all()
    for act in acts:
        for model in (PlanActivityCodeAssignment, PlanCostAllocation, PlanProgressEntry, PlanDelayEventActivity, PlanResourceAssignment):
            for row in db.scalars(select(model).where(model.activity_id == act.id)).all():
                db.delete(row)
    for rel in db.scalars(select(PlanRelationship).where(PlanRelationship.project_id == project_id)).all():
        db.delete(rel)
    # Break the WBS self-reference first so nodes can be deleted in any order
    # without relying on the database self-referential ON DELETE CASCADE.
    nodes = db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project_id)).all()
    for node in nodes:
        node.parent_id = None
    db.flush()
    for node in nodes:
        db.delete(node)
    db.flush()
    for act in acts:
        db.delete(act)
    db.flush()


def _import_rows(
    db: Session,
    ctx,
    project: Project,
    settings,
    wbs_rows: List[dict],
    task_rows: List[dict],
    pred_rows: List[dict],
    replace: bool,
) -> dict:
    if replace:
        _clear_planning_programme(db, project.id)
    # WBS map: external id -> PlanWbsNode
    existing_nodes = {
        n.code: n for n in db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project.id)).all()
    }
    ext_wbs_to_node: Dict[str, PlanWbsNode] = {}
    wbs_created = 0
    # create parents first via pass order
    pending = list(wbs_rows)
    for _ in range(len(pending) + 1):
        progressed = False
        for row in list(pending):
            ext_id = row.get("_id") or row.get("wbs_id") or row.get("wbs_short_name") or row.get("name") or ""
            ext_parent = row.get("_parent") or row.get("parent_wbs_id") or ""
            if ext_parent and ext_parent not in ext_wbs_to_node:
                # maybe parent is an existing ext id from previous pass; try later if it exists in pending
                if any((r.get("_id") or r.get("wbs_id")) == ext_parent for r in pending if r is not row):
                    continue
            code = (row.get("code") or row.get("wbs_short_name") or "").strip()
            name = (row.get("name") or row.get("wbs_name") or code or "Work package").strip()
            parent = ext_wbs_to_node.get(ext_parent) if ext_parent else None
            if not code:
                code = f"W{len(existing_nodes) + 1}"
            node = existing_nodes.get(code)
            if node is None:
                node = PlanWbsNode(
                    company_id=ctx.company.id, project_id=project.id,
                    parent_id=parent.id if parent else None, code=code, name=name,
                    description="", sort_order=wbs_created + 1,
                )
                db.add(node)
                db.flush()
                existing_nodes[code] = node
                wbs_created += 1
            ext_wbs_to_node[ext_id] = node
            pending.remove(row)
            progressed = True
        if not pending or not progressed:
            break
    default_cal = settings.default_calendar_id
    existing_act_codes = set(
        db.scalars(select(PlanActivity.code).where(PlanActivity.project_id == project.id)).all()
    )
    ext_task_to_act: Dict[str, PlanActivity] = {}
    skipped = []
    imported = 0
    min_start: Optional[date] = None
    for row in task_rows:
        code = (row.get("code") or row.get("task_code") or "").strip()
        name = (row.get("name") or row.get("task_name") or code or "Activity").strip()
        if not code:
            code = f"A{len(existing_act_codes) + 1:04d}"
        if code in existing_act_codes:
            skipped.append(code)
        base_code = code
        suffix = 1
        while code in existing_act_codes:
            suffix += 1
            code = f"{base_code}-{suffix}"
        ext_id = row.get("_id") or row.get("task_id") or row.get("uid") or code
        act_type = row.get("activity_type") or ("milestone" if str(row.get("task_type", "")).upper().startswith("TT_MILE") or str(row.get("milestone", "")).lower() in ("1", "true") else "task")
        duration = row.get("duration_days")
        if duration is None:
            if row.get("target_drtn_hr_cnt") not in (None, ""):
                duration = _to_int(_to_float(row.get("target_drtn_hr_cnt")) / 8.0)
            elif row.get("duration_hours") not in (None, ""):
                duration = _to_int(_to_float(row.get("duration_hours")) / 8.0)
            else:
                duration = _to_int(row.get("duration"), 1)
        duration = max(0, int(duration))
        if act_type == "milestone":
            duration = 0
        constraint_type = row.get("constraint_type") or _XER_TO_CONSTRAINT.get(row.get("cstr_type", ""), None)
        constraint_date = row.get("constraint_date") or _parse_date(row.get("cstr_date"))
        if constraint_type == "ALAP":
            constraint_date = constraint_date or None
        elif constraint_type and not constraint_date:
            constraint_type = None
        status = row.get("status")
        pct = _to_float(row.get("percent_complete"), _to_float(row.get("phys_complete_pct"), 0.0))
        if not status:
            if str(row.get("status_code", "")).upper().endswith("COMPLETE") or pct >= 100:
                status = "completed"
                pct = 100.0
            elif str(row.get("status_code", "")).upper().endswith("ACTIVE") or pct > 0:
                status = "in_progress"
            else:
                status = "not_started"
        actual_start = _parse_date(row.get("actual_start")) or _parse_date(row.get("act_start_date"))
        actual_finish = _parse_date(row.get("actual_finish")) or _parse_date(row.get("act_end_date"))
        wbs_ext = row.get("_wbs") or row.get("wbs_id") or ""
        wbs_node = ext_wbs_to_node.get(wbs_ext)
        remaining = row.get("remaining_duration")
        if remaining is None:
            if row.get("remain_drtn_hr_cnt") not in (None, ""):
                remaining = _to_int(_to_float(row.get("remain_drtn_hr_cnt")) / 8.0)
            else:
                remaining = max(0, int(round(duration * (1 - pct / 100.0))))
        act = PlanActivity(
            company_id=ctx.company.id, project_id=project.id,
            wbs_id=wbs_node.id if wbs_node else None, calendar_id=default_cal,
            code=code, name=name, activity_type=act_type, duration_days=duration,
            status=status, percent_complete=pct,
            actual_start=actual_start if status != "not_started" else None,
            actual_finish=actual_finish if status == "completed" else None,
            remaining_duration=int(remaining) if status != "completed" else 0,
            constraint_type=constraint_type, constraint_date=constraint_date,
            sort_order=imported * 10, created_by=ctx.user.id,
        )
        db.add(act)
        db.flush()
        ext_task_to_act[ext_id] = act
        existing_act_codes.add(code)
        imported += 1
        for dkey in ("start", "early_start", "target_start_date"):
            d = _parse_date(row.get(dkey))
            if d and (min_start is None or d < min_start):
                min_start = d
    existing_pairs = set(
        db.execute(
            select(PlanRelationship.predecessor_id, PlanRelationship.successor_id).where(
                PlanRelationship.project_id == project.id
            )
        ).all()
    )
    rel_imported = 0
    for row in pred_rows:
        succ = ext_task_to_act.get(row.get("_successor") or row.get("task_id") or "")
        pred = ext_task_to_act.get(row.get("_predecessor") or row.get("pred_task_id") or row.get("predecessor_uid") or "")
        if not succ or not pred or succ.id == pred.id or (pred.id, succ.id) in existing_pairs:
            continue
        rel_type = row.get("rel_type") or _XER_TO_REL.get(row.get("pred_type", ""), None)
        if rel_type is None and row.get("type") is not None:
            rel_type = {1: "FS", 0: "FF", 2: "SF", 3: "SS"}.get(_to_int(row.get("type")), "FS")
        rel_type = rel_type or "FS"
        if row.get("lag_days") is not None:
            lag = _to_int(row.get("lag_days"))
        elif row.get("lag_hr_cnt") not in (None, ""):
            lag = _to_int(_to_float(row.get("lag_hr_cnt")) / 8.0)
        else:
            lag = _to_int(_to_float(row.get("link_lag")) / 4800.0)
        rel = PlanRelationship(
            company_id=ctx.company.id, project_id=project.id,
            predecessor_id=pred.id, successor_id=succ.id, rel_type=rel_type, lag_days=lag,
        )
        db.add(rel)
        existing_pairs.add((pred.id, succ.id))
        rel_imported += 1
    if min_start and (replace or not db.scalars(select(PlanActivity).where(PlanActivity.project_id == project.id, PlanActivity.id.notin_([a.id for a in ext_task_to_act.values()]))).first()):
        settings.schedule_start = min_start
        if settings.data_date is None or (not replace and settings.data_date < min_start):
            settings.data_date = min_start
    db.flush()
    return {"activities": imported, "relationships": rel_imported, "wbs_nodes": wbs_created, "skipped_codes": skipped}


def _import_xer_rows(tables: Dict[str, List[Dict[str, str]]]) -> Tuple[List[dict], List[dict], List[dict]]:
    wbs_rows = []
    for row in tables.get("PROJWBS", []):
        wbs_rows.append({
            "_id": row.get("wbs_id", ""),
            "_parent": row.get("parent_wbs_id", ""),
            "code": row.get("wbs_short_name", ""),
            "name": row.get("wbs_name", ""),
        })
    task_rows = []
    task_id_to_ext = {}
    for row in tables.get("TASK", []):
        ext = row.get("task_id") or row.get("task_code") or ""
        task_id_to_ext[ext] = ext
        task_rows.append({
            "_id": ext,
            "_wbs": row.get("wbs_id", ""),
            "code": row.get("task_code", ""),
            "name": row.get("task_name", ""),
            "task_type": row.get("task_type", ""),
            "duration_days": row.get("duration") if row.get("duration") not in (None, "") else None,
            "target_drtn_hr_cnt": row.get("target_drtn_hr_cnt"),
            "status_code": row.get("status_code", ""),
            "phys_complete_pct": row.get("phys_complete_pct"),
            "act_start_date": row.get("act_start_date"),
            "act_end_date": row.get("act_end_date"),
            "cstr_type": row.get("cstr_type"),
            "cstr_date": row.get("cstr_date"),
            "early_start": row.get("early_start_date"),
            "remain_drtn_hr_cnt": row.get("remain_drtn_hr_cnt"),
        })
    pred_rows = []
    for row in tables.get("TASKPRED", []):
        pred_rows.append({
            "task_id": row.get("task_id", ""),
            "pred_task_id": row.get("pred_task_id", ""),
            "pred_type": row.get("pred_type", "PR_FS"),
            "lag_hr_cnt": row.get("lag_hr_cnt"),
        })
    return wbs_rows, task_rows, pred_rows


@router.get("/projects/{project_id}/export/xer")
def export_xer(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    content = build_xer(db, ctx, project)
    safe = _clean_zip_name(f"{project.code}_buildpilot.xer")
    return Response(
        content=content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


@router.post("/projects/{project_id}/import/xer")
async def import_xer(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    replace: bool = Query(default=False),
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, _ = ensure_setup(db, ctx.company.id, project)
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File is too large (max 15 MB)")
    tables = parse_xer(content)
    if not tables.get("TASK"):
        raise HTTPException(status_code=400, detail="No TASK table found in the XER file")
    wbs_rows, task_rows, pred_rows = _import_xer_rows(tables)
    summary = _import_rows(db, ctx, project, settings, wbs_rows, task_rows, pred_rows, replace)
    db.flush()
    try:
        result, _settings, _run = schedule_project(
            db, ctx.company.id, project_id, trigger="import_xer", user_id=ctx.user.id
        )
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Import failed: {exc}")
    audit_record(db, ctx, request, "planning.import_xer", "project", project_id, {
        **summary, "project_finish": str(result.project_finish),
    })
    db.commit()
    return {**summary, "project_finish": result.project_finish, "warnings": result.warnings[:20]}


# =========================================================================== #
# MS Project XML (MSPDI) export/import (supported subset)
# =========================================================================== #
# MS Project ConstraintType enumeration (0 = As Soon As Possible, i.e. no constraint).
_MSPDI_CONSTRAINT = {"ALAP": 1, "MSO": 2, "MFO": 3, "SNET": 4, "SNLT": 5, "FNET": 6, "FNLT": 7}
_MSPDI_CONSTRAINT_INV = {v: k for k, v in _MSPDI_CONSTRAINT.items()}
_MSPDI_REL = {"FS": 1, "FF": 0, "SF": 2, "SS": 3}
_MSPDI_REL_INV = {v: k for k, v in _MSPDI_REL.items()}


def _msp_date(value) -> str:
    return f"{value.isoformat()}T08:00:00" if value else ""


def build_mspdi(db: Session, ctx, project: Project) -> str:
    settings, _ = ensure_setup(db, ctx.company.id, project)
    acts = db.scalars(select(PlanActivity).where(PlanActivity.project_id == project.id).order_by(PlanActivity.sort_order.asc(), PlanActivity.code.asc())).all()
    rels = db.scalars(select(PlanRelationship).where(PlanRelationship.project_id == project.id)).all()
    wbs_nodes = db.scalars(select(PlanWbsNode).where(PlanWbsNode.project_id == project.id)).all()
    wbs_map = {w.id: w for w in wbs_nodes}
    idx_to_uid = {a.id: i + 1 for i, a in enumerate(acts)}
    uid_to_act = {i + 1: a for i, a in enumerate(acts)}

    start_dates = [a.early_start for a in acts if a.early_start]
    finish_dates = [a.early_finish for a in acts if a.early_finish]
    proj_start = min(start_dates) if start_dates else (settings.schedule_start or date.today())
    proj_finish = max(finish_dates) if finish_dates else proj_start

    def el(tag, value, indent="    "):
        if value is None:
            return f"{indent}<{tag}/>"
        text = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return f"{indent}<{tag}>{text}</{tag}>"

    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>']
    out.append('<Project xmlns="http://schemas.microsoft.com/project">')
    out.append(el("SaveVersion", 14))
    out.append(el("Name", project.name))
    out.append(el("Title", project.name))
    out.append(el("Subject", "BuildPilot Planning & Scheduling export"))
    out.append(el("Author", "BuildPilot"))
    out.append(el("CreationDate", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")))
    out.append(el("ScheduleFromStart", 1))
    out.append(el("StartDate", _msp_date(proj_start)))
    out.append(el("FinishDate", _msp_date(proj_finish)))
    out.append(el("CurrencyCode", project.currency or "USD"))
    out.append(el("CalendarUID", 1))
    out.append(el("MinutesPerDay", 480))
    out.append(el("MinutesPerWeek", 2400))
    out.append(el("DaysPerMonth", 20))
    out.append("  <Calendars>")
    out.append("    <Calendar><UID>1</UID><Name>Standard</Name><IsBaseCalendar>1</IsBaseCalendar><BaseCalendarUID>-1</BaseCalendarUID>")
    out.append("      <WeekDays>")
    for day_type in range(1, 8):  # Sunday=1 ... Saturday=7
        weekday = (day_type + 5) % 7  # Sunday(1)->6, Monday(2)->0 ... Saturday(7)->5
        working = weekday < 5
        out.append(f"        <WeekDay><DayType>{day_type}</DayType><DayWorking>{1 if working else 0}</DayWorking>")
        if working:
            out.append("          <WorkingTimes><WorkingTime><FromTime>08:00:00</FromTime><ToTime>12:00:00</ToTime></WorkingTime>")
            out.append("          <WorkingTime><FromTime>13:00:00</FromTime><ToTime>17:00:00</ToTime></WorkingTime></WorkingTimes>")
        out.append("        </WeekDay>")
    out.append("      </WeekDays></Calendar>")
    out.append("  </Calendars>")
    out.append("  <Tasks>")
    # UID 0 project summary task
    out.append("    <Task><UID>0</UID><ID>0</ID><Name>" + xml_escape(project.name) + "</Name><Type>1</Type><IsNull>0</IsNull><OutlineLevel>0</OutlineLevel><Start>" + _msp_date(proj_start) + "</Start><Finish>" + _msp_date(proj_finish) + "</Finish></Task>")
    preds_by_succ: Dict[str, List[PlanRelationship]] = {}
    for r in rels:
        preds_by_succ.setdefault(r.successor_id, []).append(r)
    for i, act in enumerate(acts):
        uid = i + 1
        wbs = wbs_map.get(act.wbs_id or "")
        out.append("    <Task>")
        out.append(el("UID", uid, "      "))
        out.append(el("ID", uid, "      "))
        out.append(el("Name", act.name, "      "))
        out.append(el("Type", 1, "      "))
        out.append(el("IsNull", 0, "      "))
        out.append(el("WBS", wbs.code if wbs else "", "      "))
        out.append(el("OutlineNumber", wbs.code if wbs else "", "      "))
        out.append(el("OutlineLevel", (wbs.code.count(".") + 2) if wbs else 1, "      "))
        out.append(el("Start", _msp_date(act.early_start), "      "))
        out.append(el("Finish", _msp_date(act.early_finish), "      "))
        out.append(el("Duration", f"PT{int(act.duration_days or 0) * 8}H0M0S", "      "))
        out.append(el("DurationFormat", 7, "      "))
        out.append(el("Work", f"PT0H0M0S", "      "))
        out.append(el("ResumeValid", 0, "      "))
        out.append(el("EffortDriven", 0, "      "))
        out.append(el("Milestone", 1 if act.activity_type == "milestone" else 0, "      "))
        out.append(el("Summary", 0, "      "))
        out.append(el("PercentComplete", int(round(act.percent_complete or 0)), "      "))
        out.append(el("PercentWorkComplete", int(round(act.percent_complete or 0)), "      "))
        out.append(el("Critical", 1 if act.is_critical else 0, "      "))
        out.append(el("TotalSlack", int(act.total_float or 0) * 4800, "      "))
        out.append(el("FreeSlack", int(act.free_float or 0) * 4800, "      "))
        if act.actual_start:
            out.append(el("ActualStart", _msp_date(act.actual_start), "      "))
        if act.actual_finish:
            out.append(el("ActualFinish", _msp_date(act.actual_finish), "      "))
        out.append(el("ConstraintType", _MSPDI_CONSTRAINT.get(act.constraint_type or "", 0), "      "))
        if act.constraint_date:
            out.append(el("ConstraintDate", _msp_date(act.constraint_date), "      "))
        for rel in preds_by_succ.get(act.id, []):
            pred_uid = idx_to_uid.get(rel.predecessor_id)
            if not pred_uid:
                continue
            out.append("      <PredecessorLink>")
            out.append(el("PredecessorUID", pred_uid, "        "))
            out.append(el("Type", _MSPDI_REL.get(rel.rel_type, 1), "        "))
            out.append(el("CrossProject", 0, "        "))
            out.append(el("LinkLag", int(rel.lag_days or 0) * 4800, "        "))
            out.append(el("LagFormat", 7, "        "))
            out.append("      </PredecessorLink>")
        out.append("    </Task>")
    out.append("  </Tasks>")
    out.append("</Project>")
    return "\n".join(out)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _child_text(element, name: str) -> Optional[str]:
    for child in element:
        if _strip_ns(child.tag) == name:
            return child.text
    return None


def _children(element, name: str):
    return [child for child in element if _strip_ns(child.tag) == name]


def _parse_duration_days(text: Optional[str]) -> int:
    if not text:
        return 1
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text.strip())
    if match:
        hours = int(match.group(1) or 0) + int(match.group(2) or 0) / 60.0 + int(match.group(3) or 0) / 3600.0
        return max(0, int(round(hours / 8.0)))
    try:
        return max(0, int(round(float(text) / 8.0)))
    except ValueError:
        return 1


def parse_mspdi(content: bytes) -> Tuple[List[dict], List[dict], List[dict]]:
    try:
        root = ET.fromstring(content)
    except ET.ParseError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid MS Project XML: {exc}")
    tasks_el = None
    for child in root:
        if _strip_ns(child.tag) == "Tasks":
            tasks_el = child
            break
    if tasks_el is None:
        raise HTTPException(status_code=400, detail="No Tasks element found in the MS Project XML file")
    wbs_rows: List[dict] = []
    task_rows: List[dict] = []
    pred_rows: List[dict] = []
    seen_wbs = set()
    uid_to_ext: Dict[str, str] = {}
    for t in _children(tasks_el, "Task"):
        uid = (_child_text(t, "UID") or "").strip()
        name = (_child_text(t, "Name") or "").strip()
        if uid == "0" or not name:
            continue
        if (_child_text(t, "IsNull") or "0") == "1":
            continue
        wbs_code = (_child_text(t, "WBS") or "").strip()
        outline_number = (_child_text(t, "OutlineNumber") or "").strip()
        wbs_key = wbs_code or outline_number
        if wbs_key and wbs_key not in seen_wbs:
            seen_wbs.add(wbs_key)
            wbs_rows.append({"_id": wbs_key, "_parent": "", "code": wbs_key, "name": f"WBS {wbs_key}"})
        ext = uid or name
        uid_to_ext[uid] = ext
        duration_days = _parse_duration_days(_child_text(t, "Duration"))
        milestone = (_child_text(t, "Milestone") or "0") in ("1", "true", "True")
        ctype_num = _to_int(_child_text(t, "ConstraintType"), 0)
        constraint_type = _MSPDI_CONSTRAINT_INV.get(ctype_num)
        if constraint_type == "ALAP":
            constraint_type = "ALAP"
        constraint_date = _parse_date(_child_text(t, "ConstraintDate"))
        if constraint_type and constraint_type != "ALAP" and not constraint_date:
            constraint_type = None
        pct = _to_float(_child_text(t, "PercentComplete"), 0.0)
        status = "not_started"
        actual_start = _parse_date(_child_text(t, "ActualStart"))
        actual_finish = _parse_date(_child_text(t, "ActualFinish"))
        if pct >= 100 or actual_finish:
            status = "completed"
            pct = 100.0
        elif pct > 0 or actual_start:
            status = "in_progress"
        task_rows.append({
            "_id": ext, "_wbs": wbs_key, "code": "", "name": name,
            "activity_type": "milestone" if milestone else "task",
            "duration_days": duration_days, "percent_complete": pct, "status": status,
            "actual_start": actual_start, "actual_finish": actual_finish,
            "constraint_type": constraint_type, "constraint_date": constraint_date,
            "early_start": _parse_date(_child_text(t, "Start")),
        })
        for link in _children(t, "PredecessorLink"):
            pred_uid = (_child_text(link, "PredecessorUID") or "").strip()
            if not pred_uid:
                continue
            type_num = _to_int(_child_text(link, "Type"), 1)
            rel_type = _MSPDI_REL_INV.get(type_num, "FS")
            link_lag = _to_int(_child_text(link, "LinkLag"), 0)
            pred_rows.append({
                "_successor": ext, "_predecessor": uid_to_ext.get(pred_uid, pred_uid),
                "rel_type": rel_type, "lag_days": _to_int(link_lag / 4800.0),
            })
    return wbs_rows, task_rows, pred_rows


@router.get("/projects/{project_id}/export/mspdi")
def export_mspdi(
    project_id: str,
    ctx: CompanyContext = Depends(require_permission("planning.read")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    content = build_mspdi(db, ctx, project)
    safe = _clean_zip_name(f"{project.code}_buildpilot.xml")
    return Response(
        content=content.encode("utf-8"),
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


@router.post("/projects/{project_id}/import/mspdi")
async def import_mspdi(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    replace: bool = Query(default=False),
    ctx: CompanyContext = Depends(require_permission("planning.write")),
    db: Session = Depends(get_db),
):
    project = project_or_404_ctx(db, ctx, project_id)
    settings, _ = ensure_setup(db, ctx.company.id, project)
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File is too large (max 15 MB)")
    wbs_rows, task_rows, pred_rows = parse_mspdi(content)
    if not task_rows:
        raise HTTPException(status_code=400, detail="No tasks found in the MS Project XML file")
    summary = _import_rows(db, ctx, project, settings, wbs_rows, task_rows, pred_rows, replace)
    db.flush()
    try:
        result, _settings, _run = schedule_project(
            db, ctx.company.id, project_id, trigger="import_mspdi", user_id=ctx.user.id
        )
    except SchedulingError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Import failed: {exc}")
    audit_record(db, ctx, request, "planning.import_mspdi", "project", project_id, {
        **summary, "project_finish": str(result.project_finish),
    })
    db.commit()
    return {**summary, "project_finish": result.project_finish, "warnings": result.warnings[:20]}
