// Allerta Consumatori on Azure: resources inside the resource group (consumption-only, no fixed costs).
targetScope = 'resourceGroup'

param location string
param aiLocation string
param tags object
param alertEmail string
param image string
param ghcrUser string
@secure()
param ghcrToken string
@secure()
param telegramToken string
@secure()
param telegramAdminChat string
@allowed(['off', 'on'])
param telegramMode string
@secure()
param datasetToken string
@allowed(['off', 'on'])
param datasetMode string
param tokensAlertPerDay int

var storageName = 'stallertaproditn001'
var runJobName = 'caj-allerta-run-prod-itn-001'
var deploymentName = 'gpt-4.1-mini'
// built-in role definition id (checked with: az role definition list --name "<role>" --query [].name)
var openAiUserRoleId = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd' // Cognitive Services OpenAI User
// SQLite on SMB: no byte-range locks (every writer takes dati/giro.lock first); files owned by the image user 10001
var shareMountOptions = 'uid=10001,gid=10001,file_mode=0660,dir_mode=0770,nobrl'

// ---------------- storage: the archive (share "data") and the generated posts (share "output") ----------------
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource fileService 'Microsoft.Storage/storageAccounts/fileServices@2023-05-01' = {
  parent: storage
  name: 'default'
  properties: {
    // soft delete protects the shares from a wrong deletion
    shareDeleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource dataShare 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: fileService
  name: 'data'
  properties: {
    shareQuota: 5
    accessTier: 'TransactionOptimized'
  }
}

resource outputShare 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = {
  parent: fileService
  name: 'output'
  properties: {
    shareQuota: 5
    accessTier: 'TransactionOptimized'
  }
}

resource storageLock 'Microsoft.Authorization/locks@2020-05-01' = {
  scope: storage
  name: 'lock-nodelete'
  properties: {
    level: 'CanNotDelete'
    notes: 'Holds the archive of the Telegram channel: delete only on purpose.'
  }
}

// ---------------- logs and Container Apps environment ----------------
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-allerta-prod-itn-001'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.05') }
  }
}

// consumption-only environment: no workloadProfiles
resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-allerta-prod-itn-001'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource dataStorage 'Microsoft.App/managedEnvironments/storages@2024-03-01' = {
  parent: environment
  name: 'data'
  properties: {
    azureFile: {
      accountName: storage.name
      accountKey: storage.listKeys().keys[0].value
      shareName: dataShare.name
      accessMode: 'ReadWrite'
    }
  }
}

resource outputStorage 'Microsoft.App/managedEnvironments/storages@2024-03-01' = {
  parent: environment
  name: 'output'
  properties: {
    azureFile: {
      accountName: storage.name
      accountKey: storage.listKeys().keys[0].value
      shareName: outputShare.name
      accessMode: 'ReadWrite'
    }
  }
}

// ---------------- AI: gpt-4.1-mini, Entra ID only ----------------
resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-allerta-prod-itn-001'
  location: location
  tags: tags
}

resource ai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'ais-allerta-prod-weu-001'
  location: aiLocation
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: 'ais-allerta-prod-weu-001'
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource model 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: ai
  name: deploymentName
  // 20,000 tokens per minute: a run uses ~2,500 tokens per notice; the cap is also a brake on spending
  sku: {
    name: 'Standard'
    capacity: 20
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-4.1-mini'
      version: '2025-04-14'
    }
    // the reader is validated on this version (golden set): no silent upgrade while it is supported
    versionUpgradeOption: 'OnceCurrentVersionExpired'
  }
}

