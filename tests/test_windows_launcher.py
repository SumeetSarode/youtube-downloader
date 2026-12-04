"""The Windows launcher (windows/ytd.ps1), tested with real git against local 'remote' repositories.

Windows only: it drives Windows PowerShell. Heavy downloads (git, uv, dependencies) are stubbed or
exercised separately; what is tested here is the update logic and the order of the startup steps.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the launcher is a Windows PowerShell script")

SCRIPT = Path(__file__).resolve().parent.parent / "windows" / "ytd.ps1"


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=cwd, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return result.stdout.strip()


def ps(body: str, home: Path, remote: Path | None = None, env: dict | None = None, timeout: int = 180):
    """Run PowerShell with the launcher's functions loaded (-Library), then `body`."""
    environment = {**os.environ, "YTD_HOME": str(home), "YTD_NONINTERACTIVE": "1", **(env or {})}
    if remote is not None:
        environment["YTD_REPO_URL"] = str(remote)
    command = f". '{SCRIPT}' -Library; {body}"
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        capture_output=True, text=True, env=environment, timeout=timeout,
    )  # fmt: skip


def ps_json(body: str, home: Path, remote: Path | None = None, env: dict | None = None):
    result = ps(body, home, remote, env)
    lines = [line for line in result.stdout.strip().splitlines() if line.strip()]
    assert lines, f"no output. stderr: {result.stderr}"
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError:
        pytest.fail(f"last line was not JSON: {lines[-1]!r}\nstdout: {result.stdout}\nstderr: {result.stderr}")


@pytest.fixture
def remote(tmp_path):
    """A bare repository with a 'release' branch, plus a working copy to publish new commits from."""
    bare = tmp_path / "remote.git"
    work = tmp_path / "work"
    git("init", "--bare", "--initial-branch=release", str(bare), cwd=tmp_path)
    git("init", "--initial-branch=release", str(work), cwd=tmp_path)
    (work / "version.txt").write_text("one")
    git("add", ".", cwd=work)
    git("commit", "-m", "one", cwd=work)
    git("remote", "add", "origin", str(bare), cwd=work)
    git("push", "origin", "release", cwd=work)
    return bare


def publish(remote: Path, text: str) -> str:
    """Push a new commit to the remote's release branch; returns its sha."""
    work = remote.parent / "work"  # the working copy the `remote` fixture published from
    (work / "version.txt").write_text(text)
    git("commit", "-am", text, cwd=work)
    git("push", "origin", "release", cwd=work)
    return git("rev-parse", "HEAD", cwd=work)


def install(home: Path, remote: Path) -> None:
    ps("Ensure-Git; Ensure-Repo | Out-Null", home, remote)
    assert (home / "app" / ".git").is_dir()


UPDATE = "Ensure-Git; Update-Repo $AppDir $Branch $BadFile | ConvertTo-Json -Compress"


def version(home: Path) -> str:
    return (home / "app" / "version.txt").read_text()


# --- the script itself ---------------------------------------------------------------------------
def test_script_has_no_syntax_errors(tmp_path):
    body = (
        "$errors = $null; "
        f"[System.Management.Automation.Language.Parser]::ParseFile('{SCRIPT}', [ref]$null, [ref]$errors) | Out-Null; "
        "ConvertTo-Json -Compress -InputObject @($errors | ForEach-Object { $_.Message })"
    )
    result = subprocess.run(["powershell", "-NoProfile", "-Command", body], capture_output=True, text=True)
    assert json.loads(result.stdout.strip() or "[]") == []


def test_invoke_native_keeps_output_and_errors_apart(tmp_path):
    """Decisions are made from stdout; a program's stderr chatter must never leak into it."""
    out = ps_json(
        "$r = Invoke-Native 'powershell' @('-NoProfile', '-Command', \"[Console]::Out.Write('data'); [Console]::Error.Write('noise'); exit 3\") '' 30; "
        "[pscustomobject]@{ output = $r.Output; error = $r.Error; code = $r.Code } | ConvertTo-Json -Compress",
        tmp_path / "home",
    )
    assert out == {"output": "data", "error": "noise", "code": 3}


