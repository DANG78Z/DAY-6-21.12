$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    py -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

if (-not $env:BOT_TOKEN -and (Test-Path ".env")) {
    Get-Content ".env" | Where-Object { $_ -match '^([^#][^=]*)=(.*)$' } | ForEach-Object {
        $name, $value = $_ -split '=', 2
        Set-Item -Path "Env:$name" -Value $value
    }
}

if (-not $env:BOT_TOKEN) {
    throw "BOT_TOKEN не задан. Создайте Secret в GitHub или заполните локальный .env."
}

& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -v
& ".\.venv\Scripts\python.exe" main.py
