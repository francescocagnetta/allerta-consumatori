// Allerta Consumatori on Azure: subscription-scope entry point. Creates the resource group and delegates to
// resources.bicep.
targetScope = 'subscription'

@description('Azure region for every resource except the AI one.')
param location string = 'italynorth'

@description('Region of the AI resource: the original subscription had quota for gpt-4.1-mini Standard only in West Europe.')
param aiLocation string = 'westeurope'

@description('Email address that receives the alerts.')
param alertEmail string

@description('Container image, with an explicit tag. Images ending with ":latest" are refused.')
param image string

@description('GitHub Container Registry user name.')
param ghcrUser string

@secure()
@description('GitHub Container Registry token (read access to the package).')
param ghcrToken string

@secure()
@description('Telegram bot token.')
param telegramToken string

@secure()
@description('Telegram chat id of the administrator (an integer, possibly negative): where checks and alerts are sent.')
param telegramAdminChat string

@allowed(['off', 'on'])
@description('Telegram on Azure: "off": Azure never talks to Telegram; "on": the jobs publish and read the button taps.')
param telegramMode string = 'off'

@secure()
@description('Fine-grained GitHub token for the open dataset repository (Contents read and write on that repository only).')
param datasetToken string

@allowed(['off', 'on'])
@description('Open dataset: "off": the run job never publishes it; "on": after each run it pushes the dataset to GitHub.')
param datasetMode string = 'off'

@description('Alert threshold: tokens processed by the AI deployment in 24 hours (normal use is ~100,000).')
param tokensAlertPerDay int = 1000000

var tags = {
  app: 'allerta'
  env: 'production'
  managedby: 'bicep'
  criticality: 'low'
}

// fail() refuses a mutable tag at deploy time
var checkedImage = endsWith(image, ':latest') ? fail('The image must carry an explicit tag, not ":latest".') : image

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: 'rg-allerta-prod-itn-001'
  location: location
  tags: tags
}

module resources 'resources.bicep' = {
  scope: rg
  name: 'allerta-resources'
  params: {
    location: location
    aiLocation: aiLocation
    tags: tags
    alertEmail: alertEmail
    image: checkedImage
    ghcrUser: ghcrUser
    ghcrToken: ghcrToken
    telegramToken: telegramToken
    telegramAdminChat: telegramAdminChat
    telegramMode: telegramMode
    datasetToken: datasetToken
    datasetMode: datasetMode
    tokensAlertPerDay: tokensAlertPerDay
  }
}

output aiEndpoint string = resources.outputs.aiEndpoint
output storageAccountName string = resources.outputs.storageAccountName
