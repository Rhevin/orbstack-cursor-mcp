import subprocess

import pytest

import server


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run(args, **kwargs):
        assert not kwargs.get("shell"), "commands must not go through a shell"
        seen.append(args)
        return subprocess.CompletedProcess(args, 0, "ok", "")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    return seen


def test_shell_metacharacters_stay_one_argument(calls):
    server.docker_logs("web; touch /tmp/pwned")
    assert calls[-1] == server.DOCKER + ["logs", "--tail=100", "web; touch /tmp/pwned"]


def test_docker_and_kubectl_pinned_to_orbstack(calls):
    server.docker_system_df()
    server.kubectl_get("pods")
    assert calls[0][:3] == ["docker", "--context", "orbstack"]
    assert calls[1][:3] == ["kubectl", "--context", "orbstack"]


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.docker_run("--privileged"),
        lambda: server.docker_stop(["--time=0", "web"]),
        lambda: server.docker_exec("--privileged", "id"),
        lambda: server.orb_run("-u", "id"),
        lambda: server.orb_run("vm", "-u root id"),
        lambda: server.orb_run("vm", ""),
        lambda: server.kubectl_describe("pod", "--raw=/"),
    ],
)
def test_flag_like_positionals_rejected(calls, call):
    with pytest.raises(ValueError):
        call()
    assert calls == []


def test_run_values_cannot_add_flags(calls):
    server.docker_run("nginx", name="x --privileged", ports=["--pid=host"])
    assert "--privileged" not in calls[-1]
    assert "--publish=--pid=host" in calls[-1]


def test_exec_splits_command_without_shell(calls):
    server.docker_exec("web", "sh -c 'ls | wc -l'")
    assert calls[-1][-3:] == ["sh", "-c", "ls | wc -l"]


def test_long_output_keeps_tail(monkeypatch):
    big = "x" * server.MAX_OUTPUT + "END"
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda args, **kw: subprocess.CompletedProcess(args, 0, big, ""),
    )
    out = server.docker_system_df()
    assert out.startswith("[truncated") and out.endswith("END")
    assert len(out) < len(big) + 100


def test_slow_commands_get_longer_timeout(monkeypatch):
    seen = {}

    def fake_run(args, **kw):
        seen[args[3]] = kw["timeout"]
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    server.docker_pull("nginx")
    server.docker_logs("web")
    assert seen == {"pull": server.SLOW, "logs": 30}


def test_failure_raises_so_client_sees_error(monkeypatch):
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda args, **kw: subprocess.CompletedProcess(
            args, 1, "", "no such container"
        ),
    )
    with pytest.raises(RuntimeError, match="no such container"):
        server.docker_logs("web")


def test_compose_runs_in_project_dir(monkeypatch):
    seen = {}

    def fake_run(args, **kw):
        seen.update(args=args, cwd=kw["cwd"])
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    server.docker_compose_ps("/proj")
    assert seen == {"args": server.DOCKER + ["compose", "ps"], "cwd": "/proj"}


def test_logs_include_stderr(monkeypatch):
    seen = {}

    def fake_run(args, **kw):
        seen["stderr"] = kw["stderr"]
        return subprocess.CompletedProcess(args, 0, "line", None)

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    server.docker_logs("web")
    assert seen["stderr"] is subprocess.STDOUT


def test_orb_run_passes_command_after_machine(calls):
    server.orb_run("vm", "ls -la /")
    assert calls[-1] == ["orb", "run", "-m", "vm", "ls", "-la", "/"]
