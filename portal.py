"""Customer portal, account-scoped persistence, PDF support, commercial UI.

Every Supabase query uses a user-scoped anon client and Postgres RLS.
Do NOT use a service-role key in Streamlit. Payment creation/verification is server-side.
"""
from __future__ import annotations

from io import BytesIO
from datetime import datetime, timezone
import os
import re
from uuid import uuid4
from urllib.parse import urlencode

import streamlit as st

PRODUCT = 'BuildControl Africa'
NAV_ITEMS = ['Home', 'Workspace', 'My Projects', 'Pricing', 'About Us', 'Contact', 'Account', 'Admin']


def setting(name: str, default: str = '') -> str:
    value = os.environ.get(name)
    if value:
        return str(value)
    try:
        return str(st.secrets.get(name, default))
    except (FileNotFoundError, KeyError):
        return default


def is_configured() -> bool:
    return bool(setting('SUPABASE_URL') and setting('SUPABASE_ANON_KEY'))


def goto(name: str) -> None:
    st.session_state['nav'] = name


def nav_bar() -> str:
    # Business navigation, open sidebar and compact desktop navigation.
    st.session_state.setdefault('nav', 'Home')
    items = NAV_ITEMS[:-1] + (['Admin'] if is_admin_cached() else [])
    with st.sidebar:
        st.markdown('### 🏗️ BuildControl Africa')
        st.caption('PROJECT CONTROLS • EVM • COST INTELLIGENCE')
        st.markdown('#### Explore')
        for item in items:
            if item == 'My Projects':
                st.markdown('#### Your workspace')
            if item == 'Pricing':
                st.markdown('#### Business')
            st.button(item, key=f'menu_{item}', on_click=goto, args=(item,), use_container_width=True,
                      type='primary' if st.session_state['nav'] == item else 'secondary')
        st.divider()
        user = user_profile()
        st.caption(f'👤 {user.get("email", "Guest visitor")}' if user else '🔐 Guest visitor')
        if user and st.button('Sign out', use_container_width=True):
            sign_out()
            st.rerun()
    with st.container(key='bca_top_navigation'):
        top = st.columns([.9,1,1.1,.85,1.05,.95],gap='small')
        for i,label in enumerate(['Home','Workspace','My Projects','Pricing','About Us','Contact']):
            with top[i]:
                st.button(label, key=f'top_{label}', use_container_width=True,
                          type='primary' if st.session_state['nav']==label else 'secondary',
                          on_click=goto,args=(label,))
    return st.session_state['nav']


def site_footer() -> None:
    st.markdown('''<footer class="bca-footer">
    <span><strong>BuildControl Africa</strong> · Project Controls &amp; EVM Platform</span>
    <span>Independent software · Outputs require source validation · © 2026 BuildControl Africa</span>
    </footer>''', unsafe_allow_html=True)


def client():
    if not is_configured():
        return None
    if 'bca_supabase' not in st.session_state:
        from supabase import create_client
        st.session_state['bca_supabase'] = create_client(setting('SUPABASE_URL'), setting('SUPABASE_ANON_KEY'))
    return st.session_state['bca_supabase']


def user_profile() -> dict | None:
    return st.session_state.get('bca_user')


def auth_guard() -> bool:
    if not is_configured():
        st.warning('Account storage is not configured. This installation is a **public pilot**. Do not upload confidential project records.')
        ok = st.checkbox('I confirm these files are non-confidential and I am authorized to test them online.', key='pilot_allowed')
        return ok
    if user_profile():
        if not require_user():
            return False
        if setting('PAYMENTS_ENABLED').lower() == 'true' and not is_admin_cached():
            try:
                data=client().table('subscriptions').select('valid_until').eq('user_id',user_profile()['id']).maybe_single().execute().data
                expires=(data or {}).get('valid_until','')
                if not expires or datetime.fromisoformat(expires.replace('Z','+00:00')) <= datetime.now(timezone.utc):
                    st.warning('No active subscription. Open Pricing to select a plan. Payment is verified server-side.')
                    if st.button('View plans and subscribe',type='primary'):
                        goto('Pricing');st.rerun()
                    return False
            except Exception:
                st.error('Unable to verify subscription entitlement. Access is blocked until the service is restored.')
                return False
        return True
    st.info('Sign in to use your private project workspace.')
    auth_panel()
    return False


