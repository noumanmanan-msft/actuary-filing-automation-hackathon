using './main.bicep'

param appName = 'actuary-filing'
param location = 'eastus2'
param azureOpenAiModel = 'gpt-5.2-chat'
param azureOpenAiApiVersion = '2025-04-01-preview'

param azureOpenAiEndpoint = readEnvironmentVariable('AZURE_OPENAI_ENDPOINT')
param azureOpenAiApiKey = readEnvironmentVariable('AZURE_OPENAI_API_KEY')
param tomorrowIoApiKey = readEnvironmentVariable('TOMORROW_IO_API_KEY', '')
param flaskSecretKey = readEnvironmentVariable('FLASK_SECRET_KEY')
