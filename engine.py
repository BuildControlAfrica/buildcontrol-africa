"""BuildControl Africa V1 — robust read-only resource assignment analysis.

Does not modify a Primavera P6 export. No confidential dataset is bundled.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import BinaryIO
import re

import pandas as pd

CANONICAL = {
    "rsrc_id": "Resource ID",
    "task_id": "Activity ID",
    "TASK__status_code": "Activity Status",
    "rsrc__rsrc_name": "Resource Name",
    "task__wbs_name": "WBS Name",
    "task__wbs_id": "WBS Code",
    "task__task_name": "Activity Name",
    "start_date": "Start",
    "end_date": "Finish",
    "target_qty": "Budgeted Units",
    "target_cost": "Budgeted Cost",
}
ALIASES = {
    "Resource ID": "Resource ID",
    "Activity ID": "Activity ID",
    "(*)Activity Status": "Activity Status",
    "(*)Resource Name": "Resource Name",
    "(*)WBS Name": "WBS Name",
    "(*)WBS": "WBS Code",
    "(*)Activity Name": "Activity Name",
    "(*)Start": "Start",
    "(*)Finish": "Finish",
    "Budgeted Units(h)": "Budgeted Units",
    "Budgeted Cost(Tsh)": "Budgeted Cost",
    "Budgeted Cost": "Budgeted Cost",
    "WBS": "WBS Code",
    "WBS Name": "WBS Name",
    "Activity Name": "Activity Name",
    "Resource Name": "Resource Name",
    "Activity Status": "Activity Status",
    "Start": "Start",
    "Finish": "Finish",
}
REQUIRED = {"Resource ID", "Activity ID", "WBS Name", "WBS Code", "Activity Name", "Budgeted Cost"}


class InvalidExport(ValueError):
    pass


def read_export(source: bytes | str | Path, filename: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Read TASKRSRC or standard CSV. Ignores USERDATA and P6 human-label row.

    The source is processed in-memory; input file is not changed or stored.
    """
    if isinstance(source, (str, Path)):
        filename = filename or Path(source).name
        raw = Path(source).read_bytes()
    else:
        raw = source
        filename = filename or "upload.xlsx"
    extension = Path(filename).suffix.lower()
    if extension in {".xlsx", ".xlsm"}:
        try:
            sheet_names = pd.ExcelFile(BytesIO(raw)).sheet_names
            chosen = next((x for x in sheet_names if x.upper() == "TASKRSRC"), sheet_names[0])
            df = pd.read_excel(BytesIO(raw), sheet_name=chosen, dtype=object)
        except Exception as exc:
            raise InvalidExport(f"Faili la Excel halijasomeka: {exc}") from exc
    elif extension == ".csv":
        try:
            df = pd.read_csv(BytesIO(raw), dtype=object, encoding="utf-8-sig")
        except UnicodeDecodeError:
            df = pd.read_csv(BytesIO(raw), dtype=object, encoding="cp1252")
        except Exception as exc:
            raise InvalidExport(f"CSV haijasomeka: {exc}") from exc
    else:
        raise InvalidExport("Tumia .xlsx, .xlsm au .csv kutoka P6 Resource Assignments.")
    if df.empty:
        raise InvalidExport("Faili haina Resource Assignments.")
    raw_columns = [str(x).strip() for x in df.columns]
    df.columns = raw_columns
    # P6 files have a code header (row 1) and descriptive human header (row 2).
    # An alternate format may have only the descriptive header.
    normalized = {k: CANONICAL.get(k, ALIASES.get(k, k)) for k in raw_columns}
    df = df.rename(columns=normalized)
    if "Resource ID" in df.columns and "Activity ID" in df.columns:
        human_header = (
            df["Resource ID"].astype(str).str.strip().eq("Resource ID")
            & df["Activity ID"].astype(str).str.strip().eq("Activity ID")
        )
        df = df.loc[~human_header].copy()
    missing = sorted(REQUIRED - set(df.columns))
    if missing:
        raise InvalidExport("Columns hazipo: " + ", ".join(missing) + ". Export TASKRSRC kutoka P6.")
    # Ensure optional columns exist without losing any original assignment fields.
    for col in ("Activity Status", "Resource Name", "Start", "Finish", "Budgeted Units"):
        if col not in df:
            df[col] = None
    df = df.dropna(how="all", subset=["Resource ID", "Activity ID", "Activity Name", "Budgeted Cost"])
    df = df.reset_index(drop=True)
    if df.empty:
        raise InvalidExport("Hakuna data ya shughuli inayosomeka.")

    warnings: list[str] = []
    for col in ("Activity ID", "WBS Code", "WBS Name", "Activity Name", "Resource ID", "Resource Name", "Activity Status"):
        df[col] = df[col].fillna("").astype(str).str.strip()
    missing_ids = int(df["Activity ID"].eq("").sum())
    if missing_ids:
        warnings.append(f"Assignments {missing_ids} hazina Activity ID; ziondoe kwenye P6 kabla ya reconciliation.")

    def numeric(series: pd.Series) -> tuple[pd.Series, int]:
        as_text = series.fillna("").astype(str).str.strip()
        as_text = (as_text.str.replace(",", "", regex=False)
                   .str.replace("TZS", "", case=False, regex=False)
                   .str.replace("Tsh", "", case=False, regex=False)
                   .str.replace(" ", "", regex=False))
        as_text = as_text.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
        is_blank = as_text.eq("") | as_text.eq("-")
        parsed = pd.to_numeric(as_text.mask(is_blank), errors="coerce")
        bad = int((~is_blank & parsed.isna()).sum())
        return parsed, bad

    df["Budgeted Cost"], bad_cost = numeric(df["Budgeted Cost"])
    df["Budgeted Units"], bad_qty = numeric(df["Budgeted Units"])
    if bad_cost:
        warnings.append(f"Budgeted Cost {bad_cost} si namba: zimeachwa tupu, si kuchukuliwa kama sifuri.")
    if bad_qty:
        warnings.append(f"Budgeted Units {bad_qty} si namba.")
    blank_cost = int(df["Budgeted Cost"].isna().sum())
    if blank_cost:
        warnings.append(f"Budgeted Cost {blank_cost} ni tupu; jumla haijathibitishwa kwa records hizo.")

    def parse_date_column(col: str) -> None:
        values = df[col]
        numeric_dates = pd.to_numeric(values, errors="coerce")
        parsed_numeric = pd.to_datetime(numeric_dates, origin="1899-12-30", unit="D", errors="coerce")
        # Convert text separately to avoid mixed-date parsing surprises.
        text_dates = pd.to_datetime(values.where(numeric_dates.isna()), errors="coerce", dayfirst=False)
        parsed = parsed_numeric.fillna(text_dates)
        df[col] = parsed.dt.date

    for col in ("Start", "Finish"):
        parse_date_column(col)

    df.attrs["warnings"] = warnings
    return df, warnings


