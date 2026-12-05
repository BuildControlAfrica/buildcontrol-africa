# BuildControl Africa — Project Intelligence Platform

**P6 / MS Project / Excel → Executive dashboard → EVM analysis → native Excel management report.**

## Formats supported

| Input | What is read | Notes |
|---|---|---|
| Primavera `.xer` | Activities, WBS, resource assignments, costs, imported dates | P6 target dates ≠ verified approved baseline |
| Primavera `.xml` | Activities and resource assignments when present | Some P6 schema variants may require further mapping |
| Microsoft Project `.mpp` / `.mpx` | Tasks and cost information via MPXJ/Java | Java runtime needed; version-specific compatibility must be tested |
| Microsoft Project MSPDI `.xml` | Tasks, baseline/current dates, assignments, task costs | Summary tasks omitted; residual task costs separated |
| Excel `.xlsx`, `.xlsm`, `.csv` | P6 TASKRSRC, Activities, timephased EVM, or generic task+budget | Import column labels must be recognizable |

## How to get reliable EVM

Upload **timephased data** as an Excel or CSV file with these column headings:

`Date,PV,EV,AC`

Use weekly or monthly values. The sidebar checkbox controls **cumulative** vs **period** values.

- **SPI = EV / PV**, **CPI = EV / AC**
- **SV = EV - PV**, **CV = EV - AC**
- **BAC** = entered approved BAC or a qualified loaded-budget fallback
- **EAC = BAC / CPI** is only a simple scenario estimate.

EVM is deliberately withheld if the required source fields are missing. A cost distribution estimated from start/finish dates is **indicative only and NOT approved baseline PV**. The P6 XER does **not** by itself establish a timephased PV/EV/AC S-Curve.

## Excel output

The downloadable workbook includes:

1. **Dashboard** — readable KPI blocks, EVM snapshot (only when supplied), native editable WBS and S-Curve charts.
2. **WBS Budget**, **Activity Budget**, **Resource Budget** — traceable cost summaries.
3. **QA Issues** — zero-cost activities, missing costs, invalid IDs/dates and missing assignments where Activities data is present.
4. **Schedule** and **S-Curve** — when source data exists.
5. **EVM Analysis** — linked formulas for SPI, CPI, SV, CV and indicative EAC.
6. **Management Findings** — source completeness, baseline warnings and next evidence required.

## Deploy update to existing Streamlit app

Keep the current GitHub repo `BuildControlAfrica/buildcontrol-africa`. Use **Add file → Upload files** to upload/replace these root files:

- `app.py`
- `engine.py`
- `adapters.py` (new)
- `requirements.txt`
- `packages.txt` (new; Java required for `.mpp`)
- `README.md`

Commit changes to the **main** branch; Streamlit Cloud will automatically rebuild the existing deployment. **Do not create a second app.** If deployment dependencies fail, open Streamlit app logs and verify Java/MPXJ installation.

### Theme (optional)

Add the included `.streamlit/config.toml` in the same repository using **Add file → Create new file** with filename `.streamlit/config.toml` and paste its contents.

## Data and commercial readiness

This is a **public pilot, not yet a production SaaS**. It does not have customer authentication, tenant isolation, database persistence, payment gateway, audit logging, contractual EOT engine, background jobs or independent security review. **Never upload confidential employer/client files unless cloud processing has been approved.** The app processes uploaded data in-session; file contents are not published in the GitHub repository. MS Project and P6 parser variants should be validated against representative real exports before offering commercial SLAs.

Do not place `.mpp`, `.xer`, client Excel, passwords, API keys or commercial BOQs in a public GitHub repository.

## Local test

```bash
pip install -r requirements.txt
streamlit run app.py
python tests/test_adapters.py
```
