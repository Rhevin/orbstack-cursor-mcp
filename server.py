#!/usr/bin/env python3
"""
OrbStack MCP Server
Manage Docker containers, Linux VMs, and Kubernetes through MCP.
"""

import shlex
import subprocess

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

mcp = FastMCP("orbstack-mcp")

# Pin to OrbStack so the tools never act on another Docker engine or k8s cluster.
DOCKER = ["docker", "--context", "orbstack"]
KUBECTL = ["kubectl", "--context", "orbstack"]
# Tools without this hint are treated as destructive by MCP clients.
READ_ONLY = ToolAnnotations(readOnlyHint=True)


# ── Helper ─────────────────────────────────────────────────────────


def pos(*values: str) -> list[str]:
    """Return positional args, refusing values that the CLI would parse as flags."""
    for v in values:
        if not v or v.startswith("-"):
            raise ValueError(f"Invalid name or argument: {v!r}")
    return list(values)


MAX_OUTPUT = 50_000  # chars kept, so one call cannot flood the agent's context
SLOW = 300  # seconds for pulls, compose and VM creation, which often exceed 30


def run(
    args: list[str], timeout: int = 30, cwd: str | None = None, logs: bool = False
) -> str:
    """Run a command (no shell) and return its output, keeping the tail if long.

    Raises RuntimeError on failure, so MCP clients see the call as failed.
    logs=True merges stderr into the output: `docker logs` and `kubectl logs`
    pass the container's stderr through on their own stderr.
    """
    try:
        result = subprocess.run(
            args,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if logs else subprocess.PIPE,
            text=True,
            timeout=timeout,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Command timed out after {timeout} seconds.") from None
    except OSError as e:
        raise RuntimeError(str(e)) from None
    if result.returncode != 0:
        error = (
            (result.stderr or "").strip()
            or result.stdout.strip()
            or f"Command failed with code {result.returncode}"
        )
        raise RuntimeError(error[-MAX_OUTPUT:])
    out = result.stdout.strip() or "Done."
    if len(out) > MAX_OUTPUT:
        out = f"[truncated, last {MAX_OUTPUT} chars]\n" + out[-MAX_OUTPUT:]
    return out


# ── Docker Container Tools ─────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def docker_list_containers(all: bool = False) -> str:
    """List Docker containers. Set all=True to include stopped containers."""
    fmt = "table {{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
    return run(DOCKER + ["ps", *(["-a"] if all else []), "--format", fmt])


@mcp.tool()
def docker_run(
    image: str,
    name: str | None = None,
    ports: list[str] | None = None,
    env: list[str] | None = None,
    volumes: list[str] | None = None,
    detach: bool = True,
) -> str:
    """Create and start a new Docker container.

    Args:
        image: Docker image to run (e.g. 'nginx:latest')
        name: Container name
        ports: Port mappings (e.g. ['8080:80', '443:443'])
        env: Environment variables (e.g. ['KEY=value'])
        volumes: Volume mounts (e.g. ['/host:/container'])
        detach: Run in background (default: True)
    """
    cmd = DOCKER + ["run"]
    if detach:
        cmd.append("-d")
    if name:
        cmd.append(f"--name={name}")
    # --flag=value keeps a value from being read as another flag.
    cmd += [f"--publish={p}" for p in ports or []]
    cmd += [f"--env={e}" for e in env or []]
    cmd += [f"--volume={v}" for v in volumes or []]
    return run(cmd + pos(image), timeout=SLOW)  # may pull the image first


@mcp.tool()
def docker_stop(containers: list[str]) -> str:
    """Stop one or more running containers.

    Args:
        containers: Container names or IDs to stop
    """
    return run(DOCKER + ["stop", *pos(*containers)])


@mcp.tool()
def docker_start(containers: list[str]) -> str:
    """Start one or more stopped containers.

    Args:
        containers: Container names or IDs to start
    """
    return run(DOCKER + ["start", *pos(*containers)])


@mcp.tool()
def docker_restart(containers: list[str]) -> str:
    """Restart one or more containers.

    Args:
        containers: Container names or IDs to restart
    """
    return run(DOCKER + ["restart", *pos(*containers)])


@mcp.tool()
def docker_rm(containers: list[str], force: bool = False, volumes: bool = False) -> str:
    """Remove one or more containers.

    Args:
        containers: Container names or IDs to remove
        force: Force removal of running containers
        volumes: Remove associated volumes
    """
    cmd = DOCKER + ["rm"]
    if force:
        cmd.append("-f")
    if volumes:
        cmd.append("-v")
    return run(cmd + pos(*containers))


@mcp.tool(annotations=READ_ONLY)
def docker_logs(container: str, tail: int = 100) -> str:
    """Fetch logs from a container.

    Args:
        container: Container name or ID
        tail: Number of lines from the end (default: 100)
    """
    return run(DOCKER + ["logs", f"--tail={tail}", *pos(container)], logs=True)


@mcp.tool()
def docker_exec(container: str, command: str) -> str:
    """Execute a command inside a running container (no host shell; use
    'sh -c "..."' for pipes or redirects inside the container).

    Args:
        container: Container name or ID
        command: Command to execute (e.g. 'ls -la /app')
    """
    return run(DOCKER + ["exec", *pos(container), *shlex.split(command)])


@mcp.tool(annotations=READ_ONLY)
def docker_inspect(container: str) -> str:
    """Return detailed JSON information about a container.

    Args:
        container: Container name or ID
    """
    return run(DOCKER + ["inspect", *pos(container)])


@mcp.tool(annotations=READ_ONLY)
def docker_stats(containers: list[str] | None = None) -> str:
    """Show resource usage statistics for running containers.

    Args:
        containers: Specific container names/IDs (default: all running)
    """
    return run(DOCKER + ["stats", "--no-stream", *pos(*(containers or []))])


# ── Docker Image Tools ─────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def docker_images() -> str:
    """List all Docker images."""
    fmt = "table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}"
    return run(DOCKER + ["images", "--format", fmt])


@mcp.tool()
def docker_pull(image: str) -> str:
    """Pull a Docker image from a registry.

    Args:
        image: Image to pull (e.g. 'nginx:latest')
    """
    return run(DOCKER + ["pull", *pos(image)], timeout=SLOW)


@mcp.tool()
def docker_rmi(images: list[str], force: bool = False) -> str:
    """Remove one or more Docker images.

    Args:
        images: Image names or IDs to remove
        force: Force removal
    """
    return run(DOCKER + ["rmi", *(["-f"] if force else []), *pos(*images)])


# ── Docker Compose Tools ───────────────────────────────────────────


def compose(project_dir: str, args: list[str]) -> str:
    # cwd lets compose find compose.yaml / docker-compose.yml itself.
    return run(DOCKER + ["compose", *args], timeout=SLOW, cwd=project_dir)


@mcp.tool()
def docker_compose_up(
    project_dir: str, detach: bool = True, services: list[str] | None = None
) -> str:
    """Start services defined in a docker-compose file.

    Args:
        project_dir: Directory with the compose file (compose.yaml, docker-compose.yml, ...)
        detach: Run in background (default: True)
        services: Specific services to start
    """
    cmd = ["up"]
    if detach:
        cmd.append("-d")
    return compose(project_dir, cmd + pos(*(services or [])))


@mcp.tool()
def docker_compose_down(project_dir: str, volumes: bool = False) -> str:
    """Stop and remove services defined in a docker-compose file.

    Args:
        project_dir: Directory with the compose file (compose.yaml, docker-compose.yml, ...)
        volumes: Remove volumes too
    """
    return compose(project_dir, ["down", *(["-v"] if volumes else [])])


@mcp.tool(annotations=READ_ONLY)
def docker_compose_ps(project_dir: str) -> str:
    """List containers for a compose project.

    Args:
        project_dir: Directory with the compose file (compose.yaml, docker-compose.yml, ...)
    """
    return compose(project_dir, ["ps"])


# ── Docker System Tools ────────────────────────────────────────────


@mcp.tool()
def docker_system_prune(all: bool = False, volumes: bool = False) -> str:
    """Remove unused Docker data (containers, images, networks, build cache).

    Args:
        all: Remove all unused images, not just dangling
        volumes: Also prune volumes
    """
    cmd = DOCKER + ["system", "prune", "-f"]
    if all:
        cmd.append("-a")
    if volumes:
        cmd.append("--volumes")
    return run(cmd)


@mcp.tool(annotations=READ_ONLY)
def docker_system_df() -> str:
    """Show Docker disk usage."""
    return run(DOCKER + ["system", "df"])


# ── Docker Network Tools ───────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def docker_network_ls() -> str:
    """List Docker networks."""
    return run(DOCKER + ["network", "ls"])


@mcp.tool()
def docker_network_create(name: str, driver: str | None = None) -> str:
    """Create a Docker network.

    Args:
        name: Network name
        driver: Network driver (default: bridge)
    """
    cmd = DOCKER + ["network", "create"]
    if driver:
        cmd.append(f"--driver={driver}")
    return run(cmd + pos(name))


# ── Docker Volume Tools ────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def docker_volume_ls() -> str:
    """List Docker volumes."""
    return run(DOCKER + ["volume", "ls"])


@mcp.tool()
def docker_volume_create(name: str) -> str:
    """Create a Docker volume.

    Args:
        name: Volume name
    """
    return run(DOCKER + ["volume", "create", *pos(name)])


# ── OrbStack VM Tools ─────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def orb_list() -> str:
    """List OrbStack Linux machines (VMs)."""
    return run(["orb", "list"])


@mcp.tool()
def orb_start(machine: str) -> str:
    """Start an OrbStack Linux machine.

    Args:
        machine: Machine name to start
    """
    run(["orb", "start", *pos(machine)])
    return f"Machine '{machine}' started."


@mcp.tool()
def orb_stop(machine: str) -> str:
    """Stop an OrbStack Linux machine.

    Args:
        machine: Machine name to stop
    """
    run(["orb", "stop", *pos(machine)])
    return f"Machine '{machine}' stopped."


@mcp.tool()
def orb_create(distro: str, name: str | None = None) -> str:
    """Create a new OrbStack Linux machine.

    Args:
        distro: Linux distro (e.g. 'ubuntu', 'debian', 'fedora', 'arch')
        name: Custom machine name
    """
    run(["orb", "create", *pos(distro, *([name] if name else []))], timeout=SLOW)
    return f"Machine created with distro '{distro}'."


@mcp.tool()
def orb_delete(machine: str) -> str:
    """Delete an OrbStack Linux machine.

    Args:
        machine: Machine name to delete
    """
    run(["orb", "delete", "-f", *pos(machine)])
    return f"Machine '{machine}' deleted."


@mcp.tool()
def orb_run(machine: str, command: str) -> str:
    """Run a command inside an OrbStack Linux machine (no host shell; use
    'sh -c "..."' for pipes or redirects inside the machine).

    Args:
        machine: Machine name
        command: Command to run
    """
    # orb has no "--"; it stops reading flags at the command, so its first word is checked.
    argv = shlex.split(command) or [""]  # pos() refuses an empty command too
    return run(["orb", "run", "-m", *pos(machine, argv[0]), *argv[1:]])


@mcp.tool(annotations=READ_ONLY)
def orb_info() -> str:
    """Get OrbStack system info and status."""
    fmt = (
        "Server: {{.ServerVersion}} | Containers: {{.Containers}} | Images: {{.Images}}"
    )
    parts = []
    # Report each part even when the other fails (e.g. OrbStack stopped).
    for label, args in [
        ("OrbStack Status", ["orbctl", "status"]),
        ("Docker Info", DOCKER + ["info", "--format", fmt]),
    ]:
        try:
            parts.append(f"{label}:\n{run(args)}")
        except RuntimeError as e:
            parts.append(f"{label}:\nError: {e}")
    return "\n\n".join(parts)


# ── Kubernetes Tools ───────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def kubectl_get(
    resource: str,
    namespace: str | None = None,
    all_namespaces: bool = False,
) -> str:
    """Get Kubernetes resources (pods, services, deployments, etc.).

    Args:
        resource: Resource type (e.g. 'pods', 'services', 'deployments', 'nodes')
        namespace: Namespace (default: 'default')
        all_namespaces: Show resources across all namespaces
    """
    cmd = KUBECTL + ["get", *pos(resource)]
    if all_namespaces:
        cmd.append("-A")
    elif namespace:
        cmd.append(f"--namespace={namespace}")
    return run(cmd)


