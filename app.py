"""BuildControl Africa | Professional online project-controls dashboard.

P6 Resource Assignments, Primavera XER/XML, MS Project MPP/XML and generic
Excel/CSV. Every downloaded report is new; source uploads are not modified.
EVM indicators are generated ONLY when verifiable timephased PV/EV/AC is present.
"""
from __future__ import annotations

from pathlib import Path
import hashlib
from types import SimpleNamespace
import html
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from adapters import load_any, ImportResult
from portal import (nav_bar, auth_guard, is_configured, user_profile, project_selector,
                    saved_project_files, get_saved_file, save_files_to_project,
                    home_page, projects_page, pricing_page, about_page, contact_page,
                    account_page, admin_page, auth_panel, parse_pdf, pdf_summary_report)
from engine import InvalidExport, read_cashflow, rollups, summary, issues, indicative_curve, earned_metrics, excel_report, safe_csv

st.set_page_config(page_title="BuildControl Africa | Project Intelligence", page_icon="🏗️", layout="wide", initial_sidebar_state="expanded")

NAVY, TEAL, BLUE, GOLD = "#142840", "#0D9488", "#4263C7", "#E49D30"
st.markdown("""
<style>
  .stApp { background:#f5f7fb; }
  .block-container { max-width:1480px; padding:2rem 2.2rem 4rem; }
  [data-testid="stSidebar"] { background:#101f34 !important; }
  [data-testid="stSidebar"] * {color:#e9f0fa;}
  [data-testid="stSidebar"] input {background:#ffffff!important;color:#15263d!important;}
  [data-testid="stSidebar"] [data-testid="stFileUploader"] {background:#182b45;border-radius:12px;padding:10px;}
  [data-testid="stSidebar"] [data-testid="stFileUploader"] small {color:#d5dfeb!important;}
  [data-testid="stMetric"]{background:#ffffff; border:1px solid #dce6f0; border-top:3px solid #0d9488;
       border-radius:14px; padding:1.0rem 1.1rem; box-shadow:0 3px 18px rgba(15,29,50,.045);}
  [data-testid="stMetricLabel"]{color:#63738b!important;font-size:.82rem!important; font-weight:700!important;}
  [data-testid="stMetricValue"]{color:#142840!important;font-size:1.55rem!important;}
  [data-testid="stTabs"] [role="tab"]{font-weight:750;}
  .hero{background:linear-gradient(114deg,#0c1f34,#143c57 65%,#087f82);padding:28px 32px;
        border-radius:18px;color:white;box-shadow:0 12px 32px rgba(19,46,70,.15);margin-bottom:22px;}
  .hero .eyebrow{font-size:12px;letter-spacing:2.2px;font-weight:700;color:#7ee3db;}
  .hero h1{color:#ffffff!important;font-size:2.35rem!important;letter-spacing:-.8px;margin:6px 0;}
  .hero p{color:#d2e2eb;margin:6px 0;font-size:15px;}
  .pill{display:inline-block;padding:4px 12px;background:rgba(255,255,255,.13);border-radius:40px;
        color:#e3f8f7;font-size:12px;margin-top:9px;margin-right:7px;}
  .sectiontitle{font-size:1.25rem;font-weight:800;color:#142840;margin:14px 0;}
  .helper{font-size:12px;color:#64748b;}
  .nothing{background:white;padding:35px;border:1px dashed #b7c9d6;border-radius:16px;text-align:center;color:#31465d;}
  h2,h3{color:#172d45!important;}
  div[data-testid="stAlert"]{border-radius:12px;}
  /* Commercial shell: visible high-contrast navigation and predictable controls */
  [data-testid="stSidebar"] {min-width:288px !important;}
  [data-testid="stSidebar"] [data-testid="stButton"] button {justify-content:flex-start; border-color:#314765;}
  [data-testid="stSidebar"] button[kind="primary"] {background:#0c8b87!important; color:white!important;}
  [data-testid="stSidebar"] [data-testid="stButton"] button span {color:inherit!important;}
  [data-testid="stFileUploader"] {border-radius:14px;}
  .stButton button {border-radius:10px;}
  p, [data-testid="stMarkdownContainer"] {overflow-wrap:break-word;}

</style>
""", unsafe_allow_html=True)