def test_invoke_native_gives_up_on_a_stuck_program(tmp_path):
    out = ps_json(
        "$r = Invoke-Native 'powershell' @('-NoProfile', '-Command', 'Start-Sleep 30') '' 2; "
        "[pscustomobject]@{ timedOut = $r.TimedOut; code = $r.Code } | ConvertTo-Json -Compress",
        tmp_path / "home",
    )
    assert out == {"timedOut": True, "code": None}


# --- first download ------------------------------------------------------------------------------
@pytest.mark.parametrize("folder", ["home", "My Files \u00e9 \u2603"])  # spaces and accents are normal on Windows
def test_first_run_downloads_the_app_once(tmp_path, remote, folder):
    home = tmp_path / folder
    out = ps_json(
        "Ensure-Git; $first = Ensure-Repo; $second = Ensure-Repo; "
        "[pscustomobject]@{ first = $first; second = $second } | ConvertTo-Json -Compress",
        home,
        remote,
    )
    assert out == {"first": True, "second": False}
    assert version(home) == "one"


def test_first_download_without_internet_explains_itself(tmp_path):
    result = ps(
        "Ensure-Git; try { Ensure-Repo } catch { $_.Exception.Message }",
        tmp_path / "home",
        remote=tmp_path / "does-not-exist.git",
    )
    assert "internet connection" in result.stdout


# --- updating ------------------------------------------------------------------------------------
@pytest.mark.parametrize("folder", ["home", "My Files \u00e9 \u2603"])
def test_update_picks_up_a_new_release(tmp_path, remote, folder):
    home = tmp_path / folder
    install(home, remote)
    assert ps_json(UPDATE, home, remote)["Status"] == "current"

    new_sha = publish(remote, "two")
    out = ps_json(UPDATE, home, remote)

    assert (out["Status"], out["New"]) == ("updated", new_sha)
    assert out["Old"] != new_sha
    assert version(home) == "two"


def test_update_while_offline_keeps_the_current_version(tmp_path, remote):
    home = tmp_path / "home"
    install(home, remote)
    publish(remote, "two")
    away = remote.with_name("remote-away.git")
    remote.rename(away)
    try:
        out = ps_json(UPDATE, home, remote)
    finally:
        away.rename(remote)

    assert out["Status"] == "offline"
    assert version(home) == "one"


def test_local_changes_are_never_overwritten(tmp_path, remote):
    home = tmp_path / "home"
    install(home, remote)
    publish(remote, "two")
    (home / "app" / "version.txt").write_text("my own edit")

    out = ps_json(UPDATE, home, remote)

    assert out["Status"] == "skipped-dev"
    assert version(home) == "my own edit"


def test_a_copy_on_another_branch_is_left_alone(tmp_path, remote):
    home = tmp_path / "home"
    install(home, remote)
    git("checkout", "-b", "my-feature", cwd=home / "app")
    publish(remote, "two")

    assert ps_json(UPDATE, home, remote)["Status"] == "skipped-dev"
    assert version(home) == "one"


def test_a_version_that_failed_before_is_not_retried(tmp_path, remote):
    home = tmp_path / "home"
    install(home, remote)
    bad_sha = publish(remote, "two")
    (home / "bad-version.txt").write_text(bad_sha)

    out = ps_json(UPDATE, home, remote)

    assert out["Status"] == "skipped-bad"
    assert version(home) == "one"