def auth_panel() -> None:
    if not is_configured():
        st.error('Customer accounts are not yet connected. The site owner must configure Supabase first.')
        return
    a,b,c = st.tabs(['Sign in', 'Create account', 'Reset password'])
    with a:
        with st.form('signin'):
            email=st.text_input('Email', key='login_email')
            password=st.text_input('Password', type='password', key='login_password')
            submit=st.form_submit_button('Sign in', use_container_width=True)
        if submit:
            try:
                result=client().auth.sign_in_with_password({'email': email.strip(), 'password': password})
                if not result.user or not result.session:
                    raise RuntimeError('Please verify your email before signing in.')
                st.session_state['bca_user'] = {'id':str(result.user.id),'email':str(result.user.email)}
                st.success('Signed in')
                st.rerun()
            except Exception:
                st.error('Sign-in unsuccessful. Check email verification and credentials.')
    with b:
        with st.form('signup'):
            email=st.text_input('Work email',key='signup_email')
            password=st.text_input('Strong password (12+ characters)',type='password',key='signup_password')
            confirm=st.text_input('Confirm password',type='password',key='signup_confirm')
            submit=st.form_submit_button('Create account',use_container_width=True)
        if submit:
            if len(password)<12 or password!=confirm:
                st.error('Use a password of at least 12 characters and ensure both entries match.')
            else:
                try:
                    client().auth.sign_up({'email':email.strip(),'password':password})
                    st.success('Registration request received. Check your email for a verification link before signing in.')
                except Exception:
                    st.error('Unable to create an account. Check your details or contact support.')
    with c:
        with st.form('resetpw'):
            email=st.text_input('Email for recovery',key='recover_email')
            submit=st.form_submit_button('Send recovery email')
        if submit:
            try:
                client().auth.reset_password_email(email.strip())
            except Exception:
                pass
            st.info('If that account exists, you will receive recovery instructions. Password changes finish in your Supabase-configured recovery flow.')


def sign_out() -> None:
    sb=st.session_state.get('bca_supabase')
    if sb:
        try:
            sb.auth.sign_out()
        except Exception:
            pass
    for key in ['bca_supabase','bca_user','bca_project_id','bca_import_cache','pilot_allowed','bca_admin','bca_saved_raw']:
        st.session_state.pop(key,None)


def require_user() -> bool:
    if not is_configured() or not user_profile():
        st.info('This area requires a verified account. Configure Supabase (site owner) and sign in.')
        auth_panel()
        return False
    try:
        result=client().auth.get_user()
        if not result or not result.user or str(result.user.id)!=user_profile()['id']:
            raise ValueError('Session expired')
    except Exception:
        sign_out()
        st.error('Your login session has expired. Please sign in again.')
        return False
    return True


def list_projects() -> list[dict]:
    if not user_profile():
        return []
    response=client().table('projects').select('id,name,description,created_at').order('created_at',desc=True).execute()
    return response.data or []


def project_selector() -> dict | None:
    if not user_profile():
        return None
    try:
        projects=list_projects()
    except Exception:
        st.warning('Project database not ready. Apply schema.sql in Supabase SQL Editor.')
        return None
    if not projects:
        st.info('No saved projects yet. Open My Projects to create one.')
        return None
    options = {p['id']:p for p in projects}
    ids=list(options)
    preselected=st.session_state.get('bca_project_id')
    index=ids.index(preselected) if preselected in ids else 0
    pid=st.selectbox('Saved project',ids,index=index,format_func=lambda x:options[x]['name'])
    st.session_state['bca_project_id']=pid
    return options[pid]