page = nav_bar()

st.markdown('''<div class="hero"><div class="eyebrow">PROJECT INTELLIGENCE PLATFORM</div>
<h1>🏗️ BuildControl Africa</h1>
<p>From raw project files to executive decisions. Upload your schedule, cost data and EVM records — generate professional dashboards and management-ready Excel reports.</p>
<span class="pill">PRIMAVERA P6</span><span class="pill">MS PROJECT</span>
<span class="pill">EARNED VALUE</span><span class="pill">AUTO EXCEL REPORTS</span></div>''', unsafe_allow_html=True)

if page == 'Home':
    home_page()
    st.stop()
if page == 'My Projects':
    projects_page()
    st.stop()
if page == 'Pricing':
    pricing_page()
    st.stop()
if page == 'About Us':
    about_page()
    st.stop()
if page == 'Contact':
    contact_page()
    st.stop()
if page == 'Account':
    account_page()
    st.stop()
if page == 'Admin':
    admin_page()
    st.stop()

st.markdown('## Project workspace')
if not auth_guard():
    st.stop()

with st.sidebar:
    st.markdown("### ⚙️ Project workspace")
    st.caption("One project • multiple supporting files")
    project_name = st.text_input("Project name", value="New Construction Project", max_chars=100)
    currency = st.selectbox("Reporting currency", ["TZS", "USD", "KES", "UGX", "EUR", "GBP"], index=0)
    target = st.number_input("Approved BOQ / BAC target (optional)", value=0.0, min_value=0.0, step=1_000_000.0, format="%.2f", help="Optional reference amount for budget comparison. This is NOT a statement about whether your schedule has been approved.")
    project = project_selector() if user_profile() else None
    st.markdown("#### ① Upload project data")
    uploaded = st.file_uploader("P6 / MS Project / Excel / CSV / PDF", type=["xlsx", "xlsm", "csv", "xer", "xml", "mpp", "mpx", "pdf"],
                                accept_multiple_files=True, help="Add schedule + resource assignments + timephased PV/EV/AC file to unlock all analyses.")
    cumulative = st.checkbox("EVM spreadsheet values are cumulative", value=False,
                             help="Untick if PV, EV and AC are period (monthly/weekly) amounts.")
    if project and uploaded:
        if st.button('🔐 Save uploaded files in private project',use_container_width=True):
            with st.spinner('Saving files to private storage...'):
                saved, failed = save_files_to_project(uploaded, project['id'])
            if saved:
                st.success(f'{saved} file(s) saved under your project.')
            for msg in failed:
                st.error(msg)
    if project:
        if st.session_state.get('bca_loaded_project') != project['id']:
            st.session_state['bca_loaded_project'] = project['id']
            st.session_state.pop('bca_saved_raw',None)
        try:
            options=saved_project_files(project['id'])
            chosen=st.multiselect('Previously saved files',options,format_func=lambda x: x['original_name'])
            if chosen and st.button('Load selected saved files',use_container_width=True):
                loaded=[]
                with st.spinner('Reading secured project files...'):
                    for record in chosen:
                        data,name=get_saved_file(record)
                        loaded.append((name,data))
                st.session_state['bca_saved_raw']=loaded
                st.success(f'{len(loaded)} files ready for analysis.')
        except Exception:
            st.warning('Private file list unavailable; verify your database RLS and Storage policies.')
    st.divider()
    st.caption('Project data is processed in this session. Private saving requires a configured Supabase database and per-user Storage rules. Do not submit unauthorized employer data.')

if not uploaded and not st.session_state.get('bca_saved_raw'):
    st.markdown('''<div class="nothing"><h2>Upload files to start your first real project</h2>
    <p>Excel / CSV · Primavera <b>.xer</b> / <b>.xml</b> · Microsoft Project <b>.mpp</b> / <b>.xml</b> · searchable PDF</p>
    <p>We do not start with fabricated demo KPIs. Your reports are generated from your own input.</p></div>''', unsafe_allow_html=True)
    st.markdown("### What BuildControl Africa generates automatically")
    a,b,c = st.columns(3)
    a.info("**Cost Intelligence**\n\nBudget rollups by WBS, activity and resource; missing cost and BOQ reconciliation.")
    b.info("**Earned Value**\n\nPV, EV, AC, SPI, CPI, SV, CV and timephased S-Curve when source data exists.")
    c.info("**Management Pack**\n\nExcel Dashboard first sheet, editable Excel charts, findings, and supporting registers.")
    st.stop()

