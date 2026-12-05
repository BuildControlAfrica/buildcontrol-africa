"""BuildControl Africa – Primavera P6 project controls calculation engine.

Design principles:
- Preserve imported P6 files; all outputs are independent reports.
- Never infer EV / AC / SPI / CPI from budget or activity status.
- Never claim a calculated monthly cost spread is P6 baseline Planned Value.
- Distinguish activities omitted by a TASKRSRC-only export from zero-cost activities.
"""
from __future__ import annotations

from collections import defaultdict
from io import BytesIO
from pathlib import Path
import re
import math
from typing import Optional
import pandas as pd


class InvalidExport(ValueError):
    pass


def _key(value):
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


ASSIGNMENT_MAP = {
    "rsrc_id": "Resource ID", "task_id": "Activity ID",
    "task__status_code": "Activity Status", "rsrc__rsrc_name": "Resource Name",
    "task__wbs_name": "WBS Name", "task__wbs_id": "WBS Code",
    "task__task_name": "Activity Name", "start_date": "Start",
    "end_date": "Finish", "target_qty": "Budgeted Units", "target_cost": "Budgeted Cost",
    "act_reg_cost": "Actual Cost", "act_cost": "Actual Cost",
    "remain_cost": "Remaining Cost", "total_cost": "At Completion Cost",
    "rsrc_type": "Resource Type",
    "Resource ID": "Resource ID", "Activity ID": "Activity ID",
    "(*)Activity Status": "Activity Status", "(*)Resource Name": "Resource Name",
    "(*)WBS Name": "WBS Name", "(*)WBS": "WBS Code",
    "(*)Activity Name": "Activity Name", "(*)Start": "Start", "(*)Finish": "Finish",
    "WBS": "WBS Code", "WBS Name": "WBS Name", "Activity Name": "Activity Name",
    "Resource Name": "Resource Name", "Activity Status": "Activity Status",
    "Start": "Start", "Finish": "Finish", "Budgeted Cost": "Budgeted Cost",
    "Budgeted Total Cost": "Budgeted Cost", "Budgeted Cost(Tsh)": "Budgeted Cost",
    "Budgeted Cost (TZS)": "Budgeted Cost", "Budgeted Units(h)": "Budgeted Units",
    "Budgeted Units": "Budgeted Units", "Actual Cost": "Actual Cost",
    "Actual Total Cost": "Actual Cost", "Remaining Cost": "Remaining Cost",
    "Remaining Total Cost": "Remaining Cost", "At Completion Cost": "At Completion Cost",
}
ASSIGNMENT_REQUIRED = {"Resource ID", "Activity ID", "WBS Code", "WBS Name", "Activity Name", "Budgeted Cost"}
ACTIVITY_MAP = {
    "task_code": "Activity ID", "task_id": "Activity ID", "task_name": "Activity Name",
    "wbs_id": "WBS Code", "wbs_name": "WBS Name", "status_code": "Activity Status",
    "target_start_date": "Baseline Start", "target_end_date": "Baseline Finish",
    "early_start_date": "Current Start", "early_end_date": "Current Finish",
    "start_date": "Current Start", "end_date": "Current Finish",
    "act_start_date": "Actual Start", "act_end_date": "Actual Finish",
    "total_float_hr_cnt": "Total Float (hours)",
    "complete_pct": "Activity % Complete", "phys_complete_pct": "Physical % Complete",
    "Activity ID": "Activity ID", "Activity Name": "Activity Name",
    "WBS": "WBS Code", "WBS Code": "WBS Code", "WBS Name": "WBS Name",
    "Activity Status": "Activity Status", "Status": "Activity Status",
    "Baseline Start": "Baseline Start", "Baseline Finish": "Baseline Finish",
    "Planned Start": "Baseline Start", "Planned Finish": "Baseline Finish",
    "Current Start": "Current Start", "Current Finish": "Current Finish",
    "Start": "Current Start", "Finish": "Current Finish",
    "Actual Start": "Actual Start", "Actual Finish": "Actual Finish",
    "Total Float": "Total Float (hours)", "Total Float (hours)": "Total Float (hours)",
    "Activity % Complete": "Activity % Complete", "Physical % Complete": "Physical % Complete",
}
CURVE_MAP = {
    "Date": "Date", "Period": "Date", "Month": "Date", "Reporting Date": "Date",
    "PV": "PV", "Planned Value": "PV", "BCWS": "PV",
    "EV": "EV", "Earned Value": "EV", "BCWP": "EV",
    "AC": "AC", "Actual Cost": "AC", "ACWP": "AC",
}


