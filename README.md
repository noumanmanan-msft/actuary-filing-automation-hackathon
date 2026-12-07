# Actuary Filing Automation

**AI-powered catastrophe risk intelligence for insurance professionals.**

A Python demonstration web app that combines Azure OpenAI (GPT-5.2) with real-time data from government and commercial APIs to produce structured actuarial risk reports. Review the security and deployment limitations below before exposing it to customers.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                        Azure Cloud                               │
│                                                                  │
│  ┌──────────────┐    ┌──────────────────────────────────────┐   │
│  │  Azure       │    │  Azure Container Apps                 │   │
│  │  Container   │───▶│  ┌────────────────────────────────┐  │   │
│  │  Registry    │    │  │  Flask + Gunicorn               │  │   │
│  └──────────────┘    │  │  ┌───────────┐  ┌───────────┐  │  │   │
│                      │  │  │ Chat UI   │  │ Tool Loop │  │  │   │
│  ┌──────────────┐    │  │  │ (Markdown)│  │ (5 rounds)│  │  │   │
│  │  Azure       │    │  │  └───────────┘  └─────┬─────┘  │  │   │
│  │  Key Vault   │───▶│  │                       │        │  │   │
│  │  (Secrets)   │    │  └───────────────────────┼────────┘  │   │
│  └──────────────┘    │                          │           │   │
│                      │  Auto-scale: 1-5 replicas            │   │
│  ┌──────────────┐    │  Health: /health, /ready             │   │
│  │  Application │    └──────────┬───────────────────────────┘   │
│  │  Insights    │◀──────────────┘                               │
│  │  + Log       │                                               │
│  │  Analytics   │        ┌──────────────────┐                   │
│  └──────────────┘        │  Azure OpenAI    │                   │
│                          │  (GPT-5.2-chat)  │                   │
│                          │  Function Calling│                   │
│                          └────────┬─────────┘                   │
└───────────────────────────────────┼──────────────────────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    ▼               ▼               ▼
            ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
            │ NWS / NOAA  │ │ FEMA        │ │ Tomorrow.io │
            │ Alerts      │ │ Disasters   │ │ Fire Index  │
            │ Forecasts   │ │ Funding     │ │ Weather     │
            └─────────────┘ └─────────────┘ └─────────────┘
                    │               │               │
                    ▼               ▼               ▼
            ┌─────────────┐ ┌─────────────┐ ┌─────────────┐
            │ USGS        │ │ Census      │ │ NASA FIRMS  │
            │ Earthquakes │ │ Demographics│ │ Fire Data   │
            └─────────────┘ └─────────────┘ └─────────────┘
                    (via generic fetch_api tool)
```

The text diagram is conceptual. The Bicep template writes secrets to both Key Vault
and Container Apps; the application currently reads environment variables, not Key
Vault references. The template does not deploy Entra authentication, APIM, Cosmos
DB, private endpoints or VNet isolation. Legacy editable diagrams are quarantined
locally pending distribution approval and are not part of the public source.

## Azure Services Required

| Service | Purpose | SKU |
|---------|---------|-----|
| **Azure Container Apps** | Hosts the web app with auto-scaling (1-5 replicas) | Consumption |
| **Azure Container Registry** | Stores Docker images | Basic |
| **Azure OpenAI** | GPT-5.2-chat with function calling | Standard |
| **Azure Key Vault** | Stores API keys & secrets securely | Standard |
| **Azure Log Analytics** | Centralized log collection | Pay-per-GB |
| **Application Insights** | APM, distributed tracing, metrics | Workspace-based |

### Resilience Features

- **Auto-scaling**: 1–5 replicas based on HTTP concurrency (20 concurrent requests/replica)
- **Health probes**: `/health` (liveness) + `/ready` (readiness) with automatic restart on failure
- **Rate limiting**: Per-IP, per-minute (configurable, default 20 req/min)
- **Security headers**: HSTS, X-Frame-Options, CSP, XSS protection
- **Non-root container**: Runs as `appuser` inside the container
- **Secret parameters**: Secure Bicep parameters populate Key Vault and Container Apps secrets; application configuration is injected as environment variables
- **Graceful degradation**: Tool failures return structured errors, don't crash the app
- **Privacy-conscious telemetry**: Optional metadata-only spans and counters; no prompts, responses, raw client IPs, request URLs, headers or exception messages

---

## Quick Start (Local)

```bash
# Clone
git clone https://github.com/noumanmanan-msft/actuary-filing-automation-hackathon.git
cd actuary-filing-automation-hackathon

# Setup
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your Azure OpenAI and Tomorrow.io keys
# Leave Application Insights blank unless using your own resource.

# Run
python app.py
# Open http://localhost:5000
```

Local development uses `FLASK_ENV=development` from `.env.example`. A blank
`FLASK_SECRET_KEY` generates a random process-local signing key, resetting sessions
after restart. Set a stable random key if persistence is needed. Production requires
a securely generated `FLASK_SECRET_KEY` of at least 32 characters:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Keep the generated value private and configure it through your deployment secret
store. Production cookies are Secure, HttpOnly and SameSite=Lax; local HTTP
development disables Secure only. The development server binds to loopback and
debug is off unless `FLASK_DEBUG=1` is explicitly set in development.

## Deploy to Azure

### Prerequisites
- Azure CLI + Bicep CLI
- Your own Azure subscription, Azure OpenAI resource/model deployment and keys.
- A resource group in your chosen region: `az group create -n <your-resource-group> -l <your-region>`
- An existing registry for the image build, or first deploy the template with its default bootstrap image, then build into the returned registry and redeploy.

### Manual Deploy
```bash
# Build & push image
az acr build --registry <your-acr> --image actuary-filing-app:latest .

