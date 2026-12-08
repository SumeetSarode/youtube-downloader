<#
  YTD for Windows: this is what the Desktop shortcut runs.

  What a double-click does
    1. Makes sure git and uv exist (installs a private copy for this user if not; no admin needed).
    2. Fetches the newest version (skipped quietly when offline).
    3. Installs / refreshes the dependencies.
    4. Self-checks a freshly updated version; if it is broken, goes back to the previous one.
    5. Starts the app.

  First-time setup is this same script with -Install (it also makes the Desktop shortcut).

  Settings come from environment variables, so a machine can be pointed at a mirror or another
  repository without editing this file:
    YTD_REPO_URL  YTD_BRANCH  YTD_HOME  YTD_MINGIT_URL  YTD_UV_URL  YTD_SHORTCUT_DIR
    YTD_NONINTERACTIVE   (never wait for a key press)

  ASCII only on purpose: Windows PowerShell 5.1 reads BOM-less files in the ANSI code page.
#>
param(
    [switch]$Install,    # first-time setup: also creates the Desktop shortcut
    [switch]$NoLaunch,   # do everything except start the app (used by tests)
    [switch]$Library     # only define the functions, then stop (used by tests)
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is far faster without its progress bar
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }
$env:GIT_TERMINAL_PROMPT = '0'   # a wrong URL must fail fast, never wait for a password
$env:GCM_INTERACTIVE = 'never'

function Get-Setting([string]$Name, [string]$Default) {
    $value = [Environment]::GetEnvironmentVariable($Name)
    if ($value) { return $value }
    return $Default
}

# --- settings -----------------------------------------------------------------------------------
$RepoUrl      = Get-Setting 'YTD_REPO_URL' 'https://github.com/SumeetSarode/youtube-downloader.git'
$Branch       = Get-Setting 'YTD_BRANCH' 'release'   # only versions promoted to this branch reach users
$YtdHome      = Get-Setting 'YTD_HOME' (Join-Path $env:LOCALAPPDATA 'YTD')
$AppDir       = Join-Path $YtdHome 'app'
$ToolsDir     = Join-Path $YtdHome 'tools'
$GitLocal     = Join-Path $ToolsDir 'git\cmd\git.exe'
$UvLocal      = Join-Path $ToolsDir 'uv\uv.exe'
$PythonExe    = Join-Path $AppDir '.venv\Scripts\python.exe'
$BadFile      = Join-Path $YtdHome 'bad-version.txt'
$StampFile    = Join-Path $YtdHome 'last-dependency-refresh.txt'
$LogFile      = Join-Path $YtdHome 'last-launch.log'
$MinGitUrl    = Get-Setting 'YTD_MINGIT_URL' 'https://github.com/git-for-windows/git/releases/download/v2.47.1.windows.1/MinGit-2.47.1-64-bit.zip'
# Pinned checksum of the default download (matches the one published in the release notes).
$MinGitSha256 = if ($env:YTD_MINGIT_URL) { '' } else { '50b04b55425b5c465d076cdb184f63a0cd0f86f6ec8bb4d5860114a713d2c29a' }
$script:GitExe = $null
$script:UvExe = $null


function Say([string]$Message) { Write-Host "  $Message" }

# --- running programs ---------------------------------------------------------------------------
function Format-Arg([string]$Arg) {
    if ($Arg -eq '' -or $Arg -match '[\s"]') { return '"' + $Arg.Replace('"', '\"') + '"' }
    return $Arg
}

# Runs a program, captures its output, and gives up after $TimeoutSec. Never throws for a bad exit code.
# Output is stdout ONLY (what decisions are made from); Error is stderr (what messages are built from).
# Git writes harmless warnings to stderr, and they must never look like data or like "local changes".
function Invoke-Native([string]$Exe, [string[]]$Arguments, [string]$WorkDir, [int]$TimeoutSec = 60) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = ($Arguments | ForEach-Object { Format-Arg $_ }) -join ' '
    if ($WorkDir) { $psi.WorkingDirectory = $WorkDir }
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $process = [System.Diagnostics.Process]::Start($psi)
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit($TimeoutSec * 1000)) {
        try { $process.Kill() } catch { }
        return [pscustomobject]@{ Code = $null; Output = ''; Error = ''; TimedOut = $true }
    }
    $process.WaitForExit()   # lets the output readers finish
    return [pscustomobject]@{ Code = $process.ExitCode; Output = $stdout.Result.Trim(); Error = $stderr.Result.Trim(); TimedOut = $false }
}