def projects_page() -> None:
    st.subheader('My Projects')
    if not require_user():
        return
    st.caption('Private project records. Each authenticated user can only read their own rows and files (with RLS configured).')
    with st.form('new_project',clear_on_submit=True):
        name=st.text_input('Project name',max_chars=120)
        note=st.text_input('Project description (optional)', max_chars=300)
        submit=st.form_submit_button('Create private project',use_container_width=True)
    if submit:
        if not name.strip():
            st.error('Project name is required.')
        else:
            try:
                response=client().table('projects').insert({'owner_id':user_profile()['id'],'name':name.strip(),'description':note.strip()}).execute()
                st.session_state['bca_project_id']=response.data[0]['id']
                st.success('Project created.')
                st.rerun()
            except Exception:
                st.error('Could not save project. Database access or policies may not be configured.')
    try:
        projects=list_projects()
        if projects:
            st.dataframe([{'Project':x['name'],'Created':str(x['created_at'])[:10],'Description':x.get('description') or ''} for x in projects],hide_index=True,use_container_width=True)
            choice=st.selectbox('Select a project to open',projects,format_func=lambda x:x['name'])
            if st.button('Open in Workspace',type='primary'):
                st.session_state['bca_project_id']=choice['id']
                goto('Workspace')
                st.rerun()
    except Exception:
        st.warning('Project listing unavailable. Run schema.sql and verify RLS.')


def save_files_to_project(files, project_id: str) -> tuple[int,list[str]]:
    """Save only after explicit click; use RLS-limited client, opaque storage names."""
    if not user_profile() or not project_id:
        raise ValueError('Sign-in and saved project required')
    allowed = {'xlsx','xlsm','csv','xer','xml','mpp','mpx','pdf'}
    stored=0
    failed=[]
    for f in files:
        ext=f.name.rsplit('.',1)[-1].lower() if '.' in f.name else ''
        if ext not in allowed or f.size>50*1024*1024:
            failed.append(f'{f.name}: unsupported file or over 50 MB')
            continue
        uid = user_profile()['id']
        path=f'{uid}/{project_id}/{uuid4().hex}.{ext}'
        try:
            client().storage.from_('project-files').upload(path,f.getvalue(),{'content-type':'application/octet-stream','upsert':'false'})
            try:
                client().table('project_files').insert({'owner_id':uid,'project_id':project_id,'storage_path':path,'original_name':f.name[:240],'file_size':f.size}).execute()
            except Exception:
                client().storage.from_('project-files').remove([path])
                raise
            stored+=1
        except Exception:
            failed.append(f'{f.name}: storage permission or database error')
    return stored, failed


def saved_project_files(project_id: str) -> list[dict]:
    if not user_profile():
        return []
    return client().table('project_files').select('id,original_name,file_size,storage_path,created_at').eq('project_id',project_id).order('created_at',desc=True).execute().data or []


def get_saved_file(file_record: dict) -> tuple[bytes,str]:
    """RLS enforces tenant isolation for private storage bucket."""
    raw=client().storage.from_('project-files').download(file_record['storage_path'])
    if len(raw)>50*1024*1024:
        raise ValueError('Saved file exceeds 50 MB limit')
    return raw,file_record['original_name']


def is_admin_cached() -> bool:
    if not user_profile():
        return False
    if 'bca_admin' not in st.session_state:
        try:
            st.session_state['bca_admin']=bool(client().rpc('is_app_admin').execute().data)
        except Exception:
            st.session_state['bca_admin']=False
    return st.session_state['bca_admin']


def admin_page() -> None:
    st.subheader('Admin dashboard')
    if not require_user() or not is_admin_cached():
        st.error('Administrator access required.')
        return
    try:
        r=client().rpc('admin_overview').execute().data
        info=r if isinstance(r,dict) else (r[0] if isinstance(r,list) and r else {})
        a,b,c,d=st.columns(4)
        a.metric('Accounts',info.get('users',0));b.metric('Saved projects',info.get('projects',0));c.metric('Transactions',info.get('payments',0));d.metric('Analyses',info.get('analyses',0))
        st.caption('Aggregate only. Billing administration and role assignments are performed via secured backend access.')
    except Exception:
        st.warning('Admin overview not configured or currently unavailable.')


def plan_catalog() -> list[dict]:
    if not is_configured() or not user_profile():
        return []
    try:
        return client().table('plans').select('code,name,description,price_tzs,period_days').eq('is_active',True).order('price_tzs').execute().data or []
    except Exception:
        return []