def _read_table(source, filename=None, preferred_sheets=()):
    if isinstance(source, (str, Path)):
        path = Path(source)
        raw, filename = path.read_bytes(), filename or path.name
    else:
        raw, filename = bytes(source), filename or "upload.xlsx"
    if len(raw) > 70 * 1024 * 1024:
        raise InvalidExport("Faili ni kubwa kuliko 70 MB; export kwa sehemu au punguza ukubwa.")
    ext = Path(filename).suffix.lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            xl = pd.ExcelFile(BytesIO(raw), engine="openpyxl")
            sheets = [s for s in xl.sheet_names if s.casefold() != "userdata"]
            if not sheets:
                raise InvalidExport("Excel haina sheet ya data (USERDATA si data).")
            chosen = next((s for s in sheets if s.casefold() in {p.casefold() for p in preferred_sheets}), sheets[0])
            df = pd.read_excel(BytesIO(raw), sheet_name=chosen, dtype=object, engine="openpyxl")
        elif ext == ".csv":
            try:
                df = pd.read_csv(BytesIO(raw), dtype=object, encoding="utf-8-sig")
            except UnicodeDecodeError:
                df = pd.read_csv(BytesIO(raw), dtype=object, encoding="cp1252")
        else:
            raise InvalidExport("Tumia Excel .xlsx/.xlsm au .csv.")
    except InvalidExport:
        raise
    except Exception as exc:
        raise InvalidExport(f"Faili halijasomeka: {str(exc)[:150]}") from exc
    if df.empty:
        raise InvalidExport("Faili halina data.")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _normalize(df, mapping):
    by_key = {_key(k): v for k, v in mapping.items()}
    new = df.rename(columns={x: mapping.get(x, by_key.get(_key(x), x)) for x in df.columns})
    if new.columns.duplicated().any():
        consolidated = pd.DataFrame(index=new.index)
        for name in dict.fromkeys(new.columns):
            piece = new.loc[:, new.columns == name]
            if piece.shape[1] == 1:
                consolidated[name] = piece.iloc[:, 0]
            else:
                consolidated[name] = piece.bfill(axis=1).iloc[:, 0]
        return consolidated
    return new


def _drop_human_header(df):
    if "Activity ID" in df.columns:
        human = df["Activity ID"].astype(str).str.strip().str.casefold().isin(["activity id", "task id"])
        return df.loc[~human].copy()
    return df


def _numeric(col):
    s = col.fillna("").astype(str).str.strip()
    s = (s.str.replace(",", "", regex=False)
          .str.replace(r"(?i)(tzs|tsh|usd|\$)", "", regex=True)
          .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
          .str.replace(" ", "", regex=False))
    s = s.replace({"": None, "-": None, "nan": None, "None": None})
    return pd.to_numeric(s, errors="coerce")


def _dates(series):
    # P6 exports include Excel serial dates and text dates; do not interpret date-only IDs as text.
    numeric = pd.to_numeric(series, errors="coerce")
    excel_numeric = numeric.where(numeric.between(25000, 90000))
    parsed_num = pd.to_datetime(excel_numeric, origin="1899-12-30", unit="D", errors="coerce")
    text = pd.to_datetime(series.where(numeric.isna()), errors="coerce", format="mixed")
    return parsed_num.fillna(text).dt.normalize()


