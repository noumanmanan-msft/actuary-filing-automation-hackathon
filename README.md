# Actuary Filing Automation

**AI-powered catastrophe risk intelligence for insurance professionals.**

A production-ready Python web app that combines Azure OpenAI (GPT-5.2) with real-time data from government and commercial APIs to produce structured actuarial risk reports.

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
- **Secrets in Key Vault**: No secrets in code or environment variables at rest
- **Graceful degradation**: Tool failures return structured errors, don't crash the app
- **Structured logging**: JSON-compatible logs piped to Log Analytics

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

# Run
python app.py
# Open http://localhost:5000
```

## Deploy to Azure

### Prerequisites
- Azure CLI + Bicep CLI
- A resource group: `az group create -n rg-actuary-filing -l eastus2`

### Manual Deploy
```bash
# Build & push image
az acr build --registry <your-acr> --image actuary-filing-app:latest .

# Deploy infrastructure + app
az deployment group create \
  -g rg-actuary-filing \
  --template-file infra/main.bicep \
  --parameters \
    containerImage=<your-acr>.azurecr.io/actuary-filing-app:latest \
    azureOpenAiEndpoint=<endpoint> \
    azureOpenAiApiKey=<key> \
    tomorrowIoApiKey=<key>
```

### CI/CD (GitHub Actions)
The repo includes `.github/workflows/deploy.yml` that:
1. **Tests** — syntax check + health endpoint smoke test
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
