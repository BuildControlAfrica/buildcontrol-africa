"""BuildControl Africa — online MVP for P6 resource-assignment cost QA.

No P6/BOQ project data is committed to the repository. Uploaded data is
processed in the active Streamlit session and not written to application files.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from engine import InvalidExport, read_export, rollups, summary, report_xlsx, safe_csv

HERE = Path(__file__).resolve().parent
st.set_page_config(page_title="BuildControl Africa | P6 Cost Control", page_icon="🏗️", layout="wide")
st.markdown(
    """
    <style>
        .block-container { max-width: 1350px; padding-top: 1.6rem; padding-bottom: 2rem; }
        h1, h2, h3 { color: #15314d; }
        [data-testid="stMetric"] { background: #f5f8fc; padding: .9rem 1.0rem;
            border-radius: .7rem; border: 1px solid #dce5f0; }
        [data-testid="stMetricLabel"] { font-weight: 650; }
        [data-testid="stSidebar"] { border-right: 1px solid #dce5f0; }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🏗️ BuildControl Africa")
st.caption("Primavera P6 → Cost Control Dashboard  |  Online MVP v1.0  |  Read-only analysis")

with st.sidebar:
    st.header("Project setup")
    mode = st.radio("Data source", ("Try demo", "Upload P6 Excel / CSV"), index=0)
    project_name = st.text_input("Project name", value="Demo Construction Project", max_chars=90)
    target = st.number_input(
        "Approved BOQ / IPA budget, excluding VAT (TZS)",
        min_value=0.0, value=0.0, step=1000000.0, format="%.2f",
        help="Enter a verified target. Leave at zero to skip reconciliation.",
    )
    st.divider()
    st.caption("An MVP for budget QA — not a Primavera scheduling engine, payment service or multi-user system.")
    st.warning("Only upload project files you have permission to process on cloud hosting.")

raw = None
name = None
if mode == "Try demo":
    raw = (HERE / "sample_demo.csv").read_bytes()
    name = "sample_demo.csv"
    st.info("Unaona data za mfano. Badilisha **Data source** kuwa **Upload P6 Excel / CSV** ili kutumia export yako.")
else:
    upload = st.file_uploader(
        "Upload Primavera P6 Resource Assignments export",
        type=("xlsx", "xlsm", "csv"),
        help="Export TASKRSRC from Primavera P6. Keep USERDATA sheet unchanged.",
    )
    if upload is None:
        st.info("Pakia Excel/CSV ya Resource Assignments kupata dashboard. Unaweza pia kujaribu demo kwanza.")
        st.stop()
    raw, name = upload.getvalue(), upload.name

try:
    df, warnings = read_export(raw, name)
except InvalidExport as exc:
    st.error(f"Import failed: {exc}")
    st.stop()
except Exception:
    st.error("Import failed: an unexpected parsing error occurred. Check the export format.")
    st.stop()

for w in warnings:
    st.warning(w)
missing_cost = int(df["Budgeted Cost"].isna().sum())
if missing_cost:
    st.error("Budget total is incomplete because some records have missing / invalid costs. Correct them before relying on reconciliation.")

status_options = sorted(df.loc[df["Activity Status"].ne(""), "Activity Status"].unique().tolist())
wbs_options = sorted(df.loc[df["WBS Name"].ne(""), "WBS Name"].unique().tolist())
filter_left, filter_right = st.columns((1, 2))
with filter_left:
    selected_status = st.multiselect("Activity status", status_options, default=status_options)
with filter_right:
    selected_wbs = st.multiselect("WBS name", wbs_options, placeholder="All WBS")

view = df
if status_options:
    view = view.loc[view["Activity Status"].isin(selected_status)]
if selected_wbs:
    view = view.loc[view["WBS Name"].isin(selected_wbs)]
if view.empty:
    st.info("No assignments match your filters.")
    st.stop()

stats = summary(view, target)
report = rollups(view)
full_view = ((not status_options) or (len(selected_status) == len(status_options))) and not selected_wbs

st.subheader("Executive overview")
columns = st.columns(4)
columns[0].metric("Budgeted cost (TZS)", f'{stats["total"]:,.2f}')
columns[1].metric("Activities with assignments", f'{stats["activities"]:,}')
columns[2].metric("Resource assignments", f'{stats["assignments"]:,}')
columns[3].metric("Zero-cost activities", f'{len(report["zero_activities"]):,}')

if target > 0:
    if full_view and not missing_cost:
        variance = stats["reconciliation_variance"]
        st.metric("P6 – approved target (TZS)", f"{variance:,.2f}")
        if abs(variance) > 1:
            st.warning("Budget variance exists: investigate allocations, missing assignments and BOQ mapping.")
        else:
            st.success("Budget reconciles to the approved target within TZS 1.")
    elif not full_view:
        st.info("Whole-project BOQ reconciliation is hidden while filters are active.")
    else:
        st.error("Reconciliation is disabled until invalid costs are resolved.")

st.subheader("WBS budget breakdown")
if not report["wbs"].empty:
    wbs_chart = report["wbs"].head(18).sort_values("Budgeted Cost").set_index("WBS Code")
    st.bar_chart(wbs_chart[["Budgeted Cost"]], horizontal=True, height=370)
st.dataframe(report["wbs"], use_container_width=True, hide_index=True,
             column_config={"Budgeted Cost": st.column_config.NumberColumn("Budgeted Cost (TZS)", format="%.2f")})

st.subheader("Cost-loading quality checks")
activity_tab, zero_tab, resource_tab, details_tab = st.tabs(
    ("Activity budgets", "Zero-cost activities", "Resources", "Data checks")
)
with activity_tab:
    st.dataframe(report["activities"], use_container_width=True, hide_index=True)
with zero_tab:
    if report["zero_activities"].empty:
        st.success("All activities visible in this resource assignment export have a nonzero total.")
    else:
        st.warning(f'{len(report["zero_activities"])} activities have zero total cost.')
        st.dataframe(report["zero_activities"], use_container_width=True, hide_index=True)
    st.caption("Activities without any resource assignment are not present in TASKRSRC. Upload an Activities export in a future version to detect those too.")
with resource_tab:
    st.dataframe(report["resources"], use_container_width=True, hide_index=True)
with details_tab:
    st.write(f'Missing / invalid cost records: **{stats["missing_cost"]:,}**')
    st.write(f'Zero-value resource assignments: **{stats["zero_assignments"]:,}**')
    st.write(f'Unique WBS codes: **{stats["wbs"]:,}**')
    st.caption("Total cost is the sum of Budgeted Cost in resource assignments; not Actual Cost, Earned Value or Remaining Cost.")

st.subheader("Download your report")
if missing_cost:
    st.caption("Report download is disabled while any amount is missing / invalid.")
else:
    xlsx = report_xlsx(report, stats, project_name)
    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "⬇ Download management report (.xlsx)", data=xlsx,
            file_name="BuildControl_Cost_Control_Report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            "⬇ Download activity budget (.csv)", data=safe_csv(report["activities"]),
            file_name="BuildControl_Activity_Budget.csv", mime="text/csv", use_container_width=True,
        )

st.divider()
st.caption("BuildControl Africa v1.0 • Source file is not modified • No P6 client data is included in the repository.")
