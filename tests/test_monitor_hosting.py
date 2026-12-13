"""Offline checks for worker packaging and the Windows installer."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile.worker").read_text(encoding="utf-8")
INSTALLER = ROOT / "tools" / "install-monitor.ps1"


def test_single_private_worker_with_persistent_state():
    config = yaml.safe_load((ROOT / "compose.worker.yaml").read_text(encoding="utf-8"))
    assert list(config["services"]) == ["monitor"]
    worker = config["services"]["monitor"]
    assert worker["build"]["dockerfile"] == "Dockerfile.worker"
    assert worker["restart"] == "unless-stopped"
    assert worker["read_only"] is True and worker["init"] is True
    assert worker["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in worker["security_opt"]
    assert not {"ports", "privileged", "network_mode", "environment", "env_file"} & worker.keys()
    assert worker["healthcheck"]["test"] == ["CMD", "python", "-m", "jobfinder.monitor", "health"]
    mounts = {entry["target"]: entry for entry in worker["volumes"]}
    assert set(mounts) == {"/app/data", "/app/private", "/app/master", "/app/.env", "/app/jobfinder.yml"}
    for target, entry in mounts.items():
        assert entry["type"] == "bind" and entry["source"] == target.replace("/app/", "./")
        assert entry["bind"]["create_host_path"] is False
        assert entry.get("read_only", False) == (target != "/app/data")


def test_build_inputs_and_nonroot_user():
    rules = [line for line in (ROOT / ".dockerignore").read_text().splitlines()
             if line and not line.startswith("#")]
    assert rules[0] == "**"
    assert {line for line in rules if line.startswith("!")} == {
        "!requirements.txt", "!requirements-crawler.txt", "!jf.py",
        "!jobfinder/*.py", "!jobfinder/discover/*.py",
        "!jobfinder/ui/*.css", "!jobfinder/ui/*.js", "!jobfinder/ui/*.html",
        "!data/market-evidence.json", "!data/targets/ats_map.json", "!data/targets/companies.json",
    }
    assert "**/.env*" in rules and "**/.git/**" in rules
    assert "**/*[Bb][Aa][Cc][Kk][Uu][Pp]*" in rules
    assert "COPY . " not in DOCKERFILE
    assert "ARG CRAWLER=0" in DOCKERFILE and "-r requirements-crawler.txt" in DOCKERFILE
    user = next(s for s in DOCKERFILE.splitlines() if s.startswith("USER "))
    assert "WORKER_UID" in user and "WORKER_GID" in user
    assert 'test "$WORKER_UID" -gt 0' in DOCKERFILE and 'test "$WORKER_GID" -gt 0' in DOCKERFILE


@pytest.fixture
def packaged_worker(tmp_path):
    if sys.platform == "win32":
        pytest.skip("Linux container entrypoint")
    # Simulate Docker COPY and mounts in an isolated tree. A future attempt
    # to reach a board or Telegram from check fails the child process.
    app = tmp_path / "app"
    for line in DOCKERFILE.splitlines():
        if line.startswith("COPY "):
            *patterns, directory = line.split()[1:]
            target = app / directory
            target.mkdir(parents=True, exist_ok=True)
            for pattern in patterns:
                for path in ROOT.glob(pattern):
                    shutil.copyfile(path, target / path.name)
    for name in ("private", "master"):
        (app / name).mkdir()
    (app / ".env").write_text("", encoding="ascii")
    (app / "jobfinder.yml").touch()
    (app / "sitecustomize.py").write_text(
        "import os, sys\n"
        "def block(event, args):\n"
        "    if event in ('socket.connect', 'socket.getaddrinfo'): os._exit(86)\n"
        "sys.addaudithook(block)\n",
        encoding="ascii",
    )
    entry = json.loads(next(s.removeprefix("ENTRYPOINT ") for s in DOCKERFILE.splitlines()
                            if s.startswith("ENTRYPOINT ")))
    assert 'CMD ["run"]' in DOCKERFILE and 'exec python -m jobfinder.monitor "$@"' in entry[2]
    env = {"HOME": str(tmp_path / "home"), "PATH": str(Path(sys.executable).parent) + os.pathsep + os.defpath,
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(app)}
    return app, entry, env


def test_offline_preflight_with_only_packaged_files(packaged_worker):
    app, entry, env = packaged_worker
    check = subprocess.run([*entry, "check"], cwd=app, env=env, timeout=30, capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr
    assert "preview" in check.stdout.lower()
    (app / ".env").write_text("TELEGRAM_BOT_TOKEN=1:fake-test-value\nTELEGRAM_CHAT_ID=12345678\n")
    ready = subprocess.run([*entry, "check"], cwd=app, env=env, timeout=30, capture_output=True, text=True)
    assert ready.returncode == 0 and "telegram" in ready.stdout.lower(), ready.stdout + ready.stderr
    assert "fake-test-value" not in ready.stdout + ready.stderr
    assert "12345678" not in ready.stdout + ready.stderr
    assert not list((app / "data").glob("*.db"))


def test_packaged_loop_heartbeat_and_termination(packaged_worker):
    app, entry, env = packaged_worker
    (app / "private" / "monitor.json").write_text('{"boards":{"ashby:g2":2},"delivery":"preview"}')
    # Exercise the real polling loop and signal handler against an empty board.
    # The network guard in sitecustomize remains active for every subprocess.
    with (app / "sitecustomize.py").open("a", encoding="ascii") as script:
        script.write(
            "import requests\n"
            "def board(*args, **kwargs):\n"
            "    r = requests.Response()\n"
            "    r.status_code = 200\n"
            "    r._content = b'{\"jobs\":[]}'\n"
            "    r._content_consumed = True\n"
            "    return r\n"
            "requests.get = board\n"
        )
    health = ["python", "-m", "jobfinder.monitor", "health"]
    worker = subprocess.Popen([*entry, "run"], cwd=app, env=env)
    try:
        deadline = time.monotonic() + 20
        while not (app / "data" / "priority-watch.db").is_file():
            assert worker.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        subprocess.run(health, cwd=app, env=env, timeout=30, check=True)
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()
            raise
    assert worker.returncode == 0
    assert subprocess.run(health, cwd=app, env=env, timeout=30).returncode == 1
    report = json.loads(subprocess.check_output([*entry, "status"], cwd=app, env=env, timeout=30))
    assert report["state"] == "stopped" and report["sources"][0]["last_ok"]
    assert (app / "data" / "priority-watch.db").stat().st_mode & 0o077 == 0


def test_windows_installer_scope_and_restart_controls():
    script = INSTALLER.read_text(encoding="ascii")
    assert "Assert-RoleTrailTaskOwner" in script and "Assert-RoleTrailNoDuplicateTask" in script
    assert "-AtLogOn -User $identity.Name" in script and "-Repetition" not in script
    assert "-LogonType Interactive -RunLevel Limited" in script
    assert "-MultipleInstances IgnoreNew" in script and "-ExecutionTimeLimit ([TimeSpan]::Zero)" in script
    assert "-RestartCount" in script and "-RestartInterval" in script
    assert "$arguments = '-m jobfinder.monitor run'" in script
    assert script.index("& $exe -m jobfinder.monitor check") < script.index("Register-ScheduledTask ")
    assert "Disable-ScheduledTask" in script and "Stop-ScheduledTask" in script
    assert "Unregister-ScheduledTask" in script and "ShouldProcess" in script


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell mock scheduler")
def test_windows_lifecycle_against_fake_scheduler(tmp_path):
    root = tmp_path / "fixture checkout"
    tools = root / "tools"
    tools.mkdir(parents=True)
    for path in (INSTALLER, INSTALLER.with_name("scheduled-task-scope.ps1")):
        shutil.copyfile(path, tools / path.name)
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(root / ".venv")],
                   timeout=30, check=True)
    (root / "jobfinder").mkdir()
    (root / "jobfinder" / "__init__.py").touch()
    (root / "jobfinder" / "monitor.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "assert sys.argv[1:] == ['check']\n"
        "sys.exit(2 if Path('invalid').exists() else 0)\n", encoding="ascii",
    )
    fixture = root / "fake.ps1"
    fixture.write_text(_MOCK_SCHEDULER, encoding="ascii")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(fixture)],
                            cwd=root, timeout=60, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


_MOCK_SCHEDULER = r"""
$ErrorActionPreference = 'Stop'
$global:Task = $null
$global:Starts = 0
$global:Stops = 0
function Get-ScheduledTask { $global:Task }
function Get-ScheduledTaskInfo { $global:Task.State }
function New-ScheduledTaskAction {
    param($Execute, $WorkingDirectory, $Argument)
    [pscustomobject]@{Execute=$Execute; WorkingDirectory=$WorkingDirectory; Arguments=$Argument}
}
function New-ScheduledTaskTrigger { param([switch]$AtLogOn, $User) }
function New-ScheduledTaskSettingsSet { }
function New-ScheduledTaskPrincipal {
    param($UserId)
    [pscustomobject]@{UserId=$UserId}
}
function Register-ScheduledTask {
    param($TaskPath, $TaskName, $Action, $Principal, [switch]$Force)
    $global:Task = [pscustomobject]@{TaskPath=$TaskPath; TaskName=$TaskName; Actions=@($Action);
                                     Principal=$Principal; State='Ready'}
}
function Start-ScheduledTask { $global:Starts++; $global:Task.State='Running' }
function Disable-ScheduledTask { $global:Task.State='Disabled' }
function Enable-ScheduledTask { $global:Task.State='Ready' }
function Stop-ScheduledTask { $global:Stops++ }
function Unregister-ScheduledTask { $global:Task = $null }
$installer = Join-Path $PSScriptRoot 'tools\install-monitor.ps1'
& $installer -WhatIf
if ($global:Task) { throw 'Preview registered a task' }
New-Item -Path 'invalid' -ItemType File | Out-Null
try { & $installer; throw 'Invalid check allowed' }
catch { if ($_.Exception.Message -notlike '*Fix the monitor configuration*') { throw } }
if ($global:Task) { throw 'Failed check registered a task' }
Remove-Item -LiteralPath 'invalid'
& $installer
& $installer
& $installer -Status
if ($global:Starts -ne 1) { throw 'Duplicate launch' }
& $installer -Stop
if ($global:Stops -ne 1 -or $global:Task.State -ne 'Disabled') { throw 'Stop failed' }
& $installer -Start
if ($global:Starts -ne 2 -or $global:Task.State -ne 'Running') { throw 'Start failed' }
& $installer -Remove -WhatIf
if (-not $global:Task) { throw 'Preview removed a task' }
& $installer -Remove
if ($global:Task -or $global:Stops -ne 2) { throw 'Removal failed' }
"""
