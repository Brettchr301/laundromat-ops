# LaundromatOps

Operational reconciliation SaaS for laundromat operators. Operators forward their utility bills, card-system exports, bank statements, and payroll reports to a per-location ingest email address. The platform extracts the numbers with an LLM, normalizes everything into a single fact table, runs a five-rule reconciliation engine to surface shrinkage and variance, and emails a weekly digest.

## How It Works

```
Inbound email (Mailgun webhook)
        |
        v
Layer 1: Ingestion      — route by inbound address, archive raw docs to S3/R2
        |
        v
Layer 2: Extraction     — PDF/CSV parsing + Claude structured output (tool_use)
        |                 with per-document-type prompts and Pydantic schemas
        v
Layer 3: Normalization  — everything lands in NormalizedReading
                          (location, source_type, metric, value, period)
        |
        v
Layer 4: Reconciliation — 5 rules cross-check independent data sources
        |
        v
Layer 5: Reporting      — weekly HTML digest email, dashboard API, PDF/CSV export
```

## The 5 Reconciliation Rules

The core idea: a laundromat's data sources should agree with each other. Water consumption, card-system cycle counts, bank deposits, payroll hours, and vending inventory are independently reported — when they diverge beyond configurable thresholds, something is wrong (leaks, unrecorded cash, broken meters, theft, or data errors). Each rule produces an expected value, an actual value, a variance, a confidence score, and a severity (`info` / `warning` / `alert` / `critical`); any threshold breach is logged as an anomaly with a drill-down payload.

### 1. `utility_vs_card_cycles` — Water-implied cycles vs. card-system cycles
Divides metered water gallons by the configured average gallons-per-cycle (default 18.5) to get the number of wash cycles the water bill *implies*, then compares against the cycle count the card system reported. A card count materially below the water-implied count suggests unrecorded usage (e.g., cash cycles not flowing through the card system) or a water leak.
Default thresholds (absolute variance %): warning 15, alert 30, critical 50. Confidence band ±15% (configurable).

### 2. `card_vs_bank_revenue` — Card revenue vs. bank deposits
Takes card-system revenue, subtracts the configured processing fee (default 5%, accepts either `0.05` or `5` in config), and compares the expected net against actual bank deposits for the period. Deposits short of expected net revenue indicate settlement problems or missing funds.
Default thresholds: warning 5, alert 10, critical 20. (Tightest thresholds of any rule — money in the bank should match closely.)

### 3. `payroll_vs_txn_productivity` — Labor productivity vs. baseline
Computes transactions per payroll hour (card cycles ÷ payroll hours) for the current period and compares against the same ratio over the trailing 3 months. A significant drop in cycles-per-labor-hour flags overstaffing, time padding, or falling volume; a spike flags understaffing or missing payroll data. Skips if there is insufficient history.
Default thresholds: warning 25, alert 40, critical 60.

### 4. `soap_inventory_drawdown` — Vending inventory vs. vending sales
Reads soap inventory counts at the period boundaries (latest reading at/before start, earliest at/after end), computes units consumed, and compares against units sold per the vending records. Consumption exceeding sales is shrinkage in the vending operation.
Default thresholds: warning 10, alert 25, critical 50.

### 5. `pattern_anomaly` — Day-of-week statistical anomalies
Builds a per-day-of-week baseline (mean and standard deviation) from the trailing 12 weeks of daily card revenue (falls back to card cycles), then Z-scores each day in the current period against its weekday baseline. Days beyond the threshold (default |Z| > 2.5) are flagged individually; max |Z| ≥ 3.5 escalates to alert. Requires at least 4 historical data points per weekday and daily-granularity data.

All thresholds are per-location overridable via `LocationConfig`, a JSONB key/value table with temporal validity (`effective_from` / `effective_to`), so a config change applies only from its effective date forward.

## Tech Stack

- **API**: Python 3.12+, FastAPI, SQLAlchemy 2.0 (async + sync sessions), Pydantic v2
- **Database**: PostgreSQL (JSONB config, enum types), migrations via Alembic
- **Queue/Jobs**: Celery + Redis for extraction tasks, APScheduler for weekly reconciliation + digest cron
- **LLM extraction**: Anthropic Claude with structured output (tool_use) and per-document-type prompts (utility bill, card system, bank statement, payroll)
- **Ingestion**: Mailgun inbound webhook; raw documents archived to S3-compatible storage (Cloudflare R2)
- **Email out**: SMTP (SendGrid-compatible) HTML weekly digest
- **Frontend**: static HTML + Alpine.js + Chart.js dashboard (no build step)

## Project Layout

```
app/
  config.py          — pydantic-settings, loaded from .env
  main.py            — FastAPI app factory
  db/                — SQLAlchemy models (14 tables), session factories
  ingest/            — Mailgun webhook, domain routing, S3 archive
  extract/           — PDF/CSV/LLM extractors, prompt templates, schemas
  recon/             — engine, 5 rules (ABC-registered), threshold config
  reporting/         — weekly digest builder, email sender, PDF/CSV export
  api/               — REST route modules (ingest, recon, dashboard, export)
  tasks/             — Celery app, extraction tasks, APScheduler jobs
alembic/             — migration environment (generate the initial revision locally)
frontend/            — static dashboard
scripts/             — seed_demo.py (synthetic demo data), run_recon.py
templates/email/     — weekly digest HTML template
tests/               — pytest suite with factories and mocks
```

## Setup

1. Copy the environment template and fill in your own values:

   ```bash
   cp .env.example .env
   ```

2. Start Postgres and Redis:

   ```bash
   docker-compose up -d postgres redis
   ```

3. Install dependencies and migrate:

   ```bash
   pip install -r requirements.txt
   alembic revision --autogenerate -m "initial schema"
   alembic upgrade head
   ```

4. (Optional) Seed synthetic demo data — one fictional customer, two locations, six months of readings with deliberate shrinkage baked in:

   ```bash
   python scripts/seed_demo.py
   ```

5. Run the API and worker:

   ```bash
   uvicorn app.main:app --reload
   celery -A app.tasks.celery_app worker --loglevel=info
   ```

The interactive API docs are at `http://localhost:8000/docs`. API access uses an `X-API-Key` header (`lmo_<customer-uuid>`; in debug mode the `SECRET_KEY` also works).

## Running Tests

```bash
pytest tests/ -v
```

The suite covers the webhook, routing, extractors, prompts, schemas, each reconciliation rule, the engine, digest building, and email sending, using in-test factories and mocks (no external services required).

## Configuration

See `.env.example` for all settings: database URLs, Redis, Mailgun (inbound), Anthropic API key (extraction), S3/R2 (document archive), and SMTP (outbound digests). All values shown are placeholders.