results, errors, pdf_docs = [], [], []
items=list(uploaded or [])
for name,raw in st.session_state.get('bca_saved_raw',[]):
    items.append(SimpleNamespace(name=name, getvalue=lambda b=raw: b, size=len(raw)))
if len(items)>12:
    st.error('For reliability, analyze up to 12 files per session. Split large packages.')
    st.stop()
if sum(x.size for x in items) > 100*1024*1024:
    st.error('Files exceed the combined 100 MB processing limit. Upload smaller batches.')
    st.stop()
store=st.session_state.setdefault('bca_import_cache',{})
new_imports=0
progress=st.progress(0,text='Starting project import...')
for idx,item in enumerate(items):
    try:
        raw=item.getvalue()
        key=hashlib.sha256(raw).hexdigest()+':'+item.name+':'+str(cumulative)+':'+str(user_profile())
        if key in store:
            result, pdfdoc=store[key]
        elif item.name.lower().endswith('.pdf'):
            new_imports+=1
            pdfdoc=parse_pdf(raw,item.name)
            result=ImportResult(source=item.name,warnings=['PDF imported as supporting evidence only; EVM data must be provided as structured values.'],format_name='PDF evidence')
            store[key]=(result,pdfdoc)
        else:
            new_imports+=1
            result=load_any(raw,item.name)
            if result.cashflow is not None and item.name.lower().endswith(('.xlsx','.xlsm','.csv')) and cumulative:
                result.cashflow=read_cashflow(raw,item.name,cumulative=True)
            pdfdoc=None
            store[key]=(result,pdfdoc)
        results.append(result)
        if pdfdoc:
            pdf_docs.append(pdfdoc)
    except Exception as exc:
        errors.append(f'{item.name}: {str(exc)[:190]}')
    progress.progress((idx+1)/len(items),text=f'Processed {idx+1} of {len(items)} file(s)')
progress.empty()
if new_imports and user_profile() and is_configured():
    try:
        from portal import client
        client().table('usage_events').insert({
            'owner_id':user_profile()['id'],
            'project_id':project['id'] if project else None,
            'event_type':'analysis',
            'files_count':new_imports,
            'bytes_processed':sum(x.size for x in items),
        }).execute()
    except Exception:
        st.caption('Usage telemetry is not yet connected; analysis results remain available.')
if len(store)>16:
    # Limit per-session memory consumption. No cross-user global cache.
    for old_key in list(store)[:-12]:
        store.pop(old_key,None)
for error in errors:
    st.error(error)
if not results:
    st.stop()
if pdf_docs:
    with st.expander(f'📄 PDF document review ({len(pdf_docs)} files)',expanded=False):
        for doc in pdf_docs:
            st.markdown(f'**{doc["filename"]}** · {doc["pages"]} pages · {doc["text_chars"]:,} extracted characters')
            st.write('Detected planning/EVM terms:',', '.join(doc['labels']) or 'none')
            if doc['scanned_pages']:
                st.warning(f'{doc["scanned_pages"]} page(s) contain little searchable text. Scanned PDFs need OCR before reliable extraction.')
            st.caption(doc['warning'])
            st.text_area(f'Text excerpt — {doc["filename"]}',doc['text_excerpt'][:3000],height=150)

cost_sources = [r for r in results if r.assignments is not None and not r.assignments.empty]
activity_sources = [r for r in results if r.activities is not None and not r.activities.empty]
curve_sources = [r for r in results if r.cashflow is not None and not r.cashflow.empty]

s1,s2,s3 = st.columns(3)
with s1:
    source = st.selectbox("Cost data", cost_sources, format_func=lambda r: f"{r.source}  ·  {len(r.assignments):,} rows") if cost_sources else None
