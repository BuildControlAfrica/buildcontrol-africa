# BuildControl Africa — Online MVP v1.0

**P6 Resource Assignments → Construction Cost Control Dashboard.**

What works now:
- Demo automatically loads when the website opens.
- Upload Primavera P6 `TASKRSRC` Excel (`.xlsx`, `.xlsm`) or equivalent `.csv`.
- Total Budget, WBS budgets, Activity budgets and Resource budgets.
- Detect zero-budget activities **that have a resource assignment** and missing costs.
- Optionally compare P6 total to manually entered, verified, VAT-exclusive BOQ/IPA target.
- Download Excel management report and activity budget CSV.

What is **not** included: P6 write-back, schedules/critical-path calculation, EVA/SPI/CPI/S-curve, authentication, cloud database, customer billing or role-based access. This is a read-only demonstration MVP.

## Go online directly (no Windows installation needed)

1. Open [GitHub](https://github.com/new) and create repository `buildcontrol-africa` (Public for a **demo with synthetic data only**). Don't enable "Add a README".
2. Extract the ZIP downloaded from ChatGPT. In your new repository use **Add file → Upload files** to upload the project files/folders. Required at repository root: `app.py`, `engine.py`, `requirements.txt`, `sample_demo.csv`. `README.md`, `.streamlit/config.toml` and `.gitignore` are recommended.
3. Open [Streamlit Community Cloud](https://share.streamlit.io), sign in with GitHub and authorize access to your repository.
4. Select **Create app**, choose GitHub repo `buildcontrol-africa`, branch `main`, file path `app.py` and **Deploy**.
5. The service will provide a website address ending in `.streamlit.app`. The app opens immediately in demo mode. Your repository updates will update the deployed app.

Docs: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy

**Security:** Never commit CRCEG/MKICC's schedule, BOQ, contracts or resource assignment exports. The ZIP intentionally includes only synthetic demo data. Do not upload confidential client data to public/third-party hosting without employer permission and appropriate security review. Streamlit Community Cloud is convenient for prototype/testing; a commercial system with paying customers needs strong tenant isolation, authorization, audit logs, proper database, privacy and deployment policies.

## Test locally (optional)

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m streamlit run app.py
```

## How P6 cost is calculated

The app sums `target_cost` (`Budgeted Cost`) per resource assignment, groups it by WBS / Activity ID / Resource ID, and compares the total with the optional verified target. Do not use this as a real BOQ reconciliation unless VAT, scope, allowances and mapping have been verified.