def read_export(source, filename=None):
    """Resource Assignments TASKRSRC; preserves ID strings and additive budget cost."""
    df = _normalize(_read_table(source, filename, ("TASKRSRC", "Resource Assignments")), ASSIGNMENT_MAP)
    df = _drop_human_header(df)
    missing = sorted(ASSIGNMENT_REQUIRED - set(df.columns))
    if missing:
        raise InvalidExport("Hii si P6 Resource Assignments export. Columns zinazokosekana: " + ", ".join(missing))
    optional = ("Resource Name", "Activity Status", "Start", "Finish", "Budgeted Units", "Actual Cost", "Remaining Cost", "At Completion Cost")
    for key in optional:
        if key not in df:
            df[key] = None
    df = df.dropna(how="all", subset=["Activity ID", "Resource ID", "Budgeted Cost"]).reset_index(drop=True)
    warnings = []
    for key in ("Activity ID", "Activity Name", "Resource ID", "Resource Name", "WBS Code", "WBS Name", "Activity Status"):
        df[key] = df[key].fillna("").astype(str).str.strip()
    for key in ("Budgeted Cost", "Budgeted Units", "Actual Cost", "Remaining Cost", "At Completion Cost"):
        df[key] = _numeric(df[key])
    for key in ("Start", "Finish"):
        df[key] = _dates(df[key])
    if df.empty:
        raise InvalidExport("Hakuna Resource Assignments zinazosomeka.")
    invalid = int(df["Budgeted Cost"].isna().sum())
    if invalid:
        warnings.append(f"Budgeted Cost ya assignments {invalid} ni tupu au si namba. Reconciliation si ya mwisho.")
    if df["Activity ID"].eq("").any():
        warnings.append("Baadhi ya Resource Assignments hazina Activity ID.")
    if df["WBS Code"].eq("").any():
        warnings.append("Baadhi ya rows hazina WBS Code; WBS breakdown inaweza kuwa pungufu.")
    return df, warnings


def read_activities(source, filename=None):
    df = _normalize(_read_table(source, filename, ("TASK", "Activities", "P6 Activities")), ACTIVITY_MAP)
    df = _drop_human_header(df)
    missing = {"Activity ID", "Activity Name"} - set(df.columns)
    if missing:
        raise InvalidExport("Activities export inahitaji Activity ID na Activity Name.")
    for key in ("WBS Code", "WBS Name", "Activity Status", "Baseline Start", "Baseline Finish", "Current Start", "Current Finish", "Actual Start", "Actual Finish", "Physical % Complete", "Activity % Complete", "Total Float (hours)"):
        if key not in df:
            df[key] = None
    df = df.dropna(subset=["Activity ID"]).copy()
    for key in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status"):
        df[key] = df[key].fillna("").astype(str).str.strip()
    df = df.loc[df["Activity ID"].ne("")].drop_duplicates("Activity ID", keep="first").reset_index(drop=True)
    if df.empty:
        raise InvalidExport("Activities export haina Activity ID zinazosomeka.")
    for key in ("Baseline Start", "Baseline Finish", "Current Start", "Current Finish", "Actual Start", "Actual Finish"):
        df[key] = _dates(df[key])
    for key in ("Physical % Complete", "Activity % Complete", "Total Float (hours)"):
        df[key] = _numeric(df[key])
    for key in ("Physical % Complete", "Activity % Complete"):
        valid = df[key].dropna()
        if len(valid) and valid.max() <= 1 and (valid % 1).any():
            df[key] = df[key] * 100
    df["Finish Variance (days)"] = (df["Current Finish"] - df["Baseline Finish"]).dt.days
    df["Start Variance (days)"] = (df["Current Start"] - df["Baseline Start"]).dt.days
    return df


def read_cashflow(source, filename=None, cumulative=False):
    """Accept periodized or cumulative PV/EV/AC (at least Date and PV)."""
    df = _normalize(_read_table(source, filename, ("Cashflow", "PV_EV_AC", "S-Curve", "S Curve")), CURVE_MAP)
    if "Date" not in df or "PV" not in df:
        raise InvalidExport("Cashflow inahitaji Date na PV; EV na AC ni optional.")
    for col in ("PV", "EV", "AC"):
        if col not in df:
            df[col] = None
        df[col] = _numeric(df[col])
    df["Date"] = _dates(df["Date"])
    df = df.dropna(subset=["Date"]).sort_values("Date")
    if df.empty or df["PV"].notna().sum() == 0:
        raise InvalidExport("Hakuna tarehe na PV zinazosomeka.")
    # Missing EV/AC is genuinely unknown; do not fill future periods as if progress was 0.
    if cumulative:
        df = df.groupby("Date", as_index=False)[["PV", "EV", "AC"]].max()
        for key in ("PV", "EV", "AC"):
            df[key] = df[key].ffill()
        if (df["PV"].dropna().diff() < -1e-5).any():
            raise InvalidExport("Cumulative PV inarudi nyuma. Chagua Period values au rekebisha CSV.")
    else:
        df = df.groupby("Date", as_index=False)[["PV", "EV", "AC"]].sum(min_count=1)
        for key in ("PV", "EV", "AC"):
            df[key] = df[key].cumsum()
    return df.sort_values("Date").reset_index(drop=True)


