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
from portal import (nav_bar, site_footer, auth_guard, is_configured, user_profile, project_selector,
                    saved_project_files, get_saved_file, save_files_to_project,
                    home_page, projects_page, pricing_page, about_page, contact_page,
                    account_page, admin_page, auth_panel, parse_pdf, pdf_summary_report)
from engine import InvalidExport, read_cashflow, rollups, summary, issues, indicative_curve, earned_metrics, excel_report, safe_csv

st.set_page_config(
    page_title="BuildControl Africa | Project Controls & Earned Value Management Software",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={"About": "Project Controls, Primavera P6, Microsoft Project, Earned Value Management (EVM), cost control and construction reporting software."},
)

NAVY, TEAL, BLUE, GOLD = "#142840", "#0D9488", "#4263C7", "#E49D30"
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
  :root {
    --bca-navy:#0F2742; --bca-ink:#19334A; --bca-muted:#536477;
    --bca-gold:#F2C66E; --bca-gold-dark:#8C641E;
    --bca-teal:#0B766F; --bca-paper:#F4F7FA; --bca-border:#DDE6EF;
  }
  html,body,[data-testid="stAppViewContainer"], [data-testid="stMain"] {
    font-family:'Inter','Segoe UI',Arial,sans-serif !important;
  }
  .stApp, [data-testid="stAppViewContainer"] {background:var(--bca-paper) !important;color:var(--bca-ink) !important;}
  .block-container {max-width:1480px; padding:1.6rem 2.1rem 4rem;}
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] p,
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] li,
  [data-testid="stMain"] [data-testid="stMarkdownContainer"] label,
  [data-testid="stMain"] [data-testid="stCaptionContainer"] {
     color:var(--bca-ink) !important; line-height:1.65; font-size:.98rem;
  }
  [data-testid="stMain"] h1, [data-testid="stMain"] h2,
  [data-testid="stMain"] h3, [data-testid="stMain"] h4 {
    color:var(--bca-navy) !important; letter-spacing:-.025em;
    line-height:1.2;
  }
  [data-testid="stMain"] h1 {font-size:clamp(1.75rem,2.7vw,2.6rem) !important;font-weight:800 !important;}
  [data-testid="stMain"] h2 {font-size:clamp(1.48rem,2vw,1.95rem) !important;font-weight:800 !important;}
  [data-testid="stMain"] h3 {font-size:1.18rem !important;font-weight:750 !important;}
  [data-testid="stMain"] a {color:var(--bca-teal);font-weight:650;}
  [data-testid="stSidebar"] {background:#0F2742 !important;min-width:292px !important;}
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
  [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] li,
  [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
  [data-testid="stSidebar"] label {color:#E0EAF2 !important;}
  [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3,
  [data-testid="stSidebar"] h4 {color:#F2C66E !important;font-weight:750 !important;}
  [data-testid="stSidebar"] button[kind="secondary"]{
    background:#193650 !important; color:#EAF2F8 !important;
    border:1px solid #38516B !important; border-radius:9px !important;
    font-weight:600 !important; text-align:left;
  }
  [data-testid="stSidebar"] button[kind="primary"]{
    background:#243E56 !important; color:#F2C66E !important;
    border:1px solid #C89A49 !important; border-left:4px solid #F2C66E !important;
    font-weight:750 !important; border-radius:9px !important;
  }
  [data-testid="stSidebar"] button[kind="primary"] * {color:#F2C66E !important;}
  [data-testid="stSidebar"] button[kind="secondary"] * {color:#EAF2F8 !important;}
  [data-testid="stSidebar"] input, [data-testid="stSidebar"] textarea {
    background:#fff !important;color:#173149 !important;
  }
  [data-testid="stSidebar"] [data-testid="stFileUploader"]{
    border:1px solid #3D5872; border-radius:12px;
    background:#1B3752; padding:8px;
  }
  [data-testid="stSidebar"] [data-testid="stFileUploader"] small,
  [data-testid="stSidebar"] [data-testid="stFileUploader"] p {color:#E0EBF2 !important;}
  .st-key-bca_top_navigation {border:1px solid #DDE6EF; background:#FFF;
    border-radius:14px; padding:.28rem .55rem; margin-bottom:.8rem;
    box-shadow:0 5px 24px rgba(18,43,65,.04);}
  .st-key-bca_top_navigation button[kind="secondary"]{
    background:#FFF !important;color:#19334A !important;
    border:1px solid transparent!important; border-radius:9px!important;
    font-size:.87rem!important;font-weight:650!important;min-height:40px;
  }
  .st-key-bca_top_navigation button[kind="primary"]{
    background:#0F2742!important; color:#F2C66E!important;
    border:1px solid #0F2742!important;border-radius:9px!important;
    font-weight:750!important;min-height:40px;
  }
  .st-key-bca_top_navigation button[kind="primary"] *{color:#F2C66E!important;}
  [data-testid="stMain"] .st-key-bca_top_navigation .stButton button[kind="primary"] {
    background:#0F2742!important;color:#F2C66E!important;border-color:#0F2742!important;
  }
  .hero {background:linear-gradient(111deg,#0C2137 0%,#143955 58%,#0B736F 100%);
    padding:clamp(1.4rem,3vw,2.8rem);border-radius:20px;
    box-shadow:0 14px 38px rgba(16,43,66,.12);margin-bottom:1.6rem;
    border-top:4px solid #F2C66E;}
  .hero .eyebrow{font-size:.7rem;letter-spacing:.17em;font-weight:800;color:#F2C66E!important;}
  .hero h1{color:#FFFFFF!important;font-size:clamp(2rem,3.2vw,3.1rem)!important;
    letter-spacing:-.05em;margin:.65rem 0 .75rem;font-weight:800;}
  .hero .brand-name{color:#F2C66E!important;}
  .hero p{color:#E2EDF3!important;font-size:1.0rem!important;
    line-height:1.65!important;max-width:850px;margin:.4rem 0 1rem!important;}
  .hero .hero-tagline{color:#F2C66E!important;font-weight:750!important;}
  [data-testid="stMain"] .hero p{color:#E2EDF3!important;}
  [data-testid="stMain"] .hero .hero-tagline{color:#F2C66E!important;}
  [data-testid="stMain"] .bca-feature p{color:#4D6074!important;}
  [data-testid="stMain"] .bca-highlight p{color:#58421D!important;}
  .pill{display:inline-block;padding:7px 11px;background:rgba(255,255,255,.11);
    border:1px solid rgba(240,207,136,.32);border-radius:50px;
    color:#F4DAA5!important;font-size:.7rem;letter-spacing:.04em;
    font-weight:750;margin:.25rem .4rem .2rem 0;}
  .bca-lead{color:#3D546B!important;line-height:1.8!important;font-size:1.04rem!important;max-width:1060px;}
  .bca-eyebrow{font-size:.74rem;letter-spacing:.14em; font-weight:800;color:#8C641E!important;}
  .bca-feature-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:1.3rem 0 1.6rem;}
  .bca-feature{background:#FFF;border:1px solid #DDE6EF;border-top:3px solid #C89A49;
    border-radius:14px;padding:21px 21px 22px;box-shadow:0 6px 24px rgba(16,39,66,.045);}
  .bca-feature .bca-feature-label{font-size:.69rem;letter-spacing:.13em;
    text-transform:uppercase;color:#8C641E!important;font-weight:800;margin:0 0 9px;}
  .bca-feature h3{font-size:1.14rem!important;color:#142B44!important;margin:0 0 8px!important;}
  .bca-feature p{color:#4D6074!important;font-size:.91rem!important;line-height:1.65!important;margin:0!important;}
  .bca-highlight{background:#FDF7E9;border-left:4px solid #C89A49;
    border-radius:10px;padding:1.0rem 1.2rem;margin:1rem 0 1.4rem;color:#4A3A1C!important;}
  .bca-highlight p{color:#58421D!important;margin:0!important;line-height:1.75;}
  .bca-footer{border-top:1px solid #DCE5EF;padding:1.4rem .3rem .4rem;margin-top:2.6rem;
    font-size:.82rem;color:#5A697B;display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap;}
  .bca-footer strong{color:#8C641E;}
  [data-testid="stMetric"]{background:#FFF; border:1px solid #DCE6F0;
    border-top:3px solid #B98C3C;border-radius:14px;padding:1.0rem 1.1rem;
    box-shadow:0 4px 18px rgba(15,29,50,.045);}
  [data-testid="stMetricLabel"]{color:#566579!important;font-size:.84rem!important;font-weight:700!important;}
  [data-testid="stMetricValue"]{color:#122E46!important;font-size:1.55rem!important;font-weight:800!important;}
  [data-testid="stTabs"] [role="tab"]{font-weight:700!important;}
  .sectiontitle{font-size:1.32rem;font-weight:800;color:#142840;margin:14px 0;}
  .nothing{background:#FFF;padding:35px;border:1px dashed #AFBDCD;
    border-radius:16px;text-align:center;color:#31465D;}
  .nothing p{color:#4A6075!important;}
  .stButton button{border-radius:10px;font-family:inherit;}
  [data-testid="stMain"] .stButton button[kind="primary"] {
    background:#0B766F!important;color:#FFFFFF!important;border-color:#0B766F!important;font-weight:750!important;
  }
  [data-testid="stMain"] .st-key-bca_home_start .stButton button[kind="primary"] *,
  [data-testid="stMain"] .st-key-bca_home_start .stButton button[kind="primary"] p {color:#FFFFFF!important;}
  .st-key-bca_home_start {background:#FFFFFF;border:1px solid #DDE6EF;
    border-top:4px solid #C89A49;border-radius:16px;padding:1.1rem 1.35rem 1.45rem;
    box-shadow:0 6px 25px rgba(16,39,66,.05);margin:1.2rem 0 1.8rem;}
  .st-key-bca_home_start h3 {color:#142B44!important;}
  .st-key-bca_home_start [data-testid="stFileUploader"]{
    border:1px dashed #8AA6B5;border-radius:12px;background:#F9FBFD;padding:.5rem;}
  [data-testid="stMain"] .stButton button[kind="secondary"]{
    background:#FFFFFF;color:#0F2742;border:1px solid #B9C7D5;font-weight:700;}
  [data-testid="stMain"] .stButton button[kind="secondary"] * {color:#0F2742!important;}
  .stButton button:focus-visible,.stLinkButton a:focus-visible{outline:3px solid #D6A856!important;outline-offset:2px;}
  .stAlert [data-testid="stMarkdownContainer"] p{color:inherit!important;}
  p, [data-testid="stMarkdownContainer"]{overflow-wrap:break-word;}
  @media(max-width:960px){.bca-feature-grid{grid-template-columns:1fr 1fr;}}
  @media(max-width:700px){
    .block-container{padding:1.0rem .85rem 3rem;}
    .hero{border-radius:15px;padding:1.4rem;}
    .bca-feature-grid{grid-template-columns:1fr;}
    .st-key-bca_top_navigation{display:none;}
  }
</style>
""", unsafe_allow_html=True)

page = nav_bar()

st.markdown('''<section class="hero" aria-label="BuildControl Africa project controls platform">
<div class="eyebrow">PROJECT CONTROLS &amp; EARNED VALUE MANAGEMENT</div>
<h1>🏗️ <span class="brand-name">BuildControl</span> Africa</h1>
<p class="hero-tagline">Construction Project Intelligence • Cost Control • Schedule Performance</p>
<p>Turn Primavera P6, Microsoft Project and construction cost data into clear executive dashboards, Earned Value Management (EVM) insights, S-Curves and auditable Excel/PDF reports.</p>
<span class="pill">PRIMAVERA P6</span><span class="pill">MICROSOFT PROJECT</span>
<span class="pill">EVM / SPI / CPI</span><span class="pill">COST FORECASTING</span>
<span class="pill">PROGRESS &amp; DELAY ANALYSIS</span></section>''', unsafe_allow_html=True)

if page == 'Home':
    home_page()
    site_footer()
    st.stop()
if page == 'My Projects':
    projects_page()
    site_footer()
    st.stop()
if page == 'Pricing':
    pricing_page()
    site_footer()
    st.stop()
if page == 'About Us':
    about_page()
    site_footer()
    st.stop()
if page == 'Contact':
    contact_page()
    site_footer()
    st.stop()
if page == 'Account':
    account_page()
    site_footer()
    st.stop()
if page == 'Admin':
    admin_page()
    site_footer()
    st.stop()

st.markdown('## Project workspace')
if not auth_guard():
    st.stop()

with st.sidebar:
    st.markdown("### ⚙️ Project workspace")
    st.caption("One project • multiple supporting files")
    project_name = st.text_input("Project name", value=st.session_state.get('bca_project_title','New Construction Project'), max_chars=100)
    currency = st.selectbox("Reporting currency", ["TZS", "USD", "KES", "UGX", "EUR", "GBP"], index=0)
    target = st.number_input("Approved BOQ / BAC target (optional)", value=0.0, min_value=0.0, step=1_000_000.0, format="%.2f", help="Optional reference amount for budget comparison. This is NOT a statement about whether your schedule has been approved.")
    project = project_selector() if user_profile() else None
    if st.session_state.get('bca_home_queued'):
        queued_files = st.session_state['bca_home_queued']
        st.success(f'{len(queued_files)} file(s) brought from Home, ready for analysis.')
        if st.button('Clear files from Home', key='clear_home_files', use_container_width=True):
            st.session_state.pop('bca_home_queued', None)
            st.rerun()
    st.markdown("#### ① Upload project data")
    uploaded = st.file_uploader("P6 / MS Project / Excel / CSV / PDF", type=["xlsx", "xlsm", "csv", "xer", "xml", "mpp", "mpx", "pdf"],
                                accept_multiple_files=True, help="Add schedule + resource assignments + timephased PV/EV/AC file to unlock all analyses.")
    cumulative = st.checkbox("EVM spreadsheet values are cumulative", value=False,
                             help="Untick if PV, EV and AC are period (monthly/weekly) amounts.")
    to_save = list(uploaded or [])
    for filename, blob in st.session_state.get('bca_home_queued', []):
        if (filename, len(blob)) not in {(x.name, x.size) for x in to_save}:
            to_save.append(SimpleNamespace(name=filename, size=len(blob), getvalue=lambda data=blob: data))
    if project and to_save:
        if st.button('🔐 Save uploaded files in private project',use_container_width=True):
            with st.spinner('Saving files to private storage...'):
                saved, failed = save_files_to_project(to_save, project['id'])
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

if not uploaded and not st.session_state.get('bca_saved_raw') and not st.session_state.get('bca_home_queued'):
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
existing = {(str(getattr(x,'name','')), int(getattr(x,'size',-1))) for x in items}
for filename, blob in st.session_state.get('bca_home_queued', []):
    if (filename, len(blob)) not in existing:
        items.append(SimpleNamespace(name=filename, getvalue=lambda data=blob: data, size=len(blob)))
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

workspace_tabs = ["📊 Executive", "📈 EVM & S-Curve", "🗓️ Schedule", "💰 Cost & Audit", "📥 Reports: Excel + PDF"]
requested_tab = st.session_state.get('bca_workspace_focus', '📊 Executive')
t_overview, t_evm, t_schedule, t_cost, t_report = st.tabs(workspace_tabs, default=requested_tab if requested_tab in workspace_tabs else '📊 Executive')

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

site_footer()