# Deploy infrastructure + app using an ignored, private parameter file.
# Put secure parameter values in this file, not in shell history.
az deployment group create \
  -g <your-resource-group> \
  --template-file infra/main.bicep \
  --parameters @deployment.secrets.json \
  --only-show-errors --output none
```

The ARM parameter file must provide `azureOpenAiEndpoint`, `azureOpenAiApiKey`,
`flaskSecretKey` and your `containerImage`; `tomorrowIoApiKey` is optional.
Use standard ARM parameter-file syntax and restrictive filesystem permissions.
`deployment.secrets.json` is ignored by Git and Docker. Do not copy your local
environment, cloud CLI state or a full working-directory archive to customers.

Alternatively, `infra/main.bicepparam` reads `AZURE_OPENAI_ENDPOINT`,
`AZURE_OPENAI_API_KEY`, `FLASK_SECRET_KEY` and optional `TOMORROW_IO_API_KEY` from
your shell environment. Review its non-secret name/region settings, then use
`--parameters infra/main.bicepparam`. Compiling this parameter file materializes
secret values: keep generated `*.parameters.json` files private (they are ignored)
and never attach them to a report or commit them.

### CI/CD (GitHub Actions)
The repo includes `.github/workflows/deploy.yml` that:
1. **Tests** — syntax check, offline security regression tests + health endpoint smoke test
2. **Builds** — Docker image → Azure Container Registry
3. **Deploys** — Bicep infra + container update with post-deploy smoke test

Required GitHub Secrets:
| Secret | Description |
|--------|-------------|
| `AZURE_CLIENT_ID` | Service principal app ID (OIDC) |
| `AZURE_TENANT_ID` | AAD tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Azure subscription ID |
| `AZURE_OPENAI_ENDPOINT` | OpenAI endpoint URL |
| `AZURE_OPENAI_API_KEY` | OpenAI API key |
| `TOMORROW_IO_API_KEY` | Tomorrow.io key |
| `FLASK_SECRET_KEY` | Flask session secret |

Set repository variables `AZURE_RESOURCE_GROUP` and `AZURE_APP_NAME` to your own
resource group and preferred resource prefix (generic defaults are supplied).
OIDC write permission is limited to deployment jobs. Scope the federated Azure
identity to the target resource group and restrict deployment environments/branches.

### Security and operational limitations

- There is no application authentication or tenant isolation. Add an approved
  authentication/access-control layer before exposing customer information.
- Flask sessions are signed, not encrypted. Conversation history is stored in
  client cookies, subject to browser size limits; do not enter secrets or sensitive
  customer data. Rate limiting is in-memory per worker, not a distributed abuse
  control. A trusted proxy configuration is needed before relying on forwarded IPs.
- The default deployment retains ACR admin credentials and duplicates secrets in
  Key Vault and Container Apps to avoid a disruptive authentication migration.
  Recommended follow-up: user-assigned managed identity with `AcrPull`, Key Vault
  secret references and narrowly scoped RBAC, followed by removal of admin
  credentials after successful image-pull/secret-resolution verification.
- Application Insights is disabled when its connection string is blank. The
  template configures only the resource it creates in your deployment. Automatic
  HTTP instrumentation is intentionally disabled to avoid URL/key/IP leakage;
  only metadata-only application request/chat spans and counters are exported.
  Entra-only ingestion requires an authenticated exporter and corresponding RBAC
  before disabling local authentication. Exporter logging is not an application
  log-content collection pipeline.
- Generic API fetching requires allowlisted HTTPS hosts. Only same-origin GET
  redirects are followed, up to three hops; cross-origin and POST redirects are
  rejected to avoid forwarding credentials. Errors are explicit but contain no
  upstream exception details. Tool credentials are redacted from responses.
- Markdown rendering uses pinned, integrity-checked Marked and DOMPurify scripts
  and a nonce-based CSP. Remote images in model responses are blocked to prevent
  tracking. Browser assets still require access to the configured public CDNs.
- Legacy diagrams and their historical versions require owner review; untracking
  does not remove anything from Git history. Scan history before distribution.

Run the offline regression suite with `python -m unittest discover -s tests -v`.

---

## Data Tools (7 total)

| Tool | Source | Auth |
|------|--------|------|
| `get_nws_active_alerts` | NWS (api.weather.gov) | None |
| `get_nws_forecast` | NWS (api.weather.gov) | None |
| `get_fema_disaster_declarations` | FEMA Open API | None |
| `get_fema_public_assistance` | FEMA Open API | None |
| `get_noaa_storm_events` | NOAA NCDC | None |
| `get_tomorrow_io_weather` | Tomorrow.io | API Key |
| `fetch_api` | Any allow-listed domain | Varies |

---

## Project Structure

```
├── app.py                 # Flask app (production-hardened)
├── config.py              # Environment-based configuration
├── foundry_service.py     # Azure OpenAI chat + tool loop
├── data_tools.py          # Real-time API client functions
├── tool_definitions.py    # OpenAI function-calling schemas
├── gunicorn.conf.py       # Production WSGI config
├── Dockerfile             # Production container (non-root)
├── azure.yaml             # Azure Developer CLI config
├── templates/
│   └── index.html         # Chat UI with markdown rendering
├── infra/
│   ├── main.bicep         # Azure infrastructure (IaC)
│   └── main.bicepparam    # Parameter defaults
└── .github/
    └── workflows/
        └── deploy.yml     # CI/CD pipeline
```