def rollups(df):
    gb = df.groupby(["WBS Code", "WBS Name"], as_index=False, dropna=False)
    wbs = gb.agg(Assignments=("Resource ID", "size"), Activities=("Activity ID", "nunique"), Budgeted_Cost=("Budgeted Cost", "sum"))
    wbs = wbs.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    activity = df.groupby(["Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status"], as_index=False, dropna=False).agg(
        Assignments=("Resource ID", "size"), Budgeted_Cost=("Budgeted Cost", "sum"))
    activity = activity.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    resources = df.groupby(["Resource ID", "Resource Name"], as_index=False, dropna=False).agg(
        Assignments=("Activity ID", "size"), Budgeted_Cost=("Budgeted Cost", "sum"))
    resources = resources.rename(columns={"Budgeted_Cost": "Budgeted Cost"}).sort_values("Budgeted Cost", ascending=False)
    zero_activities = activity.loc[activity["Budgeted Cost"].abs().le(0.005)].copy()
    zero_assignments = df.loc[df["Budgeted Cost"].abs().le(0.005)].copy()
    return {"wbs": wbs.reset_index(drop=True), "activities": activity.reset_index(drop=True),
            "resources": resources.reset_index(drop=True), "zero_activities": zero_activities.reset_index(drop=True),
            "zero_assignments": zero_assignments.reset_index(drop=True)}


def summary(df, target=None):
    total = float(df["Budgeted Cost"].sum())
    incomplete = int(df["Budgeted Cost"].isna().sum())
    return {"total": total, "assignments": len(df), "activities": int(df["Activity ID"].nunique()),
            "wbs": int(df["WBS Code"].nunique()), "missing_cost": incomplete,
            "zero_assignments": int(df["Budgeted Cost"].notna().mul(df["Budgeted Cost"].abs().le(.005)).sum()),
            "target": float(target) if target and target > 0 else None,
            "variance": total - float(target) if target and target > 0 and incomplete == 0 else None}


def issues(df, activities=None):
    rows = []
    def add(kind, severity, aid, wbs, note, amount=None):
        rows.append({"Issue": kind, "Priority": severity, "Activity ID": aid, "WBS": wbs,
                     "Detail": note, "Budget (TZS)": amount})
    if df["Budgeted Cost"].isna().any():
        for x in df.loc[df["Budgeted Cost"].isna()].itertuples(index=False):
            add("Missing budget", "Critical", getattr(x, "_2", ""), "", "Invalid/blank cost – see assignments")
        # Above Activity ID source is resolved below for reliable named fields.
        rows = [x for x in rows if x["Issue"] != "Missing budget"]
        for _, r in df.loc[df["Budgeted Cost"].isna()].iterrows():
            add("Missing budget", "Critical", r["Activity ID"], r["WBS Code"], r["Activity Name"])
    for _, r in df.loc[df["Budgeted Cost"].notna() & df["Budgeted Cost"].lt(0)].iterrows():
        add("Negative budget", "High", r["Activity ID"], r["WBS Code"], r["Resource ID"], float(r["Budgeted Cost"]))
    for _, r in df.loc[df["Activity ID"].eq("")].iterrows():
        add("Missing Activity ID", "Critical", "", r["WBS Code"], r["Resource ID"])
    broken = df["Start"].notna() & df["Finish"].notna() & (df["Finish"] < df["Start"])
    for _, r in df.loc[broken].iterrows():
        add("Reversed assignment dates", "High", r["Activity ID"], r["WBS Code"], r["Activity Name"])
    act = rollups(df)["activities"]
    for _, r in act.loc[act["Budgeted Cost"].abs().le(.005)].iterrows():
        add("Zero-cost activity", "High", r["Activity ID"], r["WBS Code"], r["Activity Name"], 0.0)
    if activities is not None:
        absent = activities.loc[~activities["Activity ID"].isin(df["Activity ID"])]
        for _, r in absent.iterrows():
            add("Activity without assignments", "High", r["Activity ID"], r["WBS Code"], r["Activity Name"])
        late = activities["Finish Variance (days)"].gt(0)
        for _, r in activities.loc[late].iterrows():
            add("Current finish later than baseline", "Review", r["Activity ID"], r["WBS Code"],
                f"Finish variance: {int(r['Finish Variance (days)'])} calendar days")
    out = pd.DataFrame(rows, columns=["Issue", "Priority", "Activity ID", "WBS", "Detail", "Budget (TZS)"])
    if not out.empty:
        out = out.drop_duplicates().sort_values("Priority", key=lambda s: s.map({"Critical": 0, "High": 1, "Review": 2})).reset_index(drop=True)
    return out


