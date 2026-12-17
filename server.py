#!/usr/bin/env python3
"""
OrbStack MCP Server
Manage Docker containers, Linux VMs, and Kubernetes through MCP.
"""

import os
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
SLOW = 300  # seconds for pulls and compose, which often exceed the default


def run(args: list[str], timeout: int = 30) -> str:
    """Run a command (no shell) and return its output, keeping the tail if long."""
    try:
        result = subprocess.run(
            args, check=False, capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return f"Error: Command timed out after {timeout} seconds."
    except OSError as e:
        return f"Error: {e!s}"
    if result.returncode != 0:
        error = result.stderr.strip()
        out = (
            f"Error: {error}"
            if error
            else f"Command failed with code {result.returncode}"
        )
    else:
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
    return run(cmd + pos(image))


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
    return run(DOCKER + ["logs", f"--tail={tail}", *pos(container)])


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


def compose(project_dir: str) -> list[str]:
    return DOCKER + [
        "compose",
        f"--file={os.path.join(project_dir, 'docker-compose.yml')}",
    ]


@mcp.tool()
def docker_compose_up(
    project_dir: str, detach: bool = True, services: list[str] | None = None
) -> str:
    """Start services defined in a docker-compose file.

    Args:
        project_dir: Path to the directory containing docker-compose.yml
        detach: Run in background (default: True)
        services: Specific services to start
    """
    cmd = compose(project_dir) + ["up"]
    if detach:
        cmd.append("-d")
    return run(cmd + pos(*(services or [])), timeout=SLOW)


@mcp.tool()
def docker_compose_down(project_dir: str, volumes: bool = False) -> str:
    """Stop and remove services defined in a docker-compose file.

    Args:
        project_dir: Path to the directory containing docker-compose.yml
        volumes: Remove volumes too
    """
    return run(
        compose(project_dir) + ["down", *(["-v"] if volumes else [])], timeout=SLOW
    )


@mcp.tool(annotations=READ_ONLY)
def docker_compose_ps(project_dir: str) -> str:
    """List containers for a compose project.

    Args:
        project_dir: Path to the directory containing docker-compose.yml
    """
    return run(compose(project_dir) + ["ps"])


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
    result = run(["orb", "start", *pos(machine)])
    return result if "Error" in result else f"Machine '{machine}' started."


@mcp.tool()
def orb_stop(machine: str) -> str:
    """Stop an OrbStack Linux machine.

    Args:
        machine: Machine name to stop
    """
    result = run(["orb", "stop", *pos(machine)])
    return result if "Error" in result else f"Machine '{machine}' stopped."


@mcp.tool()
def orb_create(distro: str, name: str | None = None) -> str:
    """Create a new OrbStack Linux machine.

    Args:
        distro: Linux distro (e.g. 'ubuntu', 'debian', 'fedora', 'arch')
        name: Custom machine name
    """
    result = run(["orb", "create", *pos(distro, *([name] if name else []))])
    return result if "Error" in result else f"Machine created with distro '{distro}'."


@mcp.tool()
def orb_delete(machine: str) -> str:
    """Delete an OrbStack Linux machine.

    Args:
        machine: Machine name to delete
    """
    result = run(["orb", "delete", "-f", *pos(machine)])
    return result if "Error" in result else f"Machine '{machine}' deleted."


@mcp.tool()
def orb_run(machine: str, command: str) -> str:
    """Run a command inside an OrbStack Linux machine (no host shell; use
    'sh -c "..."' for pipes or redirects inside the machine).

    Args:
        machine: Machine name
        command: Command to run
    """
    return run(["orb", "run", "-m", *pos(machine), "--", *shlex.split(command)])


@mcp.tool(annotations=READ_ONLY)
def orb_info() -> str:
    """Get OrbStack system info and status."""
    status = run(["orbctl", "status"])
    fmt = (
        "Server: {{.ServerVersion}} | Containers: {{.Containers}} | Images: {{.Images}}"
    )
    docker_info = run(DOCKER + ["info", "--format", fmt])
    return f"OrbStack Status:\n{status}\n\nDocker Info:\n{docker_info}"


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
    if tail:
        cmd.append(f"--tail={tail}")
    return run(cmd)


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

if __name__ == "__main__":
    mcp.run(transport="stdio")