with s2:
    schedule_source = st.selectbox("Schedule activities", [None] + activity_sources,
        format_func=lambda r: "No activities file" if r is None else f"{r.source} · {len(r.activities):,} tasks") if activity_sources else None
with s3:
    evm_source = st.selectbox("PV / EV / AC time series", [None] + curve_sources,
        format_func=lambda r: "Not supplied" if r is None else f"{r.source} · {len(r.cashflow):,} periods") if curve_sources else None

if len(cost_sources)>1:
    st.info("Multiple cost sources detected. Choose ONE above to avoid double-counting overlapping budgets.")
if source:
    df = source.assignments.copy()
else:
    df = pd.DataFrame(columns=["Activity ID", "Activity Name", "Resource ID", "Resource Name", "WBS Code", "WBS Name", "Activity Status", "Budgeted Units", "Budgeted Cost", "Actual Cost", "Remaining Cost", "Start", "Finish"])
activities = schedule_source.activities.copy() if schedule_source else (source.activities.copy() if source and source.activities is not None else None)
cashflow = evm_source.cashflow.copy() if evm_source else (source.cashflow.copy() if source and source.cashflow is not None else pd.DataFrame())

for r in results:
    for warning in r.warnings:
        with st.expander(f"⚠️ {r.source} — import note", expanded=False):
            st.warning(warning)

view = df
if not df.empty:
    names = sorted({str(x) for x in df["WBS Name"].dropna().unique() if str(x).strip()})
    chosen = st.multiselect("Filter website charts by WBS (downloads still include the entire project)", names)
    if chosen:
        view = df[df["WBS Name"].isin(chosen)].copy()
else:
    chosen = []

stats = summary(df, target)
report = rollups(df) if not df.empty else None
qa = issues(df, activities) if not df.empty else pd.DataFrame(columns=["Issue", "Priority", "Activity ID", "WBS", "Detail", "Budget (TZS)"])
evm = earned_metrics(cashflow)
PV,EV,AC = evm["PV"],evm["EV"],evm["AC"]
not_available = "—"
fmt = lambda value: not_available if value is None or pd.isna(value) else f"{value:,.2f}"

st.caption(f"Loaded: {len(results)} file(s) | Cost assignments: {len(df):,} | Schedule activities: {0 if activities is None else len(activities):,} | EVM periods: {len(cashflow):,}")

t_overview, t_evm, t_schedule, t_cost, t_report = st.tabs(["📊 Executive", "📈 EVM & S-Curve", "🗓️ Schedule", "💰 Cost & Audit", "📥 Reports: Excel + PDF"])

