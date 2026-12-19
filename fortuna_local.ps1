# Fortuna's CS2 lines, read by a background Chrome on this PC (fortuna_local.py)
# and stored unparsed in cs2.esport_odds. Fortuna refuses Python requests, so
# this cannot run on the server. Scheduled every 3 hours ("cs2 Fortuna"):
#
#   powershell -ExecutionPolicy Bypass -File C:\Users\kenny\cs2\fortuna_local.ps1

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
$env:PYTHONUTF8 = "1"
$env:PYTHONWARNINGS = "ignore"
& (Join-Path $PSScriptRoot ".venv\Scripts\python.exe") fortuna_local.py