function Get-ErrorText($Result) {   # the most useful text to show a person when a program failed
    return (@($Result.Error, $Result.Output) | Where-Object { $_ }) -join "`n"
}

function Invoke-Git([string]$Dir, [string[]]$GitArgs, [int]$TimeoutSec = 60) {
    # credential.helper= : never pop up a Windows sign-in window for a repo that needs no sign-in.
    return Invoke-Native $script:GitExe (@('-c', 'credential.helper=') + $GitArgs) $Dir $TimeoutSec
}

function Find-Tool([string]$Name, [string[]]$Extra) {
    $found = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($found) { return $found.Source }
    foreach ($path in $Extra) { if (Test-Path -LiteralPath $path) { return $path } }
    return $null
}

# --- downloading --------------------------------------------------------------------------------
# $Source may also be a local file (handy for offline installs and tests).
function Get-File([string]$Source, [string]$Dest) {
    if (Test-Path -LiteralPath $Source) { Copy-Item -LiteralPath $Source -Destination $Dest -Force; return }
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try { Invoke-WebRequest -Uri $Source -OutFile $Dest -UseBasicParsing; return }
        catch {
            if ($attempt -eq 3) { throw "Could not download $Source ($($_.Exception.Message)). Check your internet connection and try again." }
            Start-Sleep -Seconds 2
        }
    }
}

function Assert-Hash([string]$Path, [string]$Expected) {
    if (-not $Expected) { return }
    $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    if ($actual -ne $Expected.ToUpper()) {
        throw "The download '$(Split-Path $Path -Leaf)' failed its integrity check, so it was not used. Try again."
    }
}

function Expand-Zip([string]$Zip, [string]$Dest) {   # much faster than Expand-Archive on Windows PowerShell 5.1
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Recurse -Force }
    [System.IO.Compression.ZipFile]::ExtractToDirectory($Zip, $Dest)
}

# --- tools: git and uv ----------------------------------------------------------------------------
function Ensure-Git {
    $found = Find-Tool 'git' @($GitLocal, (Join-Path $env:ProgramFiles 'Git\cmd\git.exe'))
    if (-not $found) {
        Say 'Git is not installed. Setting up a private copy for YTD (about 45 MB, no admin needed)...'
        $zip = Join-Path ([IO.Path]::GetTempPath()) 'ytd-mingit.zip'
        Get-File $MinGitUrl $zip
        Assert-Hash $zip $MinGitSha256
        Expand-Zip $zip (Join-Path $ToolsDir 'git')
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $GitLocal)) { throw 'Git was downloaded but could not be set up.' }
        $found = $GitLocal
    }
    $script:GitExe = $found
    $env:Path = (Split-Path $found) + ';' + $env:Path
}

function Ensure-Uv {
    $found = Find-Tool 'uv' @($UvLocal, (Join-Path $env:USERPROFILE '.local\bin\uv.exe'), (Join-Path $env:USERPROFILE '.cargo\bin\uv.exe'))
    if (-not $found) {
        Say 'uv (the Python manager) is not installed. Setting it up for YTD (about 30 MB, no admin needed)...'
        $arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'aarch64' } else { 'x86_64' }
        $url = Get-Setting 'YTD_UV_URL' "https://github.com/astral-sh/uv/releases/latest/download/uv-$arch-pc-windows-msvc.zip"
        $zip = Join-Path ([IO.Path]::GetTempPath()) 'ytd-uv.zip'
        Get-File $url $zip
        if (-not $env:YTD_UV_URL) {   # the official download has a checksum file right next to it
            $sidecar = Join-Path ([IO.Path]::GetTempPath()) 'ytd-uv.sha256'
            Get-File "$url.sha256" $sidecar
            Assert-Hash $zip (((Get-Content -LiteralPath $sidecar -Raw).Trim() -split '\s+')[0])
            Remove-Item -LiteralPath $sidecar -Force -ErrorAction SilentlyContinue
        }
        Expand-Zip $zip (Join-Path $ToolsDir 'uv')
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $UvLocal)) { throw 'uv was downloaded but could not be set up.' }
        $found = $UvLocal
    }
    $script:UvExe = $found
}

