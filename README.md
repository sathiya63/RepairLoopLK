# RepairLoopLK

RepairLoopLK is a repair-first community platform concept: help people discover repair services, submit repair requests, find second-life items, and connect with local repair communities.

## Project structure

- `index.html` — responsive frontend website.
- `app.py` — Flask API, account registration/login, repair request intake, provider interest, and community interest endpoints.
- `requirements.txt` — Python dependencies.
- `render.yaml` — Render Blueprint configuration for the Python web service.
- `.github/workflows/deploy-pages.yml` — automatic GitHub Pages deployment for the static frontend.

## Run locally

Requires Python 3.10 or newer.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The API health endpoint is http://127.0.0.1:5000/api/health.

By default, local development uses a SQLite database file named `repairloop.db`. Set `DATABASE_URL` to a managed PostgreSQL connection string for a persistent hosted database. Set a strong, private `SECRET_KEY` and `ADMIN_API_KEY` in production. Never commit real secrets to GitHub.

## API endpoints

- `GET /api/health` — service health.
- `POST /api/auth/register` — create an account (name, email, password, optional role/location).
- `POST /api/auth/login` — sign in and receive a bearer token.
- `GET /api/providers` — list verified repair providers; supports category, location, and q filters.
- `GET /api/marketplace` — list available second-life marketplace items.
- `POST /api/marketplace` — authenticated users can list an item.
- `POST /api/repair-requests` — submit a repair request.
- `POST /api/business-interest` — submit a repair-business listing for review. New profiles are hidden until verified.
- `POST /api/community/join` — submit community interest.
- `GET /api/my/repairs` — authenticated repair history endpoint (requests submitted while signed in are linked to the account).
- `GET /api/admin/pending-providers` — list business profiles awaiting review; requires `X-Admin-Key`.
- `POST /api/admin/providers/<id>/verify` — approve a provider; requires `X-Admin-Key`.

JSON requests should use the `Content-Type: application/json` header. Authenticated endpoints use `Authorization: Bearer <token>`.

## Deploying the static frontend

The GitHub Actions workflow deploys the frontend to GitHub Pages on pushes to `main`. In repository Settings → Pages, select **GitHub Actions** as the source. Then check the Actions tab for a successful deployment.

Expected URL: https://sathiya63.github.io/RepairLoopLK/

## Deploying the API

The included `render.yaml` describes a free Render web-service preview. Open the Render Blueprint page for this repository and review the plan before applying it:

https://dashboard.render.com/blueprint/new?repo=https://github.com/sathiya63/RepairLoopLK

For durable production data, configure `DATABASE_URL` with a managed PostgreSQL database and set a private `ADMIN_API_KEY` before accepting real customer requests. The default SQLite file on an ephemeral free hosting instance is not durable and can be lost during restarts or redeploys. A free web-service plan may also sleep when idle. Do not treat the demo as production-ready until persistent database backups, provider verification, privacy/terms, moderation, email notifications, and operational monitoring are configured.

## Current product limitations

- The displayed repair categories and marketplace cards are sample/demo content.
- Business-interest submissions are unverified and must be reviewed before public listing.
- Membership prices are illustrative only. No payments or subscriptions are processed.
- Do not publish real customer data until persistent storage, access controls, privacy notices, and backups are configured.
