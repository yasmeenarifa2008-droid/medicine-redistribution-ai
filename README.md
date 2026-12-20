# MedConnect
Medicine inventory, forecasting, and responsible redistribution prototype for
pharmacies, NGOs, healthcare centers, and hospitals with pharmacies.

The **AI Insights (Demo)** page presents explainable, rule-based summaries
from the existing inventory, expiry and forecast APIs. It is not a connected
AI model, does not assess clinical suitability, and cannot approve or dispatch
medicine.

The AI page has a local assistant that can search signed-in organization data
without an external AI call, and an optional OpenAI chat that sends its own
conversation text only; it does not attach MedConnect organization records.
Microphone input uses browser speech recognition when available, which may
process audio through the browser's speech service before sending the transcript
to OpenAI. Set `OPENAI_API_KEY` in the private `backend/.env` to enable OpenAI.
Keep the key on the backend, never in frontend configuration. OpenAI states API
inputs and outputs are not used to train models by default, but abuse-monitoring
logs may retain content for up to 30 days; Zero Data Retention requires approval.
Do not enter sensitive or patient information in external AI chat.

## Run the backend

From the repository root in Windows CMD:

```cmd
cd /d backend
if not exist ..\venv\Scripts\python.exe python -m venv ..\venv
..\venv\Scripts\python.exe -m pip install -r requirements.txt
..\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --log-level debug
```

Open `http://127.0.0.1:8000/docs` for Swagger. Start Uvicorn from the `backend`
directory because the SQLite URL is relative to the current working directory.

On startup, the backend migrates the older `organizations` table to the current
schema when needed. It maps the old email and address/city values to
`contact_email` and `location`, while retaining existing organization IDs,
verification values, phone numbers, active status, and related foreign-key
references. Keep a backup of `backend/medicine.db` before starting a version
that includes a database migration.

## Local authentication setup

Copy `backend/.env.example` to `backend/.env` and replace the placeholder with
a unique random admin key (for example, generate one with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`). The key is
used only for reviewer actions in the prototype; do not commit `backend/.env`.

New organization registrations can sign in immediately and manage their own
data. They remain unverified until reviewed, so they cannot appear as verified
partners or receive redistribution stock. They may submit requests, but an
administrator must verify the organization before approving a transfer. In Swagger, use
`GET /api/admin/organizations/pending` with the `X-Admin-Key` header to review
registrations, then use `POST /api/admin/organizations/{id}/verify` or
`/reject`. Organization API access uses expiring bearer sessions. This demo
authentication is not a production identity or role-management system.

## Organization review portal

Set `ADMIN_EMAIL`, `ADMIN_PASSWORD` (at least 12 characters), and optionally
`ADMIN_DISPLAY_NAME` in the private `backend/.env` file before starting the
backend. On startup, the first administrator is created only if that email is
not already registered; later starts do not reset its password. Sign in at
`http://localhost:5173/admin`. An authenticated administrator can create
additional named admin accounts through `POST /api/admin/users`. The existing
`X-Admin-Key` reviewer API remains available for compatibility; never put that
key in frontend code.

Organizations can add latitude/longitude coordinates and upload PDF, PNG, or
JPEG verification certificates from the Organization Profile page. Only
authenticated administrators can download the stored files, and they are kept
in `backend/private_uploads` by default, outside the static frontend directory.
If a verified organization changes its location or uploads a new certificate,
it returns to pending verification. Administrators can open submitted
coordinates in OpenStreetMap.

This local prototype stores certificate bytes on backend disk without
encryption at rest. Before production, deploy behind HTTPS, configure
restricted encrypted object storage and backups, and add operational controls
for administrator MFA, audit trails, retention, and incident response. Do not
use real or sensitive organization documents in a public demo deployment.

For a legacy organization that has no login credentials, an administrator must
first call `PUT /api/admin/organizations/{id}/credentials` with its email and a
new password, then call the verification endpoint. Reviewers can use the
separate `/admin` portal or Swagger/trusted administrative clients. Never put
the admin key in frontend code.

Signed-in organizations can create and edit their own inventory batches, record
daily consumption through `/api/consumption/`, and view forecasts based on that
history. Synthetic demo history is added only when the organization has no
consumption records. New inventory batches remain unlisted until their owner enters an explicit
surplus quantity and submits an offer from the Redistribution page. Only the
approved offered quantity is visible to other organizations; remaining stock
stays private. Reviewers can inspect offers
with `GET /api/admin/redistribution/offers/pending`, then approve or reject
them through the corresponding `/approve` or `/reject` endpoints. Only
verified organizations' approved, unexpired batches appear to partner
organizations. Redistribution approvals are reviewer-gated; completed
transfers update both the transfer and request status.

## Run the frontend

In a second terminal from the repository root:

```cmd
cd frontend
copy .env.example .env.local
npm.cmd ci
npm.cmd run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`).
The frontend calls the backend at `http://127.0.0.1:8000` by default. Change
`VITE_API_BASE_URL` in `frontend/.env.local` only if the backend uses another
URL. Newly registered organizations can sign in immediately; administrator
verification is still required before redistribution. Forecasting demo
history is synthetic and clearly labelled as such.

If no partner surplus is listed, an organization can submit an open medicine
request. Active, verified partners can match an exact medicine-name request to
their approved surplus; matched stock is reserved until reviewer approval,
rejection or cancellation.

## Downloadable reports

The Reports page provides filtered inventory CSV export and a downloadable
PDF report with organization name, generation date, inventory/expiry summary,
filtered inventory details, and redistribution request statuses. Report
generation runs in the browser using data fetched for the signed-in
organization; generated documents are not uploaded to MedConnect.

## Bulk inventory CSV import

The Inventory page accepts UTF-8 CSV files using the downloadable template.
Required columns are `medicine_name`, `manufacturer`, `batch_number`,
`manufacturing_date`, `expiry_date`, and `quantity`; `storage_requirements` is
optional. Dates must use `YYYY-MM-DD`. The interface previews up to 10 sample
rows and reports validation or duplicate errors before saving. Imports are
all-or-nothing, organization-scoped, limited to 10 MB and 10,000 data rows, and
create unlisted batches; importing never automatically offers stock to another
organization.

## Run backend tests

From `backend`:

```cmd
..\venv\Scripts\python.exe -m unittest discover -s tests
```