# --- the app's own code -----------------------------------------------------------------------------
# Returns $true if it just downloaded YTD for the first time.
function Ensure-Repo {
    if (Test-Path -LiteralPath (Join-Path $AppDir '.git')) { return $false }
    Say 'Downloading YTD...'
    New-Item -ItemType Directory -Force -Path (Split-Path $AppDir) | Out-Null
    if ((Test-Path -LiteralPath $AppDir) -and $AppDir.StartsWith($YtdHome)) {
        Remove-Item -LiteralPath $AppDir -Recurse -Force   # leftovers of an interrupted download
    }
    $clone = Invoke-Git (Split-Path $AppDir) @('clone', '--quiet', '--branch', $Branch, $RepoUrl, $AppDir) 300
    if ($clone.Code -ne 0) {
        throw "Could not download YTD from $RepoUrl. The first run needs an internet connection.`n$(Get-ErrorText $clone)"
    }
    return $true
}

function New-UpdateResult([string]$Status, [string]$Old = '', [string]$New = '', [string]$Why = '') {
    return [pscustomobject]@{ Status = $Status; Old = $Old; New = $New; Why = $Why }
}

# Status: updated | current | offline | skipped-dev | skipped-bad | error. Never throws, never blocks long.
function Update-Repo([string]$Dir, [string]$Branch, [string]$BadFile, [int]$FetchTimeoutSec = 25) {
    $head = (Invoke-Git $Dir @('rev-parse', 'HEAD')).Output
    $onBranch = (Invoke-Git $Dir @('rev-parse', '--abbrev-ref', 'HEAD')).Output
    if ($onBranch -ne $Branch) { return New-UpdateResult 'skipped-dev' $head $head "this copy is on '$onBranch', not '$Branch'" }
    if ((Invoke-Git $Dir @('status', '--porcelain', '--untracked-files=no')).Output) {
        return New-UpdateResult 'skipped-dev' $head $head 'this copy has local changes'   # never wipe a developer's work
    }

    $fetch = Invoke-Git $Dir @('fetch', '--quiet', 'origin', $Branch) $FetchTimeoutSec
    if ($fetch.TimedOut -or $fetch.Code -ne 0) { return New-UpdateResult 'offline' $head $head }
    $remote = (Invoke-Git $Dir @('rev-parse', 'FETCH_HEAD')).Output
    if ($remote -eq $head) { return New-UpdateResult 'current' $head $head }
    if ((Test-Path -LiteralPath $BadFile) -and ((Get-Content -LiteralPath $BadFile -Raw).Trim() -eq $remote)) {
        return New-UpdateResult 'skipped-bad' $head $head   # failed its self-check before: don't try it on every launch
    }
    $reset = Invoke-Git $Dir @('reset', '--hard', $remote)
    if ($reset.Code -ne 0) { return New-UpdateResult 'error' $head $head (Get-ErrorText $reset) }
    return New-UpdateResult 'updated' $head $remote
}

function Revert-Repo([string]$Dir, [string]$GoodSha, [string]$BadSha, [string]$BadFile) {
    New-Item -ItemType Directory -Force -Path (Split-Path $BadFile) | Out-Null
    Set-Content -LiteralPath $BadFile -Value $BadSha -Encoding ASCII
    $reset = Invoke-Git $Dir @('reset', '--hard', $GoodSha)
    if ($reset.Code -ne 0) { throw "Could not go back to the previous version: $(Get-ErrorText $reset)" }
}

function Show-UpdateResult($Result) {
    switch ($Result.Status) {
        'updated'     { Say 'Updated to the latest version.' }
        'current'     { Say 'You have the latest version.' }
        'offline'     { Say 'Could not check for updates (offline?). Starting the version you have.' }
        'skipped-dev' { Say "Not updating: $($Result.Why)." }
        'skipped-bad' { Say 'The newest version failed its self-check earlier, so staying on the working one.' }
        'error'       { Say "The update step failed ($($Result.Why)). Starting the version you have." }
    }
}

