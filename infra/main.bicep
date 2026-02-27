targetScope = 'resourceGroup'

// ── Parameters ──────────────────────────────────────────────────────
@minLength(1)
@maxLength(64)
@description('Name prefix for all resources')
param appName string = 'actuary-filing'

@description('Azure region for all resources')
param location string = resourceGroup().location

@description('Container image (set by CI/CD)')
param containerImage string = 'mcr.microsoft.com/hello-world:latest'

@secure()
@description('Azure OpenAI endpoint URL')
param azureOpenAiEndpoint string

@secure()
@description('Azure OpenAI API key')
param azureOpenAiApiKey string

@description('Azure OpenAI model deployment name')
param azureOpenAiModel string = 'gpt-5.2-chat'

@description('Azure OpenAI API version')
param azureOpenAiApiVersion string = '2025-04-01-preview'

@secure()
@description('Tomorrow.io API key')
param tomorrowIoApiKey string = ''

@secure()
@description('Flask secret key')
param flaskSecretKey string = newGuid()

// ── Variables ───────────────────────────────────────────────────────
var uniqueSuffix = uniqueString(resourceGroup().id)
var acrName = replace('${appName}acr${uniqueSuffix}', '-', '')
var kvName = '${appName}-kv-${take(uniqueSuffix, 6)}'
var lawName = '${appName}-law'
var aiName = '${appName}-ai'
var envName = '${appName}-env'
var appServiceName = '${appName}-app'

// ── Log Analytics Workspace ─────────────────────────────────────────
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: lawName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

// ── Application Insights ────────────────────────────────────────────
resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: aiName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
  }
}

// ── Azure Container Registry ────────────────────────────────────────
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: true
  }
}

// ── Key Vault (secrets store) ───────────────────────────────────────
resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: kvName
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

// Key Vault secrets
resource secretOpenAiEndpoint 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'azure-openai-endpoint'
  properties: { value: azureOpenAiEndpoint }
}
resource secretOpenAiKey 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'azure-openai-api-key'
  properties: { value: azureOpenAiApiKey }
}
resource secretTomorrowIo 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'tomorrow-io-api-key'
  properties: { value: tomorrowIoApiKey }
}
resource secretFlask 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'flask-secret-key'
  properties: { value: flaskSecretKey }
}

// ── Container Apps Environment ──────────────────────────────────────
resource containerEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: envName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

// ── Container App ───────────────────────────────────────────────────
resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: appServiceName
  location: location
  properties: {
    managedEnvironmentId: containerEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
      }
      registries: [
        {
          server: acr.properties.loginServer
          username: acr.listCredentials().username
          passwordSecretRef: 'acr-password'
        }
      ]
      secrets: [
        { name: 'acr-password', value: acr.listCredentials().passwords[0].value }
        { name: 'openai-endpoint', value: azureOpenAiEndpoint }
        { name: 'openai-key', value: azureOpenAiApiKey }
        { name: 'tomorrow-key', value: tomorrowIoApiKey }
        { name: 'flask-secret', value: flaskSecretKey }
        { name: 'appinsights-cs', value: appInsights.properties.ConnectionString }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: containerImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'AZURE_OPENAI_ENDPOINT', secretRef: 'openai-endpoint' }
            { name: 'AZURE_OPENAI_API_KEY', secretRef: 'openai-key' }
            { name: 'AZURE_OPENAI_MODEL', value: azureOpenAiModel }
            { name: 'AZURE_OPENAI_API_VERSION', value: azureOpenAiApiVersion }
            { name: 'TOMORROW_IO_API_KEY', secretRef: 'tomorrow-key' }
            { name: 'FLASK_SECRET_KEY', secretRef: 'flask-secret' }
            { name: 'FLASK_ENV', value: 'production' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-cs' }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 30
              failureThreshold: 3
            }
            {
              type: 'Readiness'
              httpGet: { path: '/ready', port: 8000 }
              periodSeconds: 10
              failureThreshold: 3
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
        rules: [
          {
            name: 'http-scaling'
            http: { metadata: { concurrentRequests: '20' } }
          }
        ]
      }
    }
  }
}

// ── Outputs ─────────────────────────────────────────────────────────
output appUrl string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
output acrLoginServer string = acr.properties.loginServer
output logAnalyticsWorkspaceId string = logAnalytics.id
output appInsightsConnectionString string = appInsights.properties.ConnectionString
output keyVaultName string = keyVault.name
