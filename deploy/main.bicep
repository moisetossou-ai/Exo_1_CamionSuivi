@description('Préfixe standard des ressources (ex. tourcontrole)')
param appName string = 'tourcontrole'

@description('Région Azure pour le déploiement')
param location string = resourceGroup().location

@description('Image Docker du conteneur Tour de Contrôle')
param containerImage string = 'mcr.microsoft.com/azuredocs/containerapps-helloworld:latest'

@description('Serveur ACR privé (ex. acrtourcontrole123456.azurecr.io)')
param acrServer string = ''

@description('Utilisateur Admin ACR (optionnel si image publique)')
param acrUsername string = ''

@secure()
@description('Mot de passe Admin ACR (optionnel si image publique)')
param acrPassword string = ''

@description('Client ID pour Microsoft Entra ID (MSAL)')
param entraClientId string = ''

@description('Tenant ID pour Microsoft Entra ID (MSAL)')
param entraTenantId string = ''

var uniqueSuffix = substring(uniqueString(subscription().subscriptionId, resourceGroup().id), 0, 6)
var cosmosAccountName = 'cosmos-${appName}-${uniqueSuffix}'
var mapsAccountName = 'maps-${appName}-${uniqueSuffix}'
var databaseName = 'TourDeControleDB'
var containerName = 'production_state'
var logAnalyticsName = 'law-${appName}-${uniqueSuffix}'
var environmentName = 'cae-${appName}-${uniqueSuffix}'
var containerAppName = 'app-${appName}'

var usePrivateRegistry = !empty(acrServer) && !empty(acrUsername) && !empty(acrPassword)

// 1. Azure Cosmos DB (NoSQL, Serverless)
resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: cosmosAccountName
  location: location
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    capabilities: [
      {
        name: 'EnableServerless'
      }
    ]
    locations: [
      {
        locationName: location
        failoverPriority: 0
        isZoneRedundant: false
      }
    ]
  }
}

resource cosmosDatabase 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmosAccount
  name: databaseName
  properties: {
    resource: {
      id: databaseName
    }
  }
}

resource cosmosStateContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = {
  parent: cosmosDatabase
  name: containerName
  properties: {
    resource: {
      id: containerName
      defaultTtl: -1
      partitionKey: {
        paths: [
          '/id'
        ]
        kind: 'Hash'
      }
    }
  }
}

// 1b. Azure Maps (Routage Poids Lourd & Trafic Live)
resource azureMaps 'Microsoft.Maps/accounts@2023-06-01' = {
  name: mapsAccountName
  location: 'global'
  sku: {
    name: 'G2'
  }
  kind: 'Gen2'
  properties: {
    disableLocalAuth: false
  }
}

// 2. Log Analytics & Container Apps Environment
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: logAnalyticsName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: environmentName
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

var baseSecrets = [
  {
    name: 'cosmos-key'
    value: cosmosAccount.listKeys().primaryMasterKey
  }
  {
    name: 'azure-maps-key'
    value: azureMaps.listKeys().primaryKey
  }
]

var registrySecrets = usePrivateRegistry ? [
  {
    name: 'acr-password'
    value: acrPassword
  }
] : []

// 3. Container App Principale
resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: containerAppName
  location: location
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
      }
      registries: usePrivateRegistry ? [
        {
          server: acrServer
          username: acrUsername
          passwordSecretRef: 'acr-password'
        }
      ] : []
      secrets: concat(baseSecrets, registrySecrets)
    }
    template: {
      containers: [
        {
          name: 'backend'
          image: containerImage
          resources: {
            cpu: json('0.5')
            memory: '1.0Gi'
          }
          env: [
            {
              name: 'COSMOS_ENDPOINT'
              value: cosmosAccount.properties.documentEndpoint
            }
            {
              name: 'COSMOS_KEY'
              secretRef: 'cosmos-key'
            }
            {
              name: 'COSMOS_DATABASE'
              value: databaseName
            }
            {
              name: 'COSMOS_CONTAINER'
              value: containerName
            }
            {
              name: 'ENTRA_CLIENT_ID'
              value: entraClientId
            }
            {
              name: 'ENTRA_TENANT_ID'
              value: entraTenantId
            }
            {
              name: 'AZURE_MAPS_SUBSCRIPTION_KEY'
              secretRef: 'azure-maps-key'
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
      }
    }
  }
}

output appUrl string = 'https://${containerApp.properties.configuration.ingress.fqdn}'
output cosmosEndpoint string = cosmosAccount.properties.documentEndpoint
output mapsAccountName string = azureMaps.name