def test_git_warnings_on_stderr_do_not_stop_updates(tmp_path, remote):
    """Regression: git can print harmless warnings (here: a corrupt pack index). They once looked like
    'local changes', so the launcher silently stopped updating for good."""
    home = tmp_path / "home"
    install(home, remote)
    pack_dir = home / "app" / ".git" / "objects" / "pack"
    (pack_dir / "junk.idx").write_bytes(b"not a real index")  # git only complains when a .pack sits beside it
    (pack_dir / "junk.pack").write_bytes(b"not a real pack")
    noisy = subprocess.run(["git", "status", "--porcelain"], cwd=home / "app", capture_output=True, text=True)
    assert "too small" in noisy.stderr and noisy.stdout.strip() == ""  # precondition: warnings on stderr, tree clean
    new_sha = publish(remote, "two")

    out = ps_json(UPDATE, home, remote)

    assert (out["Status"], out["New"]) == ("updated", new_sha)  # and the sha is clean: no warning text glued on
    assert version(home) == "two"


def test_untracked_files_do_not_block_updates(tmp_path, remote):
    """The environment (.venv, uv.lock, ...) is untracked; it must not look like 'local changes'."""
    home = tmp_path / "home"
    install(home, remote)
    (home / "app" / "uv.lock").write_text("generated")
    publish(remote, "two")

    assert ps_json(UPDATE, home, remote)["Status"] == "updated"


def test_revert_goes_back_and_remembers_the_bad_version(tmp_path, remote):
    home = tmp_path / "home"
    install(home, remote)
    good = git("rev-parse", "HEAD", cwd=home / "app")
    bad = publish(remote, "two")
    ps_json(UPDATE, home, remote)
    assert version(home) == "two"

    ps("Ensure-Git; Revert-Repo $AppDir " + f"'{good}' '{bad}' $BadFile", home, remote)

    assert version(home) == "one"
    assert (home / "bad-version.txt").read_text().strip() == bad


# --- the whole startup, with the slow/optional parts stubbed ---------------------------------------
STUBS = r"""
$calls = New-Object System.Collections.ArrayList
function Ensure-Git { [void]$calls.Add('git'); $script:GitExe = (Get-Command git -CommandType Application | Select-Object -First 1).Source }
function Ensure-Uv { [void]$calls.Add('uv') }
function Sync-Env([bool]$Upgrade, [bool]$Required) {
    [void]$calls.Add("sync upgrade=$Upgrade required=$Required")
    New-Item -ItemType File -Force -Path $PythonExe | Out-Null          # the 'environment' now exists
    if ($Upgrade) { Set-Content -LiteralPath $StampFile -Value (Get-Date -Format 'yyyy-MM-dd') }
}
function Test-AppHealthy { [void]$calls.Add('selftest'); return ($env:TEST_HEALTHY -ne 'no') }
function Start-App { [void]$calls.Add('start') }
"""


def run_startup(home, remote, healthy=True, env=None):
    """Run Start-Ytd with stubs; returns {'calls': [...], 'error': str|None}."""
    body = (
        STUBS
        + "$err = $null; try { Start-Ytd } catch { $err = $_.Exception.Message }; "
        + "[pscustomobject]@{ calls = @($calls.ToArray()); error = $err } | ConvertTo-Json -Compress"
    )
    return ps_json(body, home, remote, {"TEST_HEALTHY": "yes" if healthy else "no", **(env or {})})


def test_first_install_runs_every_step_in_order(tmp_path, remote):
    out = run_startup(tmp_path / "home", remote)
    assert out["error"] is None
    assert out["calls"] == ["git", "uv", "sync upgrade=True required=True", "selftest", "start"]


def test_a_normal_launch_is_quick_when_nothing_changed(tmp_path, remote):
    home = tmp_path / "home"
    run_startup(home, remote)
    out = run_startup(home, remote)
    assert out["calls"] == ["git", "uv", "start"]  # no dependency work, no self-test


def test_a_healthy_update_syncs_checks_and_starts(tmp_path, remote):
    home = tmp_path / "home"
    run_startup(home, remote)
    publish(remote, "two")

    out = run_startup(home, remote)

    assert out["calls"] == ["git", "uv", "sync upgrade=False required=False", "selftest", "start"]
    assert version(home) == "two"


