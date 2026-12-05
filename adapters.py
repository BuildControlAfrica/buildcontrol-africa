"""Safe file adapters for P6 XER/XML, MS Project XML/MPP, and Excel/CSV.

Source files are read in memory (MPP needs a temporary file for the MPXJ Java API).
No parsed data is written into the GitHub repository.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import xml.etree.ElementTree as StdET

import pandas as pd
from defusedxml import ElementTree as SafeET
from engine import InvalidExport, read_export, read_activities, read_cashflow, _read_table, _key


@dataclass
class ImportResult:
    source: str
    assignments: pd.DataFrame | None = None
    activities: pd.DataFrame | None = None
    cashflow: pd.DataFrame | None = None
    warnings: list[str] = field(default_factory=list)
    format_name: str = ""


def _str(v, default=""):
    return default if v is None else str(v).strip()


def _num(v):
    try:
        if v is None or not str(v).strip():
            return None
        return float(str(v).replace(",", "").replace("$", ""))
    except (ValueError, TypeError):
        return None


def _name(t):
    return str(t).rsplit("}", 1)[-1]


def _child(element, key, default=""):
    for child in element:
        if _name(child.tag).casefold() == key.casefold():
            return (child.text or "").strip()
    return default


def _find_children(element, key):
    return [c for c in element.iter() if _name(c.tag).casefold() == key.casefold()]


def _standard_activities(raw_rows):
    if not raw_rows:
        return None
    df = pd.DataFrame(raw_rows)
    for col in ["Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status", "Baseline Start", "Baseline Finish", "Current Start", "Current Finish", "Actual Start", "Actual Finish", "Activity % Complete", "Physical % Complete", "Total Float (hours)"]:
        if col not in df:
            df[col] = None
    for col in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status"):
        df[col] = df[col].fillna("").astype(str)
    df = df[df["Activity ID"].str.strip().ne("")].drop_duplicates("Activity ID").copy()
    for col in ("Baseline Start", "Baseline Finish", "Current Start", "Current Finish", "Actual Start", "Actual Finish"):
        df[col] = pd.to_datetime(df[col], errors="coerce").dt.normalize()
    for col in ("Activity % Complete", "Physical % Complete", "Total Float (hours)"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["Finish Variance (days)"] = (df["Current Finish"] - df["Baseline Finish"]).dt.days
    df["Start Variance (days)"] = (df["Current Start"] - df["Baseline Start"]).dt.days
    return df.reset_index(drop=True)


def _standard_assignments(raw_rows):
    if not raw_rows:
        return None
    df = pd.DataFrame(raw_rows)
    for col in ["Activity ID", "Activity Name", "Resource ID", "Resource Name", "WBS Code", "WBS Name", "Activity Status", "Budgeted Units", "Budgeted Cost", "Actual Cost", "Remaining Cost", "At Completion Cost", "Start", "Finish"]:
        if col not in df:
            df[col] = None
    for col in ("Activity ID", "Activity Name", "Resource ID", "Resource Name", "WBS Code", "WBS Name", "Activity Status"):
        df[col] = df[col].fillna("").astype(str)
    for col in ("Budgeted Units", "Budgeted Cost", "Actual Cost", "Remaining Cost", "At Completion Cost"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ("Start", "Finish"):
        df[col] = pd.to_datetime(df[col], errors="coerce").dt.normalize()
    return df.reset_index(drop=True)


def _decode_xer(raw):
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            t = raw.decode(encoding)
            if "%T\t" in t or "%T " in t:
                return t
        except UnicodeError:
            continue
    raise InvalidExport("XER haiwezi kusomeka; hakikisha ni Primavera P6 XER halali.")


def parse_xer(raw, filename="schedule.xer"):
    text = _decode_xer(raw)
    table, fields = None, []
    records = defaultdict(list)
    for line in text.splitlines():
        parts = line.rstrip("\r\n").split("\t")
        if parts[0] == "%T":
            table, fields = parts[1].upper() if len(parts)>1 else None, []
        elif parts[0] == "%F":
            fields = parts[1:]
        elif parts[0] == "%R" and table and fields:
            data = parts[1:]
            records[table].append(dict(zip(fields, data + [""] * max(0, len(fields)-len(data)))))
    if not records.get("TASK"):
        raise InvalidExport("XER haina TASK activities; export project schedule kamili kutoka Primavera P6.")
    wbs = {r.get("wbs_id", ""): r for r in records.get("PROJWBS", [])}
    by_id = {}
    acts = []
    for r in records["TASK"]:
        wi = wbs.get(r.get("wbs_id", ""), {})
        activity_id = r.get("task_code") or r.get("task_id")
        act = {
            "Activity ID": activity_id,
            "Activity Name": r.get("task_name", ""),
            "WBS Code": wi.get("wbs_short_name", r.get("wbs_id", "")),
            "WBS Name": wi.get("wbs_name", ""),
            "Activity Status": r.get("status_code", ""),
            "Baseline Start": r.get("target_start_date", ""),
            "Baseline Finish": r.get("target_end_date", ""),
            "Current Start": r.get("early_start_date") or r.get("start_date") or r.get("target_start_date", ""),
            "Current Finish": r.get("early_end_date") or r.get("end_date") or r.get("target_end_date", ""),
            "Actual Start": r.get("act_start_date", ""),
            "Actual Finish": r.get("act_end_date", ""),
            "Activity % Complete": r.get("complete_pct", ""),
            "Physical % Complete": r.get("phys_complete_pct", ""),
            "Total Float (hours)": r.get("total_float_hr_cnt", ""),
        }
        by_id[r.get("task_id", "")] = act
        acts.append(act)
    resource = {r.get("rsrc_id", ""): r.get("rsrc_name", "") for r in records.get("RSRC", [])}
    assigns = []
    for r in records.get("TASKRSRC", []):
        act = by_id.get(r.get("task_id", ""))
        if not act:
            continue
        assigns.append({
            "Activity ID": act["Activity ID"], "Activity Name": act["Activity Name"],
            "WBS Code": act["WBS Code"], "WBS Name": act["WBS Name"],
            "Activity Status": act["Activity Status"],
            "Resource ID": r.get("rsrc_id", "") or r.get("role_id", "") or "UNSPECIFIED",
            "Resource Name": resource.get(r.get("rsrc_id", ""), r.get("rsrc_id", "")),
            "Budgeted Units": _num(r.get("target_qty")),
            "Budgeted Cost": _num(r.get("target_cost")),
            "Actual Cost": _num(r.get("act_reg_cost")),
            "Remaining Cost": _num(r.get("remain_cost")),
            "Start": r.get("target_start_date") or act["Current Start"],
            "Finish": r.get("target_end_date") or act["Current Finish"],
        })
    warnings = []
    if not assigns:
        warnings.append("XER haina TASKRSRC cost assignments; budget report inaweza kuwa tupu. Export cost-loaded project.")
    else:
        warnings.append("XER: tarehe za target si lazima ziwe approved baseline; thibitisha baseline tofauti katika P6.")
    return ImportResult(filename, _standard_assignments(assigns), _standard_activities(acts), None, warnings, "Primavera P6 XER")


def parse_xml(raw, filename="schedule.xml"):
    try:
        root = SafeET.fromstring(raw)
    except Exception as e:
        raise InvalidExport(f"XML halali haijasomeka: {str(e)[:120]}") from e
    msproject = _name(root.tag).casefold() == "project" and bool(_find_children(root, "Tasks"))
    if msproject:
        return _parse_msp_xml(root, filename)
    return _parse_p6_xml(root, filename)


def _parse_msp_xml(root, filename):
    # MSPDI: summary tasks (and ID 0 project summary) are excluded to prevent cost double counting.
    tasks, assignments = [], []
    task_by_uid = {}
    for node in _find_children(root, "Task"):
        uid = _child(node, "UID")
        if not uid or uid == "0" or _child(node, "Summary") in ("1", "true", "True"):
            continue
        task = {
            "Activity ID": uid, "Activity Name": _child(node, "Name") or f"Task {uid}",
            "WBS Code": _child(node, "WBS") or _child(node, "OutlineNumber"),
            "WBS Name": _child(node, "WBS") or _child(node, "OutlineNumber"),
            "Activity Status": "", "Baseline Start": "", "Baseline Finish": "",
            "Current Start": _child(node, "Start"), "Current Finish": _child(node, "Finish"),
            "Actual Start": _child(node, "ActualStart"), "Actual Finish": _child(node, "ActualFinish"),
            "Activity % Complete": _child(node, "PercentComplete"),
        }
        baselines = [x for x in node if _name(x.tag) == "Baseline"]
        if baselines:
            task["Baseline Start"] = _child(baselines[0], "Start")
            task["Baseline Finish"] = _child(baselines[0], "Finish")
        task_by_uid[uid] = (task, _num(_child(node, "Cost")), _num(_child(node, "ActualCost")))
        tasks.append(task)
    assigned_uids = set()
    for node in _find_children(root, "Assignment"):
        uid = _child(node, "TaskUID")
        if uid not in task_by_uid:
            continue
        task, _, _ = task_by_uid[uid]
        assigned_uids.add(uid)
        assignments.append({**{k: task.get(k) for k in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status")},
            "Resource ID": _child(node, "ResourceUID") or "MSP-UNASSIGNED",
            "Resource Name": _child(node, "ResourceUID") or "Unassigned",
            "Budgeted Cost": _num(_child(node, "Cost")),
            "Actual Cost": _num(_child(node, "ActualCost")),
            "Start": task["Current Start"], "Finish": task["Current Finish"]})
    for uid, (task, cost, actual) in task_by_uid.items():
        linked = [r for r in assignments if r["Activity ID"] == uid]
        assigned_cost = sum(r["Budgeted Cost"] or 0 for r in linked)
        assigned_actual = sum(r["Actual Cost"] or 0 for r in linked)
        residual = (cost - assigned_cost) if cost is not None else None
        residual_ac = (actual - assigned_actual) if actual is not None else None
        if uid not in assigned_uids or (residual is not None and abs(residual) > 0.01):
            assignments.append({**{k: task.get(k) for k in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status")},
                "Resource ID": "MSP-FIXED-COST", "Resource Name": "Task cost not covered by resource assignments",
                "Budgeted Cost": residual, "Actual Cost": residual_ac,
                "Start": task["Current Start"], "Finish": task["Current Finish"]})
    warnings = ["MS Project: Cost is imported task/resource cost (not independently verified BAC).", "MS Project XML does not provide historical timephased PV/EV/AC in this import; attach periodized EVM data for S-Curve."]
    return ImportResult(filename, _standard_assignments(assignments), _standard_activities(tasks), None, warnings, "MS Project XML")


def _parse_p6_xml(root, filename):
    acts, assigns = [], []
    by_id = {}
    for node in _find_children(root, "Activity"):
        aid = _child(node, "Id") or _child(node, "ActivityId") or _child(node, "Code") or _child(node, "ObjectId")
        if not aid:
            continue
        act = {
            "Activity ID": aid, "Activity Name": _child(node, "Name"),
            "WBS Code": _child(node, "WBSCode") or _child(node, "WBSObjectId"),
            "WBS Name": _child(node, "WBSName"), "Activity Status": _child(node, "Status"),
            "Baseline Start": _child(node, "PlannedStartDate"), "Baseline Finish": _child(node, "PlannedFinishDate"),
            "Current Start": _child(node, "StartDate"), "Current Finish": _child(node, "FinishDate"),
            "Actual Start": _child(node, "ActualStartDate"), "Actual Finish": _child(node, "ActualFinishDate"),
            "Activity % Complete": _child(node, "PercentComplete"), "Physical % Complete": _child(node, "PhysicalPercentComplete"),
            "Total Float (hours)": _child(node, "TotalFloat"),
        }
        acts.append(act)
        by_id[_child(node, "ObjectId") or aid] = act
        by_id[aid] = act
    for node in _find_children(root, "ResourceAssignment"):
        aid = _child(node, "ActivityObjectId") or _child(node, "ActivityId")
        act = by_id.get(aid)
        if not act:
            continue
        p6_cost = _num(_child(node, "PlannedCost"))
        if p6_cost is None: p6_cost = _num(_child(node, "BudgetedCost"))
        assigns.append({**{k: act[k] for k in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status")},
            "Resource ID": _child(node, "ResourceObjectId") or _child(node, "RoleObjectId") or "P6-RSRC",
            "Resource Name": _child(node, "ResourceName"),
            "Budgeted Cost": p6_cost,
            "Actual Cost": _num(_child(node, "ActualCost")),
            "Remaining Cost": _num(_child(node, "RemainingCost")),
            "Start": _child(node, "StartDate") or act["Current Start"],
            "Finish": _child(node, "FinishDate") or act["Current Finish"]})
    if not acts:
        raise InvalidExport("XML sio P6 Activity XML wala Microsoft Project MSPDI XML inayotambulika.")
    warnings = ["P6 XML imported: activity target/planned dates are not proof of an approved baseline."]
    if not assigns:
        warnings.append("P6 XML haijajumuisha ResourceAssignments; cost analysis inahitaji cost-loaded file.")
    return ImportResult(filename, _standard_assignments(assigns), _standard_activities(acts), None, warnings, "Primavera P6 XML")


def parse_mpp(raw, filename="project.mpp"):
    # MPXJ 16+ integrates with JPype and runs against Java; included as optional app dependency.
    try:
        import jpype
        import mpxj  # noqa: F401 — makes org.mpxj classes available to JPype
        if not jpype.isJVMStarted():
            jpype.startJVM(convertStrings=True)
        from org.mpxj.reader import UniversalProjectReader
    except Exception as exc:
        raise InvalidExport("MPP parser unavailable: Streamlit needs MPXJ + Java installed. Alternative: export MS Project to XML.") from exc
    rows, assignments = [], []
    def jget(obj, method):
        try:
            v = getattr(obj, method)()
            return None if v is None else str(v)
        except Exception:
            return None
    with TemporaryDirectory() as folder:
        path = Path(folder) / (Path(filename).name or "schedule.mpp")
        path.write_bytes(raw)
        try:
            project = UniversalProjectReader().read(str(path))
            if project is None:
                raise ValueError("MPXJ returned an empty project")
            for task in project.getTasks():
                uid = jget(task, "getUniqueID")
                if not uid or uid == "0" or jget(task, "getSummary") in ("True", "true"):
                    continue
                entry = {
                    "Activity ID": uid, "Activity Name": jget(task, "getName") or f"Task {uid}",
                    "WBS Code": jget(task, "getWBS") or jget(task, "getOutlineNumber") or "",
                    "WBS Name": jget(task, "getWBS") or "",
                    "Activity Status": "", "Baseline Start": jget(task, "getBaselineStart"),
                    "Baseline Finish": jget(task, "getBaselineFinish"),
                    "Current Start": jget(task, "getStart"), "Current Finish": jget(task, "getFinish"),
                    "Actual Start": jget(task, "getActualStart"), "Actual Finish": jget(task, "getActualFinish"),
                    "Activity % Complete": jget(task, "getPercentageComplete"),
                }
                rows.append(entry)
                assigned = False
                try:
                    items = task.getResourceAssignments()
                    for idx, assignment in enumerate(items):
                        assigned = True
                        resource = assignment.getResource()
                        assignments.append({**{k: entry[k] for k in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status")},
                            "Resource ID": jget(resource, "getUniqueID") if resource else f"MSP-{idx}",
                            "Resource Name": jget(resource, "getName") if resource else "Unassigned",
                            "Budgeted Cost": _num(jget(assignment, "getCost")),
                            "Actual Cost": _num(jget(assignment, "getActualCost")),
                            "Start": entry["Current Start"], "Finish": entry["Current Finish"]})
                except Exception:
                    pass
                tot_cost = _num(jget(task, "getCost"))
                tot_actual = _num(jget(task, "getActualCost"))
                linked = [r for r in assignments if r["Activity ID"] == uid]
                delta = (tot_cost - sum(r["Budgeted Cost"] or 0 for r in linked)) if tot_cost is not None else None
                delta_act = (tot_actual - sum(r["Actual Cost"] or 0 for r in linked)) if tot_actual is not None else None
                if not assigned or (delta is not None and abs(delta)>0.01):
                    assignments.append({**{k: entry[k] for k in ("Activity ID", "Activity Name", "WBS Code", "WBS Name", "Activity Status")},
                        "Resource ID": "MSP-FIXED-COST", "Resource Name": "Task cost not covered by assignments",
                        "Budgeted Cost": delta,
                        "Actual Cost": delta_act,
                        "Start": entry["Current Start"], "Finish": entry["Current Finish"]})
        except InvalidExport:
            raise
        except Exception as exc:
            raise InvalidExport(f"MPP read failed: {str(exc)[:180]}") from exc
    if not rows:
        raise InvalidExport("MPP file haina tasks zinazotambulika.")
    return ImportResult(filename, _standard_assignments(assignments), _standard_activities(rows), None,
                        ["MPP: imported task/assignment cost, not guaranteed approved BAC.", "Upload timephased PV/EV/AC separately for validated EVM trends."], "MS Project MPP (MPXJ)")


def load_any(raw, filename):
    if len(raw) > 70 * 1024 * 1024:
        raise InvalidExport("File exceeds 70 MB. Export smaller chunks.")
    ext = Path(filename).suffix.lower()
    if ext == ".xer":
        return parse_xer(raw, filename)
    if ext in (".xml", ".mspdi"):
        return parse_xml(raw, filename)
    if ext in (".mpp", ".mpx"):
        return parse_mpp(raw, filename)
    if ext not in (".xlsx", ".xlsm", ".csv"):
        raise InvalidExport("Supported formats: .xlsx, .xlsm, .csv, .xer, .xml, .mpp, .mpx")
    # Probe all three kinds, not only resource assignments. An existing custom spreadsheet
    # can be classified automatically if its column names match one accepted schema.
    errors = []
    try:
        frame, warn = read_export(raw, filename)
        result = ImportResult(filename, assignments=frame, warnings=warn, format_name="Excel/CSV P6 Assignments")
        if ext in (".xlsx", ".xlsm"):
            try:
                sheets = pd.ExcelFile(BytesIO(raw)).sheet_names
                if any(x.casefold() in ("activities", "task", "p6 activities") for x in sheets):
                    result.activities = read_activities(raw, filename)
                if any(x.casefold() in ("cashflow", "pv_ev_ac", "s-curve", "s curve") for x in sheets):
                    result.cashflow = read_cashflow(raw, filename, cumulative=False)
            except InvalidExport as exc:
                result.warnings.append(f"Extra Excel tab not parsed: {exc}")
        return result
    except InvalidExport as exc:
        errors.append(str(exc))
    try:
        frame = read_cashflow(raw, filename, cumulative=False)
        return ImportResult(filename, cashflow=frame, format_name="Timephased EVM Excel/CSV")
    except InvalidExport as exc:
        errors.append(str(exc))
    try:
        frame = read_activities(raw, filename)
        return ImportResult(filename, activities=frame, format_name="Activities Excel/CSV")
    except InvalidExport as exc:
        errors.append(str(exc))
    # Generic user-defined task/cost table. Generated IDs are explicitly identified.
    try:
        generic = _read_table(raw, filename)
        columns = {_key(c): c for c in generic.columns}
        def get(*alias):
            return next((columns[_key(a)] for a in alias if _key(a) in columns), None)
        cost = get("Budget", "Budgeted Cost", "Planned Cost", "Task Cost", "Cost", "Contract Amount", "Total Budget")
        desc = get("Activity Name", "Task Name", "Activity", "Task", "Description", "Item", "Work Description")
        if cost and desc:
            idcol = get("Activity ID", "Task ID", "ID", "Code")
            wbscol = get("WBS", "WBS Code", "Category", "Work Package", "Discipline")
            ids = generic[idcol].fillna("").astype(str) if idcol else pd.Series([f"ROW-{i+1:05d}" for i in range(len(generic))])
            wbs = generic[wbscol].fillna("").astype(str) if wbscol else pd.Series(["GENERAL"]*len(generic))
            data = pd.DataFrame({"Activity ID": ids,"Activity Name":generic[desc],
                   "WBS Code": wbs,"WBS Name":wbs,"Activity Status":"",
                   "Resource ID":"GEN-COST","Resource Name":"Imported cost",
                   "Budgeted Cost":pd.to_numeric(generic[cost].astype(str).str.replace(",", ""),errors="coerce")})
            for from_col,to_col in [(get("Start", "Planned Start"),"Start"),(get("Finish", "Planned Finish"),"Finish"),
                                    (get("Actual Cost","Cost to Date"),"Actual Cost")]:
                if from_col: data[to_col]=generic[from_col]
            out = _standard_assignments(data.to_dict("records"))
            warn = ["Generic cost table: 'Budgeted Cost' is imported as provided; this is not independently verified BAC."]
            if not idcol: warn.append("No Activity ID column: ROW-00001 style IDs were generated for audit only.")
            if not wbscol: warn.append("No WBS column: all costs grouped under GENERAL.")
            return ImportResult(filename, assignments=out, warnings=warn, format_name="Generic cost Excel/CSV")
    except Exception:
        pass
    raise InvalidExport("Unknown layout. Use Activity/Task Name + Cost/Budget, Resource Assignments, Activities, or EVM Date/PV/EV/AC. " + "; ".join(errors)[:250])
