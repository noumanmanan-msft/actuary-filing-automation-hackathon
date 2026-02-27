# Actuary Filing Automation Lab

A Python web application that provides an AI-powered assistant for actuary filing automation, powered by **Azure AI Foundry** (OpenAI).

## Features

- Chat-based UI for asking actuary filing questions
- Azure AI Foundry / OpenAI backend for intelligent responses
- Conversation history maintained per session
- Container-ready with Dockerfile for Azure Container Apps

## Quick Start

### 1. Set up the environment

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Azure AI Foundry

Copy the example env file and fill in your Azure OpenAI credentials:

```bash
cp .env.example .env
```

Edit `.env` with your values:

| Variable | Description |
|---|---|
| `AZURE_OPENAI_ENDPOINT` | Your Azure OpenAI resource endpoint |
| `AZURE_OPENAI_API_KEY` | API key (or leave blank to use DefaultAzureCredential) |
| `AZURE_OPENAI_DEPLOYMENT` | Model deployment name (e.g. `gpt-4o`) |
| `AZURE_OPENAI_API_VERSION` | API version (default: `2024-12-01-preview`) |

### 3. Run locally

```bash
python app.py
```

Open http://localhost:8000 in your browser.

### 4. Run with Docker

```bash
docker build -t actuary-filing-app .
docker run -p 8000:8000 --env-file .env actuary-filing-app
```

## Project Structure

```
├── app.py                  # Flask web application
├── config.py               # Configuration from environment variables
├── foundry_service.py      # Azure AI Foundry / OpenAI chat service
├── templates/
│   └── index.html          # Chat UI
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container image definition
├── .env.example            # Environment variable template
└── README.md
```

## Next Steps

- Connect to a real Azure AI Foundry deployment
- Add document upload for filing analysis
- Containerize and deploy to Azure Container Apps
