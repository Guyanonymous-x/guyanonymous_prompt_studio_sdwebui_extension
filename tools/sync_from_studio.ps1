# Copies the Prompt Studio HTML and the parity test cases from the app repo into this extension.
# Usage: powershell -ExecutionPolicy Bypass -File tools\sync_from_studio.ps1 [-AppRepo <path>]
param([string]$AppRepo = "Z:\GuysApps\Guyanonymous_prompt_studio")
$ErrorActionPreference = "Stop"
$ext = Split-Path -Parent $PSScriptRoot
$html = Join-Path $AppRepo "guyanonymous_prompt_studio.html"
$vectors = Join-Path $AppRepo "tests\vectors.json"
foreach ($f in @($html, $vectors)) { if (-not (Test-Path $f)) { throw "Missing: $f" } }

New-Item -ItemType Directory -Force (Join-Path $ext "studio"), (Join-Path $ext "tests") | Out-Null
Copy-Item $html (Join-Path $ext "studio\guyanonymous_prompt_studio.html") -Force
Copy-Item $vectors (Join-Path $ext "tests\vectors.json") -Force

$title = Select-String -Path $html -Pattern '<title>[^<]*v(\d+(\.\d+)*)' | Select-Object -First 1
$version = if ($title) { $title.Matches[0].Groups[1].Value } else { "unknown" }
$commit = (& git -C $AppRepo rev-parse --short HEAD).Trim()
$dirty = [bool](& git -C $AppRepo status --porcelain -- guyanonymous_prompt_studio.html tests/vectors.json)
$info = [ordered]@{ app_version = $version; app_commit = $commit; uncommitted_changes = $dirty; synced = (Get-Date -Format s) }
$info | ConvertTo-Json | Out-File (Join-Path $ext "studio\studio_source.json") -Encoding utf8
Write-Output "Synced app v$version ($commit$(if ($dirty) { ', with uncommitted changes' }))."