def pricing_page() -> None:
    st.subheader('Plans and billing')
    st.write('Personal workspace, controlled uploads, project intelligence, earned value reporting and Excel/PDF packs.')
    st.caption('At checkout, Pesapal shows the payment methods enabled for your merchant account (such as supported mobile money or cards).')
    st.info('Pricing is published only when the site owner approves actual prices in the billing database. No sample amounts are charged.')
    plans=plan_catalog()
    if not plans:
        st.markdown('**Billing setup:** pricing and Pesapal merchant integration are not activated yet. Contact BuildControl Africa to request access.')
        return
    if not require_user():
        return
    for p in plans:
        with st.container(border=True):
            a,b=st.columns([3,1]);a.markdown(f'### {p["name"]}');b.markdown(f'**TZS {p["price_tzs"]:,.0f}** / {p["period_days"]} days')
            st.write(p.get('description') or '')
            if st.button('Proceed to secure checkout',key='pay_'+p['code']):
                if not setting('PAYMENTS_ENABLED').lower()=='true':
                    st.warning('Checkout is not active. Merchant credentials and payment confirmation service must be configured first.')
                else:
                    try:
                        # All prices are loaded server-side by Edge Function, not from client.
                        resp=client().functions.invoke('checkout',invoke_options={'body':{'plan_code':p['code']}})
                        payload=resp if isinstance(resp,dict) else (resp.json() if hasattr(resp,'json') else getattr(resp,'data',{}))
                        url=(payload or {}).get('redirect_url')
                        if url and url.startswith('https://'):
                            st.session_state['bca_checkout_url']=url
                        else:
                            st.error('Checkout could not be created. Contact support.')
                    except Exception:
                        st.error('Checkout unavailable. Please contact support.')
    if st.session_state.get('bca_checkout_url'):
        from urllib.parse import urlparse
        url=st.session_state['bca_checkout_url']
        if urlparse(url).hostname in {'pay.pesapal.com','cybqa.pesapal.com'} and url.startswith('https://'):
            st.link_button('Open Pesapal secure checkout',url,type='primary')
        else:
            st.error('Payment provider returned an unrecognized checkout domain.')
    st.caption('Payment status is confirmed by the server with Pesapal before a subscription is activated.')


def account_page() -> None:
    st.subheader('Account & subscriptions')
    if not require_user():
        return
    st.write('Signed in as:',user_profile()['email'])
    try:
        payments=client().table('billing_orders').select('created_at,plan_code,status,amount_tzs').order('created_at',desc=True).limit(20).execute().data or []
        st.markdown('#### Billing history')
        if payments:
            st.dataframe(payments,use_container_width=True,hide_index=True)
        else:
            st.info('No payment transactions yet.')
        if st.button('Check payment status with provider'):
            st.info('Payment verification runs on the server through the payment-status function. It cannot be confirmed by refreshing this page alone.')
            try:
                resp=client().functions.invoke('payment-status',invoke_options={'body':{}})
                st.success('Provider status checked. Refresh the page to see updated orders.')
            except Exception:
                st.warning('Payment verification service is not enabled yet.')
    except Exception:
        st.warning('Billing tables are not configured yet.')


def _feature_cards(cards: list[tuple[str,str,str]]) -> None:
    # Contrast-safe marketing cards with no user-supplied HTML.
    from html import escape
    html_cards=[]
    for eyebrow,title,copy in cards:
        html_cards.append(f'<article class="bca-feature"><div class="bca-feature-label">{escape(eyebrow)}</div><h3>{escape(title)}</h3><p>{escape(copy)}</p></article>')
    st.markdown('<div class="bca-feature-grid">'+''.join(html_cards)+'</div>',unsafe_allow_html=True)


def about_page() -> None:
    st.markdown('''<p class="bca-eyebrow">ABOUT THE PLATFORM</p>''',unsafe_allow_html=True)
    st.header('About BuildControl Africa')
    st.markdown('''<p class="bca-lead">BuildControl Africa is an independent construction project-controls platform for transforming schedule, resource and cost records into decision-ready reporting. It brings cost engineering, Earned Value Management (EVM), project planning and management reporting into one workspace.</p>''',unsafe_allow_html=True)
    _feature_cards([
        ('01 / Planning','Project Planning & Scheduling',
         'Work Breakdown Structure (WBS), baseline schedule review, critical path indicators, schedule variance, progress measurement and delay analysis.'),
        ('02 / Cost','Cost Engineering & Control',
         'Budget at Completion (BAC), BOQ reconciliation, cost loading, activity and resource budgets, cost variance and forecast-at-completion scenarios.'),
        ('03 / EVM','Earned Value Management',
         'Planned Value (PV), Earned Value (EV), Actual Cost (AC), SPI, CPI and S-Curve analysis where validated timephased data is available.'),
        ('04 / Delivery','Executive Reporting',
         'Interactive management dashboards, automated Excel management packs, editable charts, audit findings and PDF executive summaries.'),
        ('05 / Integrations','Construction Data Imports',
         'Import Primavera P6 XER/XML, Microsoft Project MPP/XML, Excel/CSV and searchable PDF evidence. Support depends on source-file structure.'),
        ('06 / Governance','Evidence-Based Controls',
         'Identify incomplete cost data, track reference dates and avoid fabricated progress, actual cost or earned value in project reports.'),
    ])
    st.markdown('''<div class="bca-highlight"><p><strong>Built for:</strong> Project managers, planning engineers, project controls managers, quantity surveyors, contractors, consultants and construction owners in Tanzania, East Africa and beyond.</p></div>''',unsafe_allow_html=True)
    st.caption('Independent platform. Primavera P6 and Microsoft Project are third-party names used to describe supported file formats; no vendor affiliation is claimed.')