def indicative_curve(df):
    """Budget spread uniformly over calendar DAYS between dates (NOT approved P6 PV)."""
    eligible = df[df["Budgeted Cost"].notna() & df["Start"].notna() & df["Finish"].notna()
                  & (df["Budgeted Cost"] >= 0) & (df["Finish"] >= df["Start"])].copy()
    total_eligible = float(eligible["Budgeted Cost"].sum())
    monthly = defaultdict(float)
    excluded = float(df["Budgeted Cost"].sum()) - total_eligible
    for _, r in eligible.iterrows():
        start, finish = r["Start"], r["Finish"]
        if (finish - start).days > 3650 or start.year < 2000 or finish.year > 2050:
            excluded += float(r["Budgeted Cost"])
            total_eligible -= float(r["Budgeted Cost"])
            continue
        days = (finish - start).days + 1
        period = start.to_period("M")
        end_period = finish.to_period("M")
        while period <= end_period:
            first = max(start, period.start_time)
            last = min(finish, period.end_time.normalize())
            overlap_days = (last - first).days + 1
            if overlap_days > 0:
                monthly[period.to_timestamp()] += float(r["Budgeted Cost"]) * overlap_days / days
            period += 1
    if not monthly:
        return pd.DataFrame(columns=["Date", "Planned Spread", "Cumulative Planned Spread"]), excluded
    curve = pd.DataFrame(sorted(monthly.items()), columns=["Date", "Planned Spread"])
    curve["Cumulative Planned Spread"] = curve["Planned Spread"].cumsum()
    return curve, excluded


def earned_metrics(curve):
    """Only valid with genuine cost-loaded cumulative P6 PV/EV/AC inputs."""
    out = {"PV": None, "EV": None, "AC": None, "SPI": None, "CPI": None, "SV": None, "CV": None}
    if curve is None or curve.empty:
        return out
    for col in ("PV", "EV", "AC"):
        series = curve[col].dropna()
        if len(series):
            out[col] = float(series.iloc[-1])
    pv, ev, ac = out["PV"], out["EV"], out["AC"]
    if pv is not None and ev is not None:
        out["SV"] = ev - pv
        if pv > 0:
            out["SPI"] = ev / pv
    if ac is not None and ev is not None:
        out["CV"] = ev - ac
        if ac > 0:
            out["CPI"] = ev / ac
    return out


def safe_csv(df):
    """Prevent spreadsheet formula injection when a CSV is opened in Excel."""
    clean = df.copy()
    for col in clean.select_dtypes(include="object").columns:
        clean[col] = clean[col].map(
            lambda v: "'" + v if isinstance(v, str) and re.match(r"^\s*[=+@\-\t\r\n]", v) else v
        )
    return clean.to_csv(index=False).encode("utf-8-sig")


