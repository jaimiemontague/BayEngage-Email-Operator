<#
.SYNOPSIS
    Re-subscribe / update BayEngage email contacts from a CSV by setting
    email_subscription = "active" (fixes leads imported as unsubscribed).

.DESCRIPTION
    Authenticates against the BayEngage OAuth2 token endpoint using the
    BAYENGAGE_CLIENT_ID / BAYENGAGE_CLIENT_SECRET environment variables, then
    upserts each contact via POST /customer (or POST /customer/batch with -UseBatch).

    Contacts are matched on email. Custom CSV columns "Dementia caregiving for"
    and "Dementia stage" are mapped to BayEngage custom fields
    dementia_caregiving_for and dementia_stage.

.PARAMETER CsvPath
    Path to the CSV. Expected columns: first_name, last_name, email,
    "Dementia caregiving for", "Dementia stage".

.PARAMETER Limit
    Only process the first N rows. 0 (default) = all rows.

.PARAMETER UseBatch
    Send all contacts in a single POST /customer/batch call instead of one
    POST /customer per contact.

.EXAMPLE
    .\ReImport-BayEngageContacts.ps1 -CsvPath ".\leads.csv" -Limit 5
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$CsvPath,

    [int]$Limit = 0,

    [switch]$UseBatch
)

$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AuthUrl  = 'https://auth.targetbay.com/oauth2/token'
$ApiBase  = 'https://api.bayengage.com/api/v2'

# --- helper: surface the response body when an HTTP call fails ----------------
function Get-HttpErrorBody {
    param($ErrorRecord)
    try {
        if ($ErrorRecord.ErrorDetails -and $ErrorRecord.ErrorDetails.Message) {
            return $ErrorRecord.ErrorDetails.Message
        }
        $resp = $ErrorRecord.Exception.Response
        if ($resp) {
            $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
            return $reader.ReadToEnd()
        }
    } catch { }
    return $ErrorRecord.Exception.Message
}

# --- 1. credentials -----------------------------------------------------------
$clientId     = $env:BAYENGAGE_CLIENT_ID
$clientSecret = $env:BAYENGAGE_CLIENT_SECRET
if ([string]::IsNullOrWhiteSpace($clientId) -or [string]::IsNullOrWhiteSpace($clientSecret)) {
    throw "BAYENGAGE_CLIENT_ID and/or BAYENGAGE_CLIENT_SECRET environment variables are not set."
}

# --- 2. get bearer token (OAuth2 client_credentials) --------------------------
Write-Host "Requesting access token..." -ForegroundColor Cyan
$tokenBody = @{
    grant_type    = 'client_credentials'
    client_id     = $clientId
    client_secret = $clientSecret
    scope         = 'write_customer'   # must be requested explicitly; default token grants no scopes
}
try {
    $tokenResp = Invoke-RestMethod -Method Post -Uri $AuthUrl -Body $tokenBody `
        -ContentType 'application/x-www-form-urlencoded'
} catch {
    throw "Token request failed: $(Get-HttpErrorBody $_)"
}
$token = $tokenResp.access_token
if (-not $token) { throw "No access_token in token response: $($tokenResp | ConvertTo-Json -Compress)" }
Write-Host "Token acquired (expires in $($tokenResp.expires_in)s)." -ForegroundColor Green

$headers = @{
    Authorization = "Bearer $token"
    Accept        = 'application/json'
}

# --- 3. read CSV --------------------------------------------------------------
if (-not (Test-Path $CsvPath)) { throw "CSV not found: $CsvPath" }
$rows = Import-Csv -Path $CsvPath
if ($Limit -gt 0) { $rows = $rows | Select-Object -First $Limit }
Write-Host "Loaded $($rows.Count) contact(s) from CSV." -ForegroundColor Cyan

# --- helper: turn a CSV row into a BayEngage subscriber object -----------------
function ConvertTo-Subscriber {
    param($Row)

    $custom = @()
    $careFor = $Row.'Dementia caregiving for'
    $stage   = $Row.'Dementia stage'
    if (-not [string]::IsNullOrWhiteSpace($careFor)) { $custom += @{ dementia_caregiving_for = $careFor } }
    if (-not [string]::IsNullOrWhiteSpace($stage))   { $custom += @{ dementia_stage          = $stage  } }

    $sub = [ordered]@{
        platform_customer_id = $Row.id
        email                = $Row.email
        source               = 'api'
        email_subscription   = 'active'
    }
    if (-not [string]::IsNullOrWhiteSpace($Row.first_name)) { $sub.first_name = $Row.first_name }
    if (-not [string]::IsNullOrWhiteSpace($Row.last_name))  { $sub.last_name  = $Row.last_name }
    if ($custom.Count -gt 0) { $sub.custom_fields = @($custom) }   # @() keeps it an array in JSON
    return $sub
}

# --- 4a. batch mode -----------------------------------------------------------
if ($UseBatch) {
    $subs = @($rows | ForEach-Object { ConvertTo-Subscriber $_ })
    $payload = @{ subscribers = @($subs) } | ConvertTo-Json -Depth 6
    Write-Host "Sending batch of $($subs.Count) contact(s) to /customer/batch ..." -ForegroundColor Cyan
    try {
        $resp = Invoke-RestMethod -Method Post -Uri "$ApiBase/customer/batch" -Headers $headers `
            -Body $payload -ContentType 'application/json'
        Write-Host "Batch response: $($resp | ConvertTo-Json -Compress)" -ForegroundColor Green
    } catch {
        Write-Host "Batch FAILED: $(Get-HttpErrorBody $_)" -ForegroundColor Red
    }
    return
}

# --- 4b. per-contact mode (default) ------------------------------------------
$ok = 0; $fail = 0
foreach ($row in $rows) {
    $sub = ConvertTo-Subscriber $row
    $payload = ($sub | ConvertTo-Json -Depth 6)
    try {
        $resp = Invoke-RestMethod -Method Post -Uri "$ApiBase/customer" -Headers $headers `
            -Body $payload -ContentType 'application/json'
        $ok++
        Write-Host ("OK   {0,-32} -> {1}" -f $row.email, ($resp.data.message)) -ForegroundColor Green
    } catch {
        $fail++
        Write-Host ("FAIL {0,-32} -> {1}" -f $row.email, (Get-HttpErrorBody $_)) -ForegroundColor Red
    }
}
Write-Host ""
Write-Host "Done. Success: $ok  Failed: $fail" -ForegroundColor Cyan
