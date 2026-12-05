# BuildControl Africa V3 — Commercial portal foundation

## What works from code alone
- Business landing page, always-visible top navigation, expanded project sidebar by default, About Us and Contact pages.
- P6 XER/XML, MS Project XML/MPP (MPXJ + Java), Excel/CSV and **searchable PDF** upload.
- Existing V2 schedule-cost audit, conditional EVM (PV/EV/AC), S-Curves, executive metrics and Excel management workbook.
- PDF documents are supporting evidence, not automatically valid source data for PV/EV/AC.
- Downloadable **PDF Executive Summary**, without fabricated metrics.
- Progress bar for per-file parsing, per-session import cache and file-size guardrails.

## Requires separate accounts/services to become operational
- Supabase Auth + Postgres + private Storage: Login/Sign Up, My Projects, saved files, RLS and administrator aggregates.
- Pesapal merchant account + Supabase Edge Functions: Tanzania checkout, server-verified payment status and *prepaid period* access.
- Contact email configuration. There is no fake contact address.
- Production-grade security, load testing and contractual/legal review before uploading confidential real-client files. This version is a commercial **foundation**, not certified enterprise SaaS.

## A. Update your existing Streamlit website (GitHub)
Open https://github.com/BuildControlAfrica/buildcontrol-africa , Add file -> Upload files.
Upload **root** files `app.py`, `portal.py`, `requirements.txt`, `schema.sql`, and `README.md` and Commit changes to `main`.

**Keep existing** `engine.py`, `adapters.py`, `packages.txt`, and any EVM template. Do not delete them.
Streamlit Community Cloud automatically rebuilds from `main` (`app.py` entry point).

If PDF or Auth libraries fail, open Streamlit Cloud -> Manage app -> Logs. Do not upload customer data before auth policies are enabled.

## B. Configure customer accounts + private projects
1. Create your own Supabase project at https://supabase.com .
2. In Supabase -> SQL Editor, paste *all* of `schema.sql` and execute **once**. It creates Row Level Security (RLS) policies and a private `project-files` Storage bucket. Review the SQL before running it.
3. In Supabase -> Authentication -> URL Configuration set the Site URL to `https://buildcontrol-africa.streamlit.app` and add this URL to approved redirects. Keep email confirmation enabled and configure recovery links.
4. Streamlit Cloud -> My apps -> buildcontrol-africa -> Settings -> Secrets. Set:

```toml
SUPABASE_URL = "https://YOUR-PROJECT.supabase.co"
SUPABASE_ANON_KEY = "YOUR_PUBLIC_ANON_OR_PUBLISHABLE_KEY"
CONTACT_EMAIL = "YOUR_REAL_BUSINESS_EMAIL"
PAYMENTS_ENABLED = "false"
```

**Never** put passwords, Supabase service-role keys, Pesapal secrets, client documents or email credentials in GitHub/public README. Do not post them in ChatGPT screenshots.
5. Reload the app. Test email sign-up, verification, login, project creation, private file upload/download and cross-user isolation using two accounts.
6. After signing up and confirming the owner's email, create admin role *only in Supabase SQL Editor* with the commented `insert into public.app_admins` statement in `schema.sql`.

## C. Prepare subscription billing (Pesapal API 3.0)
This integrates **hosted checkout**, not storage of bank-card details. Payments remain OFF until properly configured and tested.

1. Create/verify a Pesapal Tanzania merchant account, obtain SANDBOX credentials first. Docs: https://developer.pesapal.com/how-to-integrate/e-commerce/api-30-json/api-reference .
2. In Supabase SQL Editor, approve your own plan code, price and term. For example, this is *illustrative only*; choose and approve your real commercial pricing first:

```sql
-- Example schema usage only; replace the price with your approved price.
-- insert into public.plans(code,name,description,price_tzs,period_days,is_active)
-- values('professional','Professional','Project analytics subscription',200000,30,true);
```

3. With Supabase CLI (or Edge Functions editor), deploy both bundled server files:

```
supabase functions deploy checkout --no-verify-jwt
supabase functions deploy payment-status --no-verify-jwt
```

Functions verify users and Pesapal payment status themselves, since IPN callbacks require public HTTP access. Never use this pattern for unrelated functions without equivalent authorization checks.
4. Register a Pesapal **GET IPN** callback pointing to:
`https://YOUR-PROJECT.supabase.co/functions/v1/payment-status`
Obtain `PESAPAL_IPN_ID` from Pesapal.
5. In Supabase -> Edge Functions -> Secrets configure:

```
PESAPAL_MODE=sandbox
PESAPAL_KEY=YOUR_SANDBOX_KEY
PESAPAL_SECRET=YOUR_SANDBOX_SECRET
PESAPAL_IPN_ID=YOUR_REGISTERED_IPN_ID
BCA_CALLBACK_URL=https://buildcontrol-africa.streamlit.app/
```

`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` should be available to Edge Functions in Supabase; verify the project secret configuration.
6. Test pending, completed, failed, reversed, double callbacks, payment mismatch and cancelled checkout; confirm the database subscription is extended *only* after gateway status confirms completed. Test reports and users with expired subscriptions.
7. Switch merchant keys and `PESAPAL_MODE=live` only after merchant approval, legal/tax review, reconciliation and actual live endpoint testing. Then set `PAYMENTS_ENABLED = "true"` in Streamlit **Secrets** (not GitHub).

**Important:** Each successful payment extends access by `period_days`. There is no automatic card/mobile-money rebilling yet. Users renew via new checkouts until recurring billing is separately implemented.

## D. Limits, honesty and safeguards
- PDF upload: 25 MB; extract text from first 80 pages (max 300 total). Scanned pages need OCR, not silently invented data.
- Individual saved source: 50 MB; live processing: at most 12 files / 100 MB combined. Larger P6 XMLs may need a dedicated worker/infrastructure.
- No automatic calculation of true SPI/CPI unless verified PV/EV/AC are available in timephased data. Imported baseline/reference dates require approval verification.
- Never upload confidential MKICC/CRCEG documents to the public prototype without proper authorization. Supabase storage RLS is a necessary control, but not a substitute for penetration testing, backups, privacy policies, data retention/deletion process or customer agreements.
- Streamlit Community Cloud is useful for staging and pilot traffic. High-volume multi-tenant processing, large XMLs and commercial-grade uptime likely require dedicated infrastructure/background jobs.
- SEO: public marketing sections and description help basic discovery, but **Streamlit alone is not an ideal indexable marketing site**. Before paid launch, add a domain, search-friendly landing pages, Google Search Console, analytics, terms, privacy and contact policies.

## Existing V2 files are preserved
`engine.py` and `adapters.py` are unchanged. Keep `packages.txt` (Java runtime for MS Project MPP).

## Test command

```
python -m pytest -q tests
```

## Product ownership
The software is intended as an independently branded project-controls platform. Import-file support does not imply official affiliation with Oracle Primavera or Microsoft Project.