def excel_report(df, project, target=None, activities=None, cashflow=None, curve_kind="none", selected_wbs=None):
    """Professional independent .xlsx management dashboard with REAL Excel charts."""
    report = rollups(df)
    stats = summary(df, target)
    qa = issues(df, activities)
    if cashflow is None:
        cashflow = pd.DataFrame()
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter", datetime_format="yyyy-mm-dd",
                        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}}) as writer:
        wb = writer.book
        wb.set_properties({"title": "BuildControl Africa | Management Report", "subject": "P6 Project Controls"})
        dark = "#102238"
        navy = "#112841"
        teal = "#0A8B88"
        orange = "#D79A37"
        white = "#FFFFFF"
        fmt_title = wb.add_format({"font_name": "Aptos Display", "font_size": 23, "bold": True, "font_color": white, "bg_color": dark, "valign": "vcenter"})
        fmt_sub = wb.add_format({"font_name": "Aptos", "font_size": 11, "font_color": "#B9CADD", "bg_color": dark})
        fmt_head = wb.add_format({"bold": True, "font_color": white, "bg_color": navy, "border": 0, "valign": "vcenter"})
        fmt_label = wb.add_format({"font_name": "Aptos", "font_color": "#3E5673", "font_size": 10})
        fmt_money = wb.add_format({"font_name": "Aptos", "num_format": '#,##0.00;[Red](#,##0.00)', "font_color": dark})
        fmt_value = wb.add_format({"font_name": "Aptos", "font_size": 15, "bold": True, "font_color": dark, "num_format": '#,##0.00;[Red](#,##0.00)'})
        fmt_count = wb.add_format({"font_name": "Aptos", "font_size": 15, "bold": True, "font_color": dark, "num_format": '#,##0'})
        fmt_warn = wb.add_format({"font_color": "#A54A20", "bg_color": "#FFF1DA", "text_wrap": True, "valign": "vcenter"})
        fmt_note = wb.add_format({"font_name": "Aptos", "font_size": 10, "font_color": "#627990", "text_wrap": True, "valign": "vcenter"})
        ws = wb.add_worksheet("Dashboard")
        writer.sheets["Dashboard"] = ws
        ws.hide_gridlines(2)
        ws.set_tab_color(teal)
        ws.set_column("A:A", 3)
        ws.set_column("B:B", 31)
        ws.set_column("C:C", 23)
        ws.set_column("D:D", 18)
        ws.set_column("E:F", 23)
        ws.set_column("G:N", 15)
        ws.set_row(1, 36)
        ws.merge_range("B2:N3", "BuildControl Africa  |  PROJECT INTELLIGENCE", fmt_title)
        ws.set_row(2, 22)
        ws.merge_range("B4:N4", f"{project}  •  Automated analysis of imported Primavera P6 data", fmt_sub)
        labels = [("B6", "B7", "TOTAL BUDGET (TZS)", stats["total"], fmt_value),
                  ("E6", "E7", "RESOURCE ASSIGNMENTS", stats["assignments"], fmt_count),
                  ("H6", "H7", "ACTIVITIES WITH RESOURCES", stats["activities"], fmt_count),
                  ("K6", "K7", "QA ISSUES", len(qa), fmt_count)]
        for p_label, p_value, text, value, vformat in labels:
            ws.write(p_label, text, fmt_label)
            ws.write_number(p_value, value, vformat)
        ws.write("B10", "Approved BOQ/IPA target (TZS)", fmt_label)
        if stats["target"] is not None:
            ws.write_number("C10", stats["target"], fmt_money)
        ws.write("B11", "P6 minus approved target (TZS)", fmt_label)
        if stats["variance"] is not None:
            ws.write_number("C11", stats["variance"], fmt_money)
        ws.write("B12", "Blank/invalid budget records", fmt_label)
        ws.write_number("C12", stats["missing_cost"], fmt_count)
        # EVM performance tiles: only show verified values from actual PV / EV / AC inputs.
        verified = curve_kind == "verified" and cashflow is not None and not cashflow.empty and all(k in cashflow for k in ("PV", "EV", "AC"))
        evm = earned_metrics(cashflow) if verified else earned_metrics(None)
        for label_cell, value_cell, caption, key in [
            ("E10", "F10", "PV", "PV"), ("E11", "F11", "EV", "EV"),
            ("E12", "F12", "AC", "AC"), ("H10", "I10", "SPI", "SPI"),
            ("H11", "I11", "CPI", "CPI"), ("H12", "I12", "SV", "SV"),
            ("K10", "L10", "CV", "CV")]:
            ws.write(label_cell, caption, fmt_label)
            if evm.get(key) is not None:
                ws.write_number(value_cell, evm[key], fmt_money)
            else:
                ws.write_string(value_cell, "N/A", fmt_label)
        eac = (stats["target"] or stats["total"]) / evm["CPI"] if evm["CPI"] and evm["CPI"] > 0 else None
        ws.write("K11", "EAC scenario", fmt_label)
        if eac is not None:
            ws.write_number("L11", eac, fmt_money)
        else:
            ws.write_string("L11", "N/A", fmt_label)
        evm_status = "EVM PV/EV/AC loaded from supplied timephased series." if verified else "NO VERIFIED EVM: provide Date, PV, EV, AC; budget or physical progress alone cannot establish EVM."
        ws.merge_range("B14:N15", f"{evm_status} Source files are never modified. Cost spread from dates is only indicative, NOT approved baseline PV. P6 target dates must be independently verified against approved baseline.", fmt_warn)
        frames = [("WBS Budget", report["wbs"]), ("Activity Budget", report["activities"]),
                  ("Resource Budget", report["resources"]), ("QA Issues", qa)]
        if activities is not None:
            frames.append(("Schedule", activities))
        if not cashflow.empty:
            frames.append(("S-Curve", cashflow))
        for sname, frame in frames:
            clean = frame.copy()
            for field in clean.columns:
                if pd.api.types.is_datetime64_any_dtype(clean[field]):
                    clean[field] = clean[field].dt.strftime("%Y-%m-%d").fillna("")
            clean.to_excel(writer, sheet_name=sname, index=False, startrow=0)
            sheet = writer.sheets[sname]
            sheet.hide_gridlines(2)
            sheet.freeze_panes(1, 0)
            sheet.set_row(0, 26, fmt_head)
            sheet.set_column(0, max(len(clean.columns) - 1, 0), 22)
            for colno, colname in enumerate(clean.columns):
                if colname in ("Activity Name", "Detail", "Resource Name", "WBS Name"):
                    sheet.set_column(colno, colno, 43)
                if ("Cost" in colname or "Budget" in colname or colname in ("PV", "EV", "AC", "Planned Spread", "Cumulative Planned Spread")) and len(clean):
                    sheet.set_column(colno, colno, 24, fmt_money)
            if len(clean):
                sheet.autofilter(0, 0, len(clean), len(clean.columns) - 1)
                if "Budgeted Cost" in clean.columns:
                    colnum = list(clean.columns).index("Budgeted Cost")
                    sheet.conditional_format(1, colnum, len(clean), colnum, {"type": "data_bar", "bar_color": teal})
        # Calculation workbook: formulas retain links to the source S-Curve values.
        ev_sheet = wb.add_worksheet("EVM Analysis")
        writer.sheets["EVM Analysis"] = ev_sheet
        ev_sheet.hide_gridlines(2)
        ev_sheet.set_column("A:A", 34)
        ev_sheet.set_column("B:B", 29)
        ev_sheet.set_column("C:C", 90)
        ev_sheet.write("A1", "EARNED VALUE MANAGEMENT | KPI AUDIT", fmt_head)
        ev_sheet.write("A3", "Metric", fmt_head)
        ev_sheet.write("B3", "Value", fmt_head)
        ev_sheet.write("C3", "Definition / caveat", fmt_head)
        ev_labels = [
            ("BAC", "Approved target if supplied; otherwise sum of cost-loaded resource assignments"),
            ("PV", "Cumulative planned value from actual timephased input"),
            ("EV", "Cumulative earned value from actual timephased input"),
            ("AC", "Cumulative actual cost from actual timephased input"),
            ("SPI", "Earned Value / Planned Value"),
            ("CPI", "Earned Value / Actual Cost"),
            ("SV", "Earned Value minus Planned Value"),
            ("CV", "Earned Value minus Actual Cost"),
            ("EAC (BAC/CPI)", "Simple scenario estimate, NOT CPM finish forecast"),
        ]
        for n, (label, desc) in enumerate(ev_labels, start=4):
            ev_sheet.write(n-1, 0, label, fmt_label)
            ev_sheet.write(n-1, 2, desc, fmt_note)
        ev_sheet.write_formula("B4", "=Dashboard!C10" if stats["target"] else "=Dashboard!B7", fmt_money)
        if verified:
            end = len(cashflow)+1
            for rr, key in ((5, "PV"), (6,"EV"), (7,"AC")):
                src_col = ["Date", "PV", "EV", "AC"].index(key)
                letter = chr(ord("A")+src_col)
                if cashflow[key].notna().any():
                    # Last nonempty supplied number for each series.
                    last_nonempty = int(cashflow[key].last_valid_index())+2
                    ev_sheet.write_formula(f"B{rr}", f"='S-Curve'!{letter}{last_nonempty}", fmt_money)
                else:
                    ev_sheet.write_blank(f"B{rr}", None, fmt_money)
            ev_sheet.write_formula("B8", '=IFERROR(IF(AND(ISNUMBER(B5),ISNUMBER(B6)),B6/B5,""),"")', fmt_money)
            ev_sheet.write_formula("B9", '=IFERROR(IF(AND(ISNUMBER(B6),ISNUMBER(B7)),B6/B7,""),"")', fmt_money)
            ev_sheet.write_formula("B10", '=IF(AND(ISNUMBER(B6),ISNUMBER(B5)),B6-B5,"")', fmt_money)
            ev_sheet.write_formula("B11", '=IF(AND(ISNUMBER(B6),ISNUMBER(B7)),B6-B7,"")', fmt_money)
            ev_sheet.write_formula("B12", '=IFERROR(IF(ISNUMBER(B9),B4/B9,""),"")', fmt_money)
        else:
            ev_sheet.merge_range("A15:C17", "Source data not supplied: no valid EVM metrics. Upload weekly/monthly cumulative or period PV, EV and AC. Nothing is guessed from budget or percent complete.",fmt_warn)
        # Findings sheet spells out what was and was not validated.
        finding = wb.add_worksheet("Management Findings")
        writer.sheets["Management Findings"] = finding
        finding.hide_gridlines(2)
        finding.set_column("A:A", 36)
        finding.set_column("B:B", 94)
        finding.write("A1", "AUTOMATED MANAGEMENT FINDINGS", fmt_head)
        findings = [
            ("Cost-loaded budget", f'{stats["total"]:,.2f} / missing cost records: {stats["missing_cost"]}'),
            ("Approved BOQ variance", f'{stats["variance"]:,.2f}' if stats["variance"] is not None else "Not validated — provide target and resolve blanks"),
            ("QA flags", str(len(qa))),
            ("EVM verification", "Source PV, EV, AC supplied" if verified else "No valid timephased EVM; SPI and CPI withheld"),
            ("S-Curve validity", "Timephased EVM" if verified else "Indicative uniform-calendar-day allocation only" if curve_kind == "indicative" else "Unavailable"),
            ("Baseline integrity", "Reference dates are NOT proof of an approved baseline; verify P6 baseline assignment"),
            ("Scheduling engine", "Read-only analysis; does not recompute CPM, resource levelling or a delay claim"),
            ("Recommended next evidence", "Approved baseline, P6 snapshots by data date, cost-loaded PV/EV/AC series, verified actual costs"),
        ]
        for k, (label, value) in enumerate(findings, start=3):
            finding.write(k-1,0,label,fmt_label)
            finding.write(k-1,1,value,fmt_note)
            finding.set_row(k-1,32)
        # An actual Excel bar chart, not a screenshot/flattened image.
        if len(report["wbs"]):
            n = min(len(report["wbs"]), 12)
            # WBS sheet columns: A WBS code, B WBS name, C assignments, D activities, E budget.
            chart = wb.add_chart({"type": "bar"})
            chart.add_series({"name": "Budget (TZS)",
                              "categories": ["WBS Budget", 1, 0, n, 0],
                              "values": ["WBS Budget", 1, 4, n, 4],
                              "fill": {"color": teal}, "border": {"none": True}})
            chart.set_title({"name": "Top WBS budgets"})
            chart.set_x_axis({"num_format": '#,##0,,"m"', "major_gridlines": {"visible": True}})
            chart.set_y_axis({"reverse": True})
            chart.set_legend({"none": True})
            chart.set_chartarea({"border": {"none": True}})
            chart.set_size({"width": 880, "height": 390})
            ws.insert_chart("B18", chart, {"x_offset": 2, "y_offset": 4})
        if not cashflow.empty and len(cashflow) > 1:
            s = wb.add_chart({"type": "line"})
            cols = list(cashflow.columns)
            for cname, color in (("PV", "#4874C8"), ("EV", "#0A8B88"), ("AC", "#D79A37"),
                                 ("Cumulative Planned Spread", "#4874C8")):
                if cname not in cols or cashflow[cname].notna().sum() == 0:
                    continue
                index = cols.index(cname)
                s.add_series({"name": cname, "categories": ["S-Curve", 1, 0, len(cashflow), 0],
                              "values": ["S-Curve", 1, index, len(cashflow), index],
                              "line": {"color": color, "width": 2.5}})
            s.set_title({"name": "PV / EV / AC" if curve_kind == "verified" else "Indicative cost spread (not baseline PV)"})
            s.set_x_axis({"date_axis": True, "num_format": "mmm-yy"})
            s.set_y_axis({"num_format": '#,##0,,"m"'})
            s.set_chartarea({"border": {"none": True}})
            s.set_size({"width": 880, "height": 350})
            ws.insert_chart("B39", s, {"x_offset": 2, "y_offset": 5})
        ws.print_area("A1:N60" if not cashflow.empty else "A1:N38")
        ws.fit_to_pages(1, 2 if not cashflow.empty else 1)
        ws.set_landscape()
    return output.getvalue()
