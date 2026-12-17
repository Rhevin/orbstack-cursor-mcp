# OrbStack MCP Server (Python)

An MCP server that lets Cursor, Claude Desktop, and other AI tools manage your OrbStack Docker containers, Linux VMs, and Kubernetes clusters.

## 33 Tools Included

- **Docker Containers** — list, run, stop, start, restart, remove, logs, exec, inspect, stats
- **Docker Images** — list, pull, remove
- **Docker Compose** — up, down, ps
- **Docker System** — prune, disk usage
- **Docker Networks & Volumes** — list, create
- **OrbStack Linux VMs** — list, start, stop, create, delete, run commands, info
- **Kubernetes** — get resources, describe, logs, apply manifests

## Prerequisites

- [OrbStack](https://orbstack.dev/) installed and running
- [uv](https://docs.astral.sh/uv/) (it installs Python 3.11+ for you)
- `docker` and `orb` commands working in your terminal

## Security

- Commands run without a shell, so tool arguments cannot inject host commands.
- Docker and kubectl calls are pinned to the `orbstack` context, so they never touch another engine or cluster.
- Names and IDs that start with `-` are rejected, so they cannot smuggle in extra flags.
- Read-only tools carry the MCP `readOnlyHint`; clients treat the rest as destructive and can ask before running them.
- Output is cut to the last 50,000 characters; `docker run`, pulls, compose and `orb create` get 300 seconds, other commands 30.
- Failed commands come back as MCP errors (`isError`), not as successful text.
- Some tools still reach your Mac by design. Only connect agents you trust:
  - `orb_run`: OrbStack Linux machines mount `/Users` and can run macOS commands with `mac`, so this is close to running commands on your Mac.
  - `docker_run` volumes: mounting `/`, `~`, `~/.ssh` or `/var/run/docker.sock` gives the container that access (the socket means full control of Docker).
  - `docker_compose_up` and `kubectl_apply` run whatever the file defines, including privileged containers and pods.

## Install

Install [uv](https://docs.astral.sh/uv/) once; it fetches Python 3.11+ and the dependencies itself:

```bash
brew install uv
```

Then run the server straight from GitHub, no clone needed:

```bash
uvx --from git+https://github.com/Rhevin/orbstack-cursor-mcp orbstack-mcp
```

Add `@<tag>` after the URL to pin a release. Each MCP config below runs this same command.

## Setup with Claude Code

```bash
claude mcp add orbstack -- uvx --from git+https://github.com/Rhevin/orbstack-cursor-mcp orbstack-mcp
```

## Setup with Cursor or Claude Desktop

Cursor: `.cursor/mcp.json` in your project (or global settings). Claude Desktop: `~/Library/Application Support/Claude/claude_desktop_config.json`.

```json
{
  "mcpServers": {
    "orbstack": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Rhevin/orbstack-cursor-mcp", "orbstack-mcp"]
    }
  }
}
```

If the app cannot find `uvx`, use its full path from `which uvx`.

## From source

```bash
git clone https://github.com/Rhevin/orbstack-cursor-mcp
cd orbstack-cursor-mcp
uv run orbstack-mcp
```

## Test with MCP Inspector

```bash
npx @modelcontextprotocol/inspector uvx --from git+https://github.com/Rhevin/orbstack-cursor-mcp orbstack-mcp
```

## License

Apache 2.0