with t_overview:
    st.markdown('<div class="sectiontitle">Executive performance dashboard</div>', unsafe_allow_html=True)
    a,b,c,d = st.columns(4)
    a.metric(f"Cost loaded ({currency})", fmt(stats["total"]) if not df.empty else "N/A")
    b.metric("Tasks tracked", f"{len(activities):,}" if activities is not None else f'{stats["activities"]:,}')
    c.metric("EVM SPI", fmt(evm["SPI"]))
    d.metric("EVM CPI", fmt(evm["CPI"]))
    if not df.empty:
        a,b,c,d=st.columns(4)
        a.metric("WBS cost groups", f'{stats["wbs"]:,}')
        b.metric("Resource assignments", f'{stats["assignments"]:,}')
        c.metric("Cost QA findings", f"{len(qa):,}")
        d.metric("Budget variance vs BOQ", fmt(stats["variance"]) if stats["variance"] is not None else "N/A")
        if stats["missing_cost"]:
            st.error(f'{stats["missing_cost"]} budget records are blank/invalid; summed budget is incomplete.')
        if report is not None and not report["wbs"].empty:
            sub = view.groupby(["WBS Code", "WBS Name"], as_index=False)["Budgeted Cost"].sum().nlargest(16,"Budgeted Cost").sort_values("Budgeted Cost")
            fig=px.bar(sub, x="Budgeted Cost", y="WBS Name", orientation="h", color_discrete_sequence=[TEAL],
                      title="Cost distribution across work breakdown")
            fig.update_layout(height=max(300,min(680,70+len(sub)*34)), paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", font_color=NAVY, margin=dict(l=10,r=18,t=55,b=8))
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No cost source. Upload Resource Assignments or a cost-loaded project to activate budget analysis.")
    if activities is not None:
        with st.expander("Project schedule summary", expanded=True):
            sl=activities["Finish Variance (days)"].dropna()
            a,b,c=st.columns(3)
            a.metric("Finish dates later than reference", f"{int((sl>0).sum()):,}")
            b.metric("Negative float activities", f"{int(activities['Total Float (hours)'].lt(0).sum()):,}")
            c.metric("Finish variance data coverage", f"{len(sl):,} / {len(activities):,}")
            st.caption("Dates marked baseline/reference should be independently verified as the approved baseline before interpreting contractual delays.")

with t_evm:
    st.markdown('<div class="sectiontitle">Earned Value Management</div>', unsafe_allow_html=True)
    a,b,c,d=st.columns(4)
    a.metric(f"PV ({currency})",fmt(PV))
    b.metric(f"EV ({currency})",fmt(EV))
    c.metric(f"AC ({currency})",fmt(AC))
    d.metric("Schedule Variance SV",fmt(evm["SV"]))
    a,b,c,d=st.columns(4)
    a.metric("SPI = EV / PV",fmt(evm["SPI"]))
    b.metric("CPI = EV / AC",fmt(evm["CPI"]))
    c.metric("Cost Variance CV",fmt(evm["CV"]))
    bac = target if target > 0 else (float(stats["total"]) if stats["missing_cost"] == 0 and not df.empty else None)
    eac = bac / evm["CPI"] if bac is not None and evm["CPI"] and evm["CPI"] > 0 else None
    d.metric(f"Indicative EAC ({currency})", fmt(eac))
    if len(cashflow)>0:
        melted=cashflow.melt(id_vars="Date", value_vars=[x for x in ("PV","EV","AC") if x in cashflow],var_name="Metric",value_name="Cumulative value").dropna()
        fig=px.line(melted, x="Date",y="Cumulative value",color="Metric", markers=True,
           color_discrete_map={"PV":BLUE,"EV":TEAL,"AC":GOLD}, title="Earned Value S-Curve — cumulative PV / EV / AC")
        fig.update_layout(height=430, paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", font_color=NAVY, legend=dict(orientation="h",y=1.05))
        st.plotly_chart(fig,use_container_width=True)
        st.dataframe(cashflow, use_container_width=True, hide_index=True)
        if eac is not None:
            st.caption("EAC = BAC / CPI is a simple scenario estimate, not a schedule-driven completion forecast.")
    else:
        st.warning("EVM trends cannot be calculated from budget or status alone. Add a timephased Excel/CSV with columns Date, PV, EV, AC (weekly or monthly).")
        if not df.empty:
            indicative, excluded=indicative_curve(df)
            if not indicative.empty:
                fig=px.line(indicative,x="Date",y="Cumulative Planned Spread",title="Indicative budget spread (NOT baseline PV)",markers=True,
                            color_discrete_sequence=[BLUE])
                fig.update_layout(height=380,paper_bgcolor="#ffffff",plot_bgcolor="#ffffff",font_color=NAVY)
                st.plotly_chart(fig,use_container_width=True)
                st.caption(f"Simple equal-calendar-day budget spread from dates in export. Excluded budget: {excluded:,.2f} {currency}. Not an approved P6 baseline or EVM S-curve.")

with t_schedule:
    st.markdown('<div class="sectiontitle">Schedule performance & variances</div>', unsafe_allow_html=True)
    if activities is None:
        st.info("Upload Primavera .xer/.xml, MS Project .mpp/.xml, or an Activities Excel/CSV to see schedule KPIs.")
    else:
        s=activities.copy()
        a,b,c,d=st.columns(4)
        a.metric("Activities",f"{len(s):,}")
        b.metric("Negative float",f"{int(s['Total Float (hours)'].lt(0).sum()):,}")
        c.metric("Finish variance > 0",f"{int(s['Finish Variance (days)'].gt(0).sum()):,}")
        d.metric("Current finish available",f"{int(s['Current Finish'].notna().sum()):,}")
        plotted=s.dropna(subset=["Finish Variance (days)"]).nlargest(20,"Finish Variance (days)")
        if not plotted.empty:
            fig=px.bar(plotted.sort_values("Finish Variance (days)"), x="Finish Variance (days)",y="Activity Name",orientation="h",
                       color_discrete_sequence=[GOLD],title="Largest finish variances vs reference dates (calendar days)")
            fig.update_layout(height=max(350,min(750,80+len(plotted)*31)),paper_bgcolor="#ffffff",plot_bgcolor="#ffffff",font_color=NAVY)
            st.plotly_chart(fig,use_container_width=True)
        st.dataframe(s,use_container_width=True,hide_index=True)
        st.caption("Float is imported, not recalculated; this app is not a replacement for P6 CPM scheduling.")

with t_cost:
    st.markdown('<div class="sectiontitle">Budget reconciliation and activity audit</div>', unsafe_allow_html=True)
    if report is None:
        st.info("Budget data not supplied.")
    else:
        if target > 0:
            if stats["variance"] is None:
                st.error("Cannot reconcile against BOQ: some costs are missing or invalid.")
            else:
                st.metric("P6 budget minus approved BOQ", f'{stats["variance"]:,.2f} {currency}')
        q,w,a,r=st.tabs(["QA findings","WBS budget","Activity budgets","Resources"])
        with q:
            if qa.empty: st.success("No issues detected by the selected automatic checks.")
            else: st.dataframe(qa,use_container_width=True,hide_index=True)
        with w: st.dataframe(report["wbs"],use_container_width=True,hide_index=True)
        with a: st.dataframe(report["activities"],use_container_width=True,hide_index=True)
        with r: st.dataframe(report["resources"],use_container_width=True,hide_index=True)

with t_report:
    st.markdown('<div class="sectiontitle">Excel + PDF management reports</div>',unsafe_allow_html=True)
    if not df.empty or pdf_docs or not cashflow.empty:
        st.download_button('⬇️ Download PDF Executive Summary',
            data=pdf_summary_report(project_name,stats,evm,qa,currency,pdf_docs,has_cost=not df.empty),
            file_name='BuildControl_Africa_Executive_Report.pdf',mime='application/pdf',
            use_container_width=True)
    if pdf_docs and df.empty:
        st.info('PDF documents are available as supporting evidence. Add structured project cost/EVM data to produce the full numerical Excel report.')
    st.write("Workbook starts with **Dashboard**, including cost KPIs, EVM KPIs when available, audit highlights and native Excel charts. Supporting sheets contain WBS, Activity, Resources, Schedule, S-Curve and QA.")
    if not df.empty and stats["missing_cost"]:
        st.error("Report is disabled because input costs are incomplete. Fix missing Budgeted Cost records first.")
    elif df.empty:
        st.info("Upload a cost-loaded project to generate the full Excel cost and EVM report.")
    else:
        with st.spinner("Preparing your management workbook…"):
            curve_kind = "verified" if not cashflow.empty else "none"
            plotted_curve = cashflow
            if cashflow.empty:
                plotted_curve, _ = indicative_curve(df)
                curve_kind = "indicative" if not plotted_curve.empty else "none"
            report_bytes = excel_report(df,project_name, target if target>0 else None, activities,
                                        plotted_curve, curve_kind=curve_kind)
        name = "BuildControl_Africa_Management_Report.xlsx"
        st.download_button("⬇️ Download Excel Dashboard + EVM + Charts",data=report_bytes,file_name=name,
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",use_container_width=True,type="primary")
        st.download_button("Download activity budget CSV",data=safe_csv(report["activities"]),file_name="Activity_Budgets.csv",mime="text/csv")
        st.caption("Exports are independent reports and do not modify the uploaded files. Spreadsheet charts stay editable in Excel.")

st.divider()
st.caption('BuildControl Africa • Calculations depend on source data • Private project access requires configured Supabase RLS • Paid subscriptions require verified Pesapal integration')