def contact_page() -> None:
    st.markdown('<p class="bca-eyebrow">LET US TALK PROJECT CONTROLS</p>',unsafe_allow_html=True)
    st.header('Contact BuildControl Africa')
    st.markdown('''<p class="bca-lead">Need automated Earned Value Management reports, Primavera P6 cost analysis, Excel dashboards or a construction portfolio reporting workflow? Contact us about pilots, implementation and commercial access.</p>''',unsafe_allow_html=True)
    _feature_cards([
        ('SUPPORT','Platform & Technical Support','Help with file imports, report generation, account access and configuration.'),
        ('SOLUTIONS','Project Controls Solutions','Discuss schedule analytics, progress dashboards, budget audits and executive reporting.'),
        ('BUSINESS','Enterprise & Subscription Enquiries','Request a pilot, supported use case, pricing information and data-security arrangements.'),
    ])
    email=setting('CONTACT_EMAIL')
    if email and '@' in email:
        st.markdown('### Send an enquiry')
        with st.form('contact_form'):
            person=st.text_input('Your name')
            subject=st.text_input('Subject',value='BuildControl Africa enquiry')
            message=st.text_area('How can we help?')
            send=st.form_submit_button('Prepare email',type='primary')
        if send:
            if not subject.strip() or not message.strip():
                st.warning('Subject and message are required.')
            else:
                params=urlencode({'subject':subject[:120],'body':f'From: {person}\n\n{message[:3000]}'})
                st.link_button('Open email app to send',f'mailto:{email}?{params}')
                st.caption('This button opens your email program; the message is not sent until you send it there.')
    else:
        st.info('Business enquiries will open once the owner configures the official support email address.')


def home_page() -> None:
    st.markdown('<p class="bca-eyebrow">CONSTRUCTION PROJECT PERFORMANCE SOFTWARE</p>',unsafe_allow_html=True)
    st.header('Smarter Project Controls. Clearer Decisions.')
    st.markdown('''<p class="bca-lead">BuildControl Africa helps construction teams analyze Primavera P6 and Microsoft Project schedules, resource-loaded budgets and Earned Value Management data. Turn raw records into executive dashboards, S-Curves, budget reconciliation and Excel/PDF project-control reports.</p>''',unsafe_allow_html=True)
    _feature_cards([
        ('01 / Upload','Import Construction Project Data',
         'Upload Primavera P6 XER/XML, Microsoft Project MPP/XML, Excel or CSV. Add searchable PDF reports as supporting evidence.'),
        ('02 / Analyze','Planning, Cost Control & EVM',
         'Review WBS budgets, critical and delayed activities, cost variances, Planned Value, Earned Value, Actual Cost, SPI and CPI where available.'),
        ('03 / Report','Professional Management Reports',
         'Export executive dashboards, S-Curves, editable Excel management workbooks, cost audit registers and PDF executive summaries.'),
    ])
    if st.button('Analyze your project files',type='primary',use_container_width=True):
        goto('Workspace');st.rerun()
    st.markdown('### Project Controls Capabilities')
    st.write('Project planning and scheduling · Work Breakdown Structure (WBS) · Baseline reviews · Primavera P6 resource assignments · Construction cost control · BOQ reconciliation · Earned Value Management (EVM) · Planned Value (PV) · Earned Value (EV) · Actual Cost (AC) · Schedule Performance Index (SPI) · Cost Performance Index (CPI) · Estimate at Completion (EAC) · Project S-Curve · Progress monitoring · Schedule delay and float review · Management reporting')
    st.markdown('''<div class="bca-highlight"><p><strong>Reliable analysis first:</strong> the platform reports missing EVM values instead of inventing PV, EV or AC. Reference schedules and baselines must be independently verified before contractual conclusions.</p></div>''',unsafe_allow_html=True)
    st.caption('Public pilot: do not upload employer-confidential project files unless authorized and the private security configuration has been validated.')


