# Starts the Sauda API and the Android emulator "Sauda_Pixel", then opens the app in it.
# Usage: powershell -ExecutionPolicy Bypass -File mobile\tool\run_emulator.ps1 [-Apk <path>]
param([string]$Apk = "$env:USERPROFILE\Desktop\Sauda.apk")

$ErrorActionPreference = 'Stop'
$root = Resolve-Path "$PSScriptRoot\..\.."
$sdk = 'C:\Android\Sdk'
$adb = "$sdk\platform-tools\adb.exe"
$env:ANDROID_HOME = $sdk
$env:ANDROID_SDK_ROOT = $sdk
if (-not $env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME = 'A:\Android\avd' }

# API on all interfaces: the APK built for the phone calls http://<computer IP>:8010.
if (-not (Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath "$root\backend\.venv\Scripts\uvicorn.exe" -WorkingDirectory "$root\backend" `
        -ArgumentList 'app.main:app', '--host', '0.0.0.0', '--port', '8010' -WindowStyle Minimized
}

if (-not ((& $adb devices) -match 'emulator-\d+\s+device')) {
    Start-Process -FilePath "$sdk\emulator\emulator.exe" -ArgumentList '-avd', 'Sauda_Pixel', '-no-boot-anim'
}
& $adb wait-for-device
while ((& $adb shell getprop sys.boot_completed 2>$null) -notmatch '1') { Start-Sleep 2 }
# Wi-Fi in the emulator comes up a few seconds after boot.
while (-not ((& $adb shell ping -c 1 -W 1 10.0.2.2 2>$null) -match ' 0% packet loss')) { Start-Sleep 2 }

if (Test-Path $Apk) { & $adb install -r $Apk | Out-Null }
& $adb shell monkey -p kz.sauda.sauda -c android.intent.category.LAUNCHER 1 | Out-Null
Write-Host 'Sauda is running in the emulator.'