resource openAiUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: ai
  name: guid(ai.id, identity.id, openAiUserRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', openAiUserRoleId)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// ---------------- the two scheduled jobs ----------------
var jobEnv = [
  { name: 'ALLERTA_AI_ENDPOINT', value: ai.properties.endpoint }
  { name: 'ALLERTA_AI_DEPLOYMENT', value: deploymentName }
  { name: 'ALLERTA_TELEGRAM', value: telegramMode }
  { name: 'ALLERTA_LOCK_TTL_MINUTES', value: '25' }
  { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
  { name: 'TZ', value: 'Europe/Rome' }
  { name: 'TELEGRAM_TOKEN', secretRef: 'telegram-token' }
  { name: 'ALLERTA_TELEGRAM_ADMIN_CHAT', secretRef: 'telegram-admin-chat' }
]
var jobSecrets = [
  { name: 'telegram-token', value: telegramToken }
  { name: 'telegram-admin-chat', value: telegramAdminChat }
  { name: 'ghcr-token', value: ghcrToken }
]
// open dataset: only the run job publishes it, the replies job does not get the token
var runEnv = concat(jobEnv, [
  { name: 'ALLERTA_DATASET', value: datasetMode }
  { name: 'ALLERTA_DATASET_REPO', value: 'francescocagnetta/allerta-consumatori-dati' }
  { name: 'ALLERTA_DATASET_TOKEN', secretRef: 'dataset-token' }
])
var runSecrets = concat(jobSecrets, [
  { name: 'dataset-token', value: datasetToken }
])
var jobRegistries = [
  {
    server: 'ghcr.io'
    username: ghcrUser
    passwordSecretRef: 'ghcr-token'
  }
]
var jobVolumes = [
  {
    name: 'data'
    storageType: 'AzureFile'
    storageName: dataStorage.name
    mountOptions: shareMountOptions
  }
  {
    name: 'output'
    storageType: 'AzureFile'
    storageName: outputStorage.name
    mountOptions: shareMountOptions
  }
]
var jobMounts = [
  { volumeName: 'data', mountPath: '/mnt/data' }
  { volumeName: 'output', mountPath: '/mnt/output' }
]

resource runJob 'Microsoft.App/jobs@2024-03-01' = {
  name: runJobName
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    environmentId: environment.id
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 1200
      replicaRetryLimit: 0
      scheduleTriggerConfig: {
        cronExpression: '30 * * * *'
        parallelism: 1
        replicaCompletionCount: 1
      }
      secrets: runSecrets
      registries: jobRegistries
    }
    template: {
      containers: [
        {
          name: 'run'
          image: image
          command: ['python', '-m', 'allerta.cli', 'giro']
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: runEnv
          volumeMounts: jobMounts
        }
      ]
      volumes: jobVolumes
    }
  }
  dependsOn: [openAiUserRole, model]
}

resource repliesJob 'Microsoft.App/jobs@2024-03-01' = {
  name: 'caj-allerta-replies-prod-itn-001'
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    environmentId: environment.id
    configuration: {
      triggerType: 'Schedule'
      // the deadline includes the image pull (103 s on a cold node, 24/11/2026); runs that overlap are harmless:
      // the lock lets one read, the other skips its turn
      replicaTimeout: 280
      replicaRetryLimit: 0
      scheduleTriggerConfig: {
        // every minute: Telegram keeps a button tap only 150 s (callback_query, 26/11/2026), every 5 minutes lost
        // about half of them; at :30 the hourly run waits for the lock (180 s) while this one reads
        cronExpression: '* * * * *'
        parallelism: 1
        replicaCompletionCount: 1
      }
      secrets: jobSecrets
      registries: jobRegistries
    }
    template: {
      containers: [
        {
          name: 'replies'
          image: image
          command: ['python', '-m', 'allerta.cli', 'risposte']
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: jobEnv
          volumeMounts: jobMounts
        }
      ]
      volumes: jobVolumes
    }
  }
}

// ---------------- alerts ----------------
resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-allerta-prod-itn-001'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'allerta'
    enabled: true
    emailReceivers: [
      {
        name: 'owner'
        emailAddress: alertEmail
        useCommonAlertSchema: true
      }
    ]
  }
}

resource tokensAlert 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-ais-tokens-prod'
  location: 'global'
  tags: tags
  properties: {
    description: 'Tokens processed by gpt-4.1-mini in 24 hours are above the threshold (about ten times the normal use).'
    severity: 2
    enabled: true
    scopes: [ai.id]
    evaluationFrequency: 'PT1H'
    windowSize: 'P1D'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          name: 'tokens'
          metricName: 'TotalTokens'
          metricNamespace: 'Microsoft.CognitiveServices/accounts'
          operator: 'GreaterThan'
          threshold: tokensAlertPerDay
          timeAggregation: 'Total'
          criterionType: 'StaticThresholdCriterion'
        }
      ]
    }
    actions: [{ actionGroupId: actionGroup.id }]
  }
}

resource runFailedAlert 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = {
  name: 'alert-caj-run-failed-prod'
  location: location
  tags: tags
  properties: {
    description: 'An execution of the hourly run failed or timed out.'
    severity: 2
    enabled: true
    scopes: [logs.id]
    evaluationFrequency: 'PT15M'
    windowSize: 'PT1H'
    // the table is created by the first log of the jobs: without this the first deployment is refused
    skipQueryValidation: true
    criteria: {
      allOf: [
        {
          query: 'ContainerAppSystemLogs_CL | where JobName_s == "${runJobName}" | where Reason_s has_any ("Failed", "BackoffLimitExceeded", "DeadlineExceeded") or Log_s has_any ("failed", "Failed")'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    actions: { actionGroups: [actionGroup.id] }
  }
  dependsOn: [environment]
}

output aiEndpoint string = ai.properties.endpoint
output storageAccountName string = storage.name
