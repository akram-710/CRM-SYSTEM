[README.md](https://github.com/user-attachments/files/36297990/README.md)
# Namaa CRM

An Arabic-first, multilingual customer relationship management system with a Python standard-library API, SQLite storage, browser interface, and n8n webhook integration. No Python packages are needed for local use.

## Start on Windows

1. Install Python 3.10 or newer.
2. Double-click `start.bat` (or run `python server.py` in this folder).
3. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The SQLite database is created as `crm.sqlite3` in this directory. Keep a copy of that file as your backup.

## Included

- Arabic, English, French, and Spanish interface with RTL/LTR layout.
- Contacts, companies, deals, and follow-up tasks with create, edit, delete, and search.
- Dashboard totals, deal pipeline, recent activity, and task completion.
- CSV export with UTF-8 BOM for spreadsheet compatibility.
- JSON API for integrations and a health endpoint at `/api/health`.
- Optional n8n event delivery for record create/update/delete and a manual webhook sender.
- Docker Compose setup for running CRM and n8n together; SQLite and n8n data use persistent volumes.

## API

`GET /api/dashboard`, `GET /api/health`, `GET /api/activities`, and CRUD routes at `/api/contacts`, `/api/companies`, `/api/deals`, `/api/tasks`. List routes accept `?q=search-text`; create uses POST JSON, update uses PUT JSON at `/{id}`, and delete uses DELETE at `/{id}`. `GET /api/export` downloads CSV.

Example:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/contacts `
  -ContentType 'application/json' `
  -Body '{"name":"Sample Customer","email":"customer@example.com","status":"lead"}'
```

## n8n automation

Docker Desktop is required for the included Compose setup. In this folder run `docker compose up -d --build`, then open [http://127.0.0.1:5678](http://127.0.0.1:5678) to complete n8n's initial owner setup. Import `n8n-workflow.json`, activate **Namaa CRM Events**, then create/update/delete CRM records to trigger the workflow. Compose routes CRM webhooks internally to `http://n8n:5678/webhook/crm-events`.

To run n8n separately, configure `N8N_WEBHOOK_URL` with the active workflow's production webhook URL before starting `server.py`. To try any webhook without changing environment variables, open **Automation** in the CRM, enter a webhook URL, and send a test event.

## Boundaries

This is a functional local CRM foundation, not a production multi-user deployment. The server binds to localhost by default and has no user login, roles, or hosted backup. Keep it on a trusted machine; add authentication, HTTPS, access controls, and an operational backup plan before exposing it to a network. The included n8n workflow receives and normalizes events; business actions such as email or external-system updates must be added and configured in n8n.