def test_a_broken_update_rolls_back_and_is_not_retried(tmp_path, remote):
    home = tmp_path / "home"
    run_startup(home, remote)
    publish(remote, "two")

    broken = run_startup(home, remote, healthy=False)
    assert broken["error"] is None
    assert broken["calls"] == [
        "git", "uv", "sync upgrade=False required=False", "selftest",
        "sync upgrade=False required=True",  # rebuilt the previous version's environment
        "start",
    ]  # fmt: skip
    assert version(home) == "one"  # went back to the working version

    again = run_startup(home, remote, healthy=False)  # the bad release is still on the server
    assert again["calls"] == ["git", "uv", "start"]  # skipped quietly: no flip-flopping, no self-test
    assert version(home) == "one"

    publish(remote, "three")  # a fixed release arrives
    fixed = run_startup(home, remote, healthy=True)
    assert "selftest" in fixed["calls"] and fixed["calls"][-1] == "start"
    assert version(home) == "three"


def test_a_first_install_that_fails_its_self_check_stops(tmp_path, remote):
    out = run_startup(tmp_path / "home", remote, healthy=False)
    assert "self-check" in out["error"]
    assert "start" not in out["calls"]


def test_dependencies_are_refreshed_once_a_day(tmp_path, remote):
    home = tmp_path / "home"
    run_startup(home, remote)
    (home / "last-dependency-refresh.txt").write_text("2000-01-01")

    out = run_startup(home, remote)

    assert out["calls"] == ["git", "uv", "sync upgrade=True required=False", "start"]


def test_offline_launch_still_starts_the_installed_app(tmp_path, remote):
    home = tmp_path / "home"
    run_startup(home, remote)
    away = remote.with_name("remote-away.git")
    remote.rename(away)
    try:
        out = run_startup(home, remote)
    finally:
        away.rename(remote)
    assert out["error"] is None and out["calls"][-1] == "start"


# --- the Desktop shortcut ------------------------------------------------------------------------------
def test_install_creates_a_desktop_shortcut_that_runs_the_launcher(tmp_path, remote):
    home, desktop = tmp_path / "home", tmp_path / "Desktop"
    install(home, remote)
    result = ps_json(
        "New-DesktopShortcut | Out-Null; "
        "$sc = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $env:YTD_SHORTCUT_DIR 'YTD.lnk')); "
        "[pscustomobject]@{ target = $sc.TargetPath; args = $sc.Arguments; icon = $sc.IconLocation; dir = $sc.WorkingDirectory } | ConvertTo-Json -Compress",
        home,
        remote,
        {"YTD_SHORTCUT_DIR": str(desktop)},
    )
    assert result["target"].lower().endswith("powershell.exe")
    assert "-ExecutionPolicy Bypass" in result["args"]
    assert str(home / "app" / "windows" / "ytd.ps1") in result["args"]
    assert result["icon"].startswith(str(home / "app" / "windows" / "ytd.ico"))
    assert Path(result["dir"]) == home / "app"


def test_install_mode_adds_the_shortcut_during_startup(tmp_path, remote):
    desktop = tmp_path / "Desktop"
    body = STUBS + "$Install = [switch]$true; Start-Ytd; ConvertTo-Json -Compress -InputObject @($calls.ToArray())"
    ps_json(body, tmp_path / "home", remote, {"YTD_SHORTCUT_DIR": str(desktop)})
    assert (desktop / "YTD.lnk").is_file()


def test_no_launch_flag_is_honoured(tmp_path, remote):
    body = STUBS + "$NoLaunch = [switch]$true; Start-Ytd; ConvertTo-Json -Compress -InputObject @($calls.ToArray())"
    calls = ps_json(body, tmp_path / "home", remote)
    assert "start" not in calls and "selftest" in calls
