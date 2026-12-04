#requires -Version 5.1
[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Report($label, $ok) {
    $mark = if ($ok) { 'OK' } else { 'MISSING' }
    Write-Host "[$mark] $label"
}
function Has($cmd) { return [bool](Get-Command $cmd -CommandType Application -ErrorAction SilentlyContinue) }
function PythonReady {
    if (!(Has python) -or !(Has pythonw)) { return $false }
    & python -B -c 'import sys; sys.exit(not ((3,10) <= sys.version_info[:2] <= (3,13)))'
    return $LASTEXITCODE -eq 0
}
function WebViewReady {
    $keys = 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\*','HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\*','HKCU:\SOFTWARE\Microsoft\EdgeUpdate\Clients\*'
    return [bool](Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object { $_.name -like '*WebView2*' -and $_.pv -and $_.pv -ne '0.0.0.0' })
}
function NodeReady {
    if (!(Has node)) { return $false }
    $version = & node --version
    return ($LASTEXITCODE -eq 0 -and $version -match '^v(\d+)' -and [int]$Matches[1] -ge 18)
}
function DesktopReady {
    Push-Location web_viewer
    try {
        & python -B -c 'import webview,studio_api'
        return $LASTEXITCODE -eq 0
    } finally { Pop-Location }
}
function InstallPackage($id) {
    if (!(Has winget)) { throw "Install Windows App Installer (winget) or install $id, then rerun." }
    & winget install --id $id --exact --source winget --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) { throw "winget failed for $id (exit $LASTEXITCODE)" }
    $env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User') + ';' + $env:Path
}
$os = Get-CimInstance Win32_OperatingSystem
$arch = $env:PROCESSOR_ARCHITECTURE
Write-Host "Windows build $($os.BuildNumber), $arch; project $PSScriptRoot"
if ($arch -ne 'AMD64' -or [int]$os.BuildNumber -lt 19044) { throw 'Use x64 Windows with WSL2 and WSLg (build 19044 or later).' }
if ($PSScriptRoot -notmatch '^[A-Za-z]:\\') { throw 'Clone the project onto a local Windows drive.' }
if (!(Test-Path web_viewer/desktop.py) -or !(Test-Path scripts/build.sh)) { throw 'Run from a full ADToolBox checkout.' }
$git = Has git
$python = PythonReady
$node = NodeReady
$wv = WebViewReady
$src = Test-Path third_party/localization/src/ndt_localization/CMakeLists.txt
$deps = $false
if ($python) { $deps = DesktopReady }
$wsl = Has wsl
$distro = 'Ubuntu-24.04'
$listed = if ($wsl) { ((& wsl -l -v 2>$null) -join "`n").Replace([string][char]0,'') } else { '' }
$installed = $listed -match '(?m)^\s*\*?\s*Ubuntu-24\.04\s+'
$v2 = $listed -match '(?m)^\s*\*?\s*Ubuntu-24\.04\s+.*\s2\s*$'
Report 'Git' $git
Report 'Python 3.10-3.13 and pythonw' $python
Report 'Windows Python application imports' $deps
Report 'Node.js 18+' $node
Report 'Edge WebView2 Runtime' $wv
Report 'Localization submodule source' $src
Report 'Ubuntu-24.04 on WSL2' $v2
$linuxRoot = '/mnt/' + $PSScriptRoot.Substring(0,1).ToLowerInvariant() + $PSScriptRoot.Substring(2).Replace('\','/')
$helper = "$linuxRoot/scripts/install_wsl.sh"
$ros = $false
if ($v2) {
    & wsl -d $distro --exec bash $helper check
    if ($LASTEXITCODE -eq 2) { throw 'Unsupported Ubuntu version or CPU architecture.' }
    $ros = $LASTEXITCODE -eq 0
}
Report 'ROS dependencies and compiled nodes' $ros
if ($CheckOnly) {
    if ($git -and $python -and $deps -and $node -and $wv -and $src -and $ros) { exit 0 }
    exit 1
}
if (!$git) { InstallPackage 'Git.Git' }
if (!$python) { InstallPackage 'Python.Python.3.13' }
if (!$node) { InstallPackage 'OpenJS.NodeJS.LTS' }
if (!$wv) { InstallPackage 'Microsoft.EdgeWebView2Runtime' }
if (!(PythonReady) -or !(NodeReady) -or !(WebViewReady) -or !(Has git)) { throw 'Windows prerequisites are unavailable on PATH. Reopen PowerShell and rerun.' }
& git submodule update --init --recursive -- third_party/localization
if ($LASTEXITCODE -ne 0) { throw 'Could not initialize the localization submodule.' }
& python -m pip install -r web_viewer/requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Windows pip installation failed.' }
if (!$installed) {
    if (!$wsl) { throw 'Install Windows Subsystem for Linux and rerun in a new terminal.' }
    & wsl --install -d $distro
    $code = $LASTEXITCODE
    Write-Host 'Finish Ubuntu user setup, restart Windows if requested, then rerun install.ps1.'
    if ($code -eq 0) { exit 3010 }
    exit $code
}
if (!$v2) { throw 'Run wsl --set-version Ubuntu-24.04 2, then rerun.' }
& wsl -d $distro --exec bash $helper install
if ($LASTEXITCODE -ne 0) { throw 'WSL installation or build failed. See the preceding command output.' }
if (!(DesktopReady)) { throw 'Desktop import check failed.' }
Write-Host 'ADToolBox is ready. Launch start_desktop.cmd.'