# --- dependencies and health --------------------------------------------------------------------------
function Test-RefreshDue([string]$StampFile) {   # yt-dlp is refreshed at most once a day
    if (-not (Test-Path -LiteralPath $StampFile)) { return $true }
    return ((Get-Content -LiteralPath $StampFile -Raw).Trim() -ne (Get-Date -Format 'yyyy-MM-dd'))
}

function Sync-Env([bool]$Upgrade, [bool]$Required) {
    Say 'Preparing YTD (the very first run takes a few minutes)...'
    $syncArgs = @('sync')
    if ($Upgrade) { $syncArgs += @('--upgrade-package', 'yt-dlp') }   # sites change often; keep the downloader fresh
    Push-Location $AppDir
    try {
        & $script:UvExe @syncArgs | Out-Host
        $ok = ($LASTEXITCODE -eq 0)
    }
    finally { Pop-Location }
    if ($ok) {
        if ($Upgrade) { Set-Content -LiteralPath $StampFile -Value (Get-Date -Format 'yyyy-MM-dd') -Encoding ASCII }
        return
    }
    if ($Required) { throw 'Could not install what YTD needs. Check your internet connection and run it again.' }
    Say 'Could not refresh the dependencies (offline?). Starting the version you have.'
}

function Test-AppHealthy {
    & $PythonExe -m ytd --self-test | Out-Host
    return ($LASTEXITCODE -eq 0)
}

# --- finishing touches ---------------------------------------------------------------------------------
function New-DesktopShortcut {
    $folder = Get-Setting 'YTD_SHORTCUT_DIR' ([Environment]::GetFolderPath('Desktop'))
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path $folder 'YTD.lnk'))
    $link.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $link.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $AppDir 'windows\ytd.ps1') + '"'
    $link.WorkingDirectory = $AppDir
    $link.IconLocation = Join-Path $AppDir 'windows\ytd.ico'
    $link.Description = 'YTD video downloader (updates itself, then opens)'
    $link.Save()
    Say "Added a 'YTD' shortcut to your Desktop."
}

function Start-App {
    Say 'Starting YTD...'
    Start-Process -FilePath (Join-Path $AppDir '.venv\Scripts\pythonw.exe') -ArgumentList @('-m', 'ytd') -WorkingDirectory $AppDir
}

function Start-Ytd {
    Ensure-Git
    $fresh = Ensure-Repo
    Ensure-Uv

    if ($fresh) { $update = New-UpdateResult 'fresh' } else { $update = Update-Repo $AppDir $Branch $BadFile }
    Show-UpdateResult $update

    $changed = $fresh -or ($update.Status -eq 'updated')
    $envReady = Test-Path -LiteralPath $PythonExe
    $refreshDue = Test-RefreshDue $StampFile
    if ($changed -or (-not $envReady) -or $refreshDue) { Sync-Env $refreshDue (-not $envReady) }

    if ($changed -and (-not (Test-AppHealthy))) {
        if ($update.Status -ne 'updated') { throw 'YTD failed its self-check right after installing.' }
        Revert-Repo $AppDir $update.Old $update.New $BadFile
        Sync-Env $false $true
        Say 'The new version failed its self-check, so YTD went back to the previous version.'
    }

    if ($Install) {
        New-DesktopShortcut
        Say 'YTD is installed. From now on just double-click the YTD icon.'
    }
    if (-not $NoLaunch) { Start-App }
}

if ($Library) { return }

New-Item -ItemType Directory -Force -Path $YtdHome | Out-Null
$transcribing = $false
try { Start-Transcript -Path $LogFile -Force | Out-Null; $transcribing = $true } catch { }
try {
    try { $Host.UI.RawUI.WindowTitle = 'YTD' } catch { }
    Write-Host ''
    Write-Host '  YTD'
    Write-Host ''
    Start-Ytd
}
catch {
    Write-Host ''
    Write-Host "  YTD could not start: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "  Details were saved to: $LogFile"
    if (-not (Get-Setting 'YTD_NONINTERACTIVE' '')) { Read-Host '  Press Enter to close' | Out-Null }
    exit 1
}
finally {
    if ($transcribing) { try { Stop-Transcript | Out-Null } catch { } }
}