def parse_pdf(raw: bytes, filename: str) -> dict:
    """Extract searchable PDF text as supporting evidence, never as fabricated EVM data."""
    if len(raw)>25*1024*1024:
        raise ValueError('PDF exceeds 25 MB document limit. Compress or split it first.')
    import fitz
    doc=fitz.open(stream=raw,filetype='pdf')
    try:
        if doc.page_count>300:
            raise ValueError('This PDF has over 300 pages. Please split it into smaller documents.')
        paragraphs=[]
        scanned=0
        for i in range(min(doc.page_count,80)):
            text=doc.load_page(i).get_text('text',sort=True)
            if len(text.strip())<10:
                scanned+=1
            paragraphs.append(text[:15000])
        full='\n'.join(paragraphs)
        labels=[x for x in ['BAC','PV','EV','AC','SPI','CPI','Earned Value','Planned Value','Actual Cost','Baseline','Variation','Delay'] if re.search(r'\b'+re.escape(x)+r'\b',full,re.I)]
        return {'filename':filename,'pages':doc.page_count,'text_excerpt':full[:12000],
                'text_chars':len(full),'scanned_pages':scanned,'labels':labels,
                'warning':'Searchable document extracted; numerical EVM is NOT inferred from unverified PDF text.'}
    finally:
        doc.close()


def pdf_summary_report(project: str, stats:dict,evm:dict,qa, currency:str='TZS', docs=None,has_cost=True) -> bytes:
    """On-demand branded management PDF from the same validated figures as screen."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    buf=BytesIO();c=canvas.Canvas(buf,pagesize=A4)
    w,h=A4; y=h-62
    def line(label, value):
        nonlocal y
        c.setFont('Helvetica',10); c.setFillColorRGB(.15,.25,.35)
        c.drawString(47,y,label[:64]);c.drawRightString(w-47,y,str(value)[:42]);y-=26
        if y<80:
            c.showPage();y=h-60
    c.setFillColorRGB(.07,.15,.25);c.rect(0,h-104,w,104,stroke=0,fill=1)
    c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',20);c.drawString(45,h-63,'BuildControl Africa')
    c.setFont('Helvetica',11);c.drawString(45,h-83,'Project intelligence | Management summary')
    y=h-136;c.setFillColorRGB(.1,.2,.32);c.setFont('Helvetica-Bold',13)
    c.drawString(47,y,project[:65]);y-=32
    line('Currency',currency);line('Cost loaded', f'{stats.get("total",0):,.2f}' if has_cost else 'Not supplied')
    line('Resource assignments', stats.get('assignments','N/A') if has_cost else 'Not supplied')
    line('Missing/invalid cost records', stats.get('missing_cost','N/A'))
    for key in ['PV','EV','AC','SPI','CPI','SV','CV']:
        val=evm.get(key)
        line(key,'Not available' if val is None else f'{val:,.3f}')
    line('Cost QA findings',len(qa))
    y-=16
    c.setFont('Helvetica-Bold',11);c.drawString(47,y,'Management notes');y-=24
    notes=['PV/EV/AC require validated timephased records. Missing inputs are not estimated.',
           'Imported baseline/reference dates require separate contractual approval checks.',
           'PDF source documents are treated as supporting evidence, not computed schedules.']
    if docs:
        notes.append(f'PDF evidence documents included in review: {len(docs)}')
    c.setFont('Helvetica',9)
    for note in notes:
        c.drawString(47,y,note[:108]);y-=19
    c.setFillColorRGB(.35,.44,.55);c.setFont('Helvetica',8)
    c.drawString(47,45,'Generated on demand. Review against source files before formal submission.')
    c.save()
    return buf.getvalue()
