import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def write_executable(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(0o755)


def run_script(script: Path, args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(script), *args],
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=10,
    )


@pytest.fixture
def daily_script(tmp_path: Path):
    script = tmp_path / "run_daily.sh"
    shutil.copy(ROOT / script.name, script)
    (tmp_path / ".env").write_text("EVENTS_QUERY_PARAMS=program=test&orgUnit=test\n")
    (tmp_path / "docker-compose.yml").write_text("services: {}\n")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\nprintf 'simulated mediator failure\\n'\nexit 23\n",
    )
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    return script, env


@pytest.mark.parametrize(
    ("args", "expected_exit", "expected_summary"),
    [
        (["--cron", "--program-stage", "stage1"], 1, True),
        (["--cron"], 23, False),
    ],
    ids=["per-program-stage", "without-program-stage"],
)
def test_run_daily_surfaces_mediator_failures_in_cron_mode(
    daily_script, args, expected_exit, expected_summary
):
    script, env = daily_script

    result = run_script(script, args, env)
    output = result.stdout + result.stderr

    assert result.returncode == expected_exit
    assert "Mediator failed with exit code 23" in output
    assert "simulated mediator failure" in output
    assert ("stage1" in output) is expected_summary


@pytest.fixture
def deploy_script(tmp_path: Path):
    script = tmp_path / "deploy.sh"
    shutil.copy(ROOT / script.name, script)
    (tmp_path / ".env").write_text("")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    command_log = tmp_path / "commands.log"
    write_executable(
        bin_dir / "docker",
        "#!/usr/bin/env bash\nprintf 'docker %s\\n' \"$*\" >> \"$COMMAND_LOG\"\nexit 0\n",
    )
    write_executable(
        bin_dir / "rsync",
        "#!/usr/bin/env bash\nprintf 'rsync %s\\n' \"$*\" >> \"$COMMAND_LOG\"\nexit 0\n",
    )
    write_executable(
        bin_dir / "ssh",
        "#!/usr/bin/env bash\nprintf 'ssh %s\\n' \"$*\" >> \"$COMMAND_LOG\"\nexit 0\n",
    )
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "COMMAND_LOG": str(command_log),
    }
    return script, env, command_log


def test_deploy_skip_systemd_avoids_remote_timer_commands(deploy_script):
    script, env, command_log = deploy_script

    result = run_script(script, ["--server", "user@example.test", "--skip-systemd"], env)

    assert result.returncode == 0, result.stdout + result.stderr
    commands = command_log.read_text()
    assert "docker compose build" in commands
    assert "docker compose ps" in commands
    assert "sudo install" not in commands
    assert "systemctl status" not in commands