@mcp.tool(annotations=READ_ONLY)
def kubectl_describe(resource: str, name: str, namespace: str | None = None) -> str:
    """Describe a Kubernetes resource in detail.

    Args:
        resource: Resource type (e.g. 'pod', 'service')
        name: Resource name
        namespace: Namespace
    """
    cmd = KUBECTL + ["describe", *pos(resource, name)]
    if namespace:
        cmd.append(f"--namespace={namespace}")
    return run(cmd)


@mcp.tool(annotations=READ_ONLY)
def kubectl_logs(
    pod: str,
    namespace: str | None = None,
    container: str | None = None,
    tail: int | None = None,
) -> str:
    """Get logs from a Kubernetes pod.

    Args:
        pod: Pod name
        namespace: Namespace
        container: Specific container in the pod
        tail: Number of lines from the end
    """
    cmd = KUBECTL + ["logs", *pos(pod)]
    if namespace:
        cmd.append(f"--namespace={namespace}")
    if container:
        cmd.append(f"--container={container}")
    if tail is not None:
        cmd.append(f"--tail={tail}")
    return run(cmd, logs=True)


@mcp.tool()
def kubectl_apply(file: str, namespace: str | None = None) -> str:
    """Apply a Kubernetes manifest from a file path.

    Args:
        file: Path to the YAML/JSON manifest file
        namespace: Namespace
    """
    cmd = KUBECTL + ["apply", f"--filename={file}"]
    if namespace:
        cmd.append(f"--namespace={namespace}")
    return run(cmd)


# ── Run ────────────────────────────────────────────────────────────


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