def rollups(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    # Each P6 resource assignment is additive. Activity-level totals sum all rows.
    wbs = (df.groupby(["WBS Code", "WBS Name"], as_index=False, dropna=False)
           .agg(Assignments=("Activity ID", "size"), Budgeted_Cost=("Budgeted Cost", "sum")))
    wbs = wbs.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    activity = (df.groupby(["Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status"],
                           as_index=False, dropna=False)
                .agg(Assignments=("Resource ID", "size"), Budgeted_Cost=("Budgeted Cost", "sum")))
    activity = activity.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    resource = (df.groupby(["Resource ID", "Resource Name"], as_index=False, dropna=False)
                .agg(Assignments=("Activity ID", "size"), Budgeted_Cost=("Budgeted Cost", "sum")))
    resource = resource.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    zero_activities = activity[activity["Budgeted Cost"].fillna(0).abs() < 0.0001].copy()
    zero_assignments = df[df["Budgeted Cost"].fillna(0).abs() < 0.0001].copy()
    return {"wbs": wbs, "activities": activity, "resources": resource,
            "zero_activities": zero_activities, "zero_assignments": zero_assignments}


def summary(df: pd.DataFrame, boq_target: float = 0) -> dict[str, float | int | None]:
    cost = float(df["Budgeted Cost"].sum())
    has_bad = bool(df["Budgeted Cost"].isna().any())
    return {
        "total": cost,
        "assignments": len(df),
        "activities": int(df["Activity ID"].nunique()),
        "wbs": int(df["WBS Code"].nunique()),
        "zero_assignments": int(df["Budgeted Cost"].fillna(0).eq(0).sum()),
        "missing_cost": int(df["Budgeted Cost"].isna().sum()),
        "reconciliation_variance": cost - boq_target if boq_target > 0 and not has_bad else None,
        "target": boq_target if boq_target > 0 else None,
    }


def safe_csv(df: pd.DataFrame) -> bytes:
    """Avoid spreadsheet formula execution when opening output CSV in Excel."""
    clean = df.copy()
    for col in clean.select_dtypes(include="object").columns:
        clean[col] = clean[col].map(
            lambda v: "'" + v if isinstance(v, str) and re.match(r"^[\t\r\n ]*[=+@\-]", v) else v
        )
    return clean.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")


def report_xlsx(rollup: dict[str, pd.DataFrame], stat: dict, project_name: str) -> bytes:
    """New standalone management report; never changes source workbook."""
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter",
                        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}}) as writer:
        book = writer.book
        title = book.add_format({"bold": True, "font_size": 16, "font_color": "#10243B"})
        head = book.add_format({"bold": True, "bg_color": "#10243B", "font_color": "#FFFFFF", "border": 0})
        money = book.add_format({"num_format": '#,##0.00;[Red](#,##0.00)', "font_color": "#10243B"})
        base = book.add_format({"font_color": "#10243B"})
        sheet = book.add_worksheet("Executive Summary")
        writer.sheets["Executive Summary"] = sheet
        sheet.set_column("A:A", 34)
        sheet.set_column("B:B", 26)
        sheet.write("A1", "BUILDControl Africa | Cost Control", title)
        sheet.write("A3", "Project", head)
        sheet.write_string("B3", project_name, base)
        entries = [
            ("Total Budget (TZS)", stat["total"]),
            ("Resource Assignments", stat["assignments"]),
            ("Unique Activities", stat["activities"]),
            ("Unique WBS codes", stat["wbs"]),
            ("Zero-cost assignments", stat["zero_assignments"]),
            ("Missing/invalid cost", stat["missing_cost"]),
            ("BOQ Target (TZS)", stat["target"]),
            ("Difference: P6 minus BOQ", stat["reconciliation_variance"]),
        ]
        for i, (key, val) in enumerate(entries, start=4):
            sheet.write(i - 1, 0, key, base)
            if val is not None:
                sheet.write_number(i - 1, 1, val, money if i in (4, 10, 11) else base)
        sheet.write("A14", "Source: P6 Resource Assignments. Not a PV/EV/AC or schedule-progress calculation.", base)
        for sheet_name, key in [("WBS Budget", "wbs"), ("Activity Budget", "activities"),
                                ("Resource Budget", "resources"), ("Zero Activities", "zero_activities"),
                                ("Zero Assignments", "zero_assignments")]:
            frame = rollup[key].copy()
            for date_col in ("Start", "Finish"):
                if date_col in frame.columns:
                    frame[date_col] = frame[date_col].astype(str).replace("NaT", "")
            frame.to_excel(writer, index=False, sheet_name=sheet_name)
            ws = writer.sheets[sheet_name]
            ws.freeze_panes(1, 0)
            ws.set_row(0, 24, head)
            ws.set_column(0, min(len(frame.columns), 13), 22)
            for idx, col in enumerate(frame.columns):
                if col in {"Activity Name", "Resource Name", "WBS Name"}:
                    ws.set_column(idx, idx, 42)
                if col == "Budgeted Cost":
                    ws.set_column(idx, idx, 24, money)
            if len(frame) > 0:
                ws.autofilter(0, 0, len(frame), len(frame.columns) - 1)
    return output.getvalue()
