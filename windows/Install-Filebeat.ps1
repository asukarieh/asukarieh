param(
    [Parameter(Mandatory = $true)]
    [string]$LogstashHost,
    [Parameter(Mandatory = $false)]
    [int]$LogstashPort = 5044,
    [Parameter(Mandatory = $false)]
    [string]$SiteName = "default",
    [Parameter(Mandatory = $false)]
    [switch]$UseTLS
)

$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Stop'

$version = '8.10.2'
$downloadUrl = "https://artifacts.elastic.co/downloads/beats/filebeat/filebeat-oss-$version-windows-x86_64.msi"
$installer = "$env:TEMP\\filebeat-$version.msi"

Write-Host "Downloading Filebeat $version..."
Invoke-WebRequest -Uri $downloadUrl -OutFile $installer

Write-Host "Installing Filebeat..."
Start-Process msiexec.exe -ArgumentList "/i `"$installer`" /qn" -Wait

$configPath = "C:\\Program Files\\Filebeat\\filebeat.yml"
$templatePath = Join-Path $PSScriptRoot 'filebeat.yml.template'

if (-Not (Test-Path $templatePath)) {
    throw "Template file not found: $templatePath"
}

$content = Get-Content $templatePath -Raw
$content = $content -replace '{{LOGSTASH_HOST}}', $LogstashHost
$content = $content -replace '{{LOGSTASH_PORT}}', $LogstashPort
$content = $content -replace '{{SITE_NAME}}', $SiteName
$content = $content -replace '{{SERVER_NAME}}', $env:COMPUTERNAME

if ($UseTLS.IsPresent) {
    $content = $content -replace '#ssl.enabled: false', 'ssl.enabled: true'
    $content = $content -replace '#ssl.verification_mode: none', 'ssl.verification_mode: none'
}

Set-Content -Path $configPath -Value $content -Encoding UTF8

Set-Service -Name filebeat -StartupType Automatic
Start-Service filebeat

Start-Sleep -Seconds 10

$service = Get-Service filebeat
if ($service.Status -ne 'Running') {
    throw "Filebeat service failed to start"
}

Write-Host "Filebeat installation and configuration completed successfully."
