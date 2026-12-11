@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PDF_TRANSLATER_LAUNCHER=%~f0"
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "$lines = Get-Content -LiteralPath $env:PDF_TRANSLATER_LAUNCHER; $script = ($lines | Select-Object -Skip 6) -join [Environment]::NewLine; & ([scriptblock]::Create($script))"
exit /b %errorlevel%

$ErrorActionPreference = 'Stop'
$url = 'http://127.0.0.1:7860/'
Add-Type -AssemblyName System.Web.Extensions
$json = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$json.MaxJsonLength = [int]::MaxValue
$mutex = New-Object System.Threading.Mutex($false, 'Local\PDF-Translater-Web-7860')
$locked = $false

function Test-PdfTranslater {
    try {
        $response = Invoke-WebRequest -Uri ($url + 'config') -TimeoutSec 2 -UseBasicParsing
        $config = $json.DeserializeObject($response.Content)
        return $config['title'] -eq 'PDF Translater'
    } catch {
        return $false
    }
}

try {
    try { $locked = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { return }

    if (-not (Test-PdfTranslater)) {
        if (-not (Test-Path -LiteralPath 'start.cmd' -PathType Leaf)) {
            throw 'start.cmd was not found next to this launcher.'
        }
        $logs = (New-Item -ItemType Directory -Force -Path '.work').FullName
        $server = Start-Process -FilePath $env:ComSpec -ArgumentList '/d', '/c', 'start.cmd web' `
            -WorkingDirectory (Get-Location).Path -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $logs 'desktop-web.log') `
            -RedirectStandardError (Join-Path $logs 'desktop-web-error.log')
        $deadline = [DateTime]::UtcNow.AddMinutes(2)
        while (-not (Test-PdfTranslater)) {
            if ($server.HasExited -or [DateTime]::UtcNow -ge $deadline) {
                throw ('WebUI did not start on port 7860. Logs are in ' + $logs)
            }
            Start-Sleep -Milliseconds 700
        }
    }
    Start-Process $url
} catch {
    Add-Type -AssemblyName System.Windows.Forms
    [void][System.Windows.Forms.MessageBox]::Show($_.Exception.Message, 'PDF-Translater')
    exit 1
} finally {
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
