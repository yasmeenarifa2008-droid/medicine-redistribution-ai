# MedConnect
Medicine inventory, forecasting and responsible redistribution coordination prototype

The **AI Insights (Demo)** page presents explainable, rule-based summaries
from the existing inventory, expiry and forecast APIs. It is not a connected
AI model, does not assess clinical suitability, and cannot approve or dispatch
medicine.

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

For a legacy organization that has no login credentials, an administrator must
first call `PUT /api/admin/organizations/{id}/credentials` with its email and a
new password, then call the verification endpoint. Reviewer-only actions must
be performed through Swagger or a trusted administrative client; never put the
admin key in frontend code.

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

## Run backend tests

From `backend`:

```cmd
..\venv\Scripts\python.exe -m unittest discover -s tests
```
