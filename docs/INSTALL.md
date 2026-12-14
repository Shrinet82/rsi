# Installing RSI

RSI runs as two containers on one machine: `rsi-server` (the web app and the only database user) and `rsi-brain` (the agent that suggests triage and runs the self-improvement gate). The data lives in one Docker volume.

## What you need

- A Linux or macOS machine (or a small VM) with Docker and Docker Compose v2, and about 1 GB of disk for the two images. RSI has not been load-tested yet; a small VM is the intended size.
- An AWS account with Amazon Bedrock access to `us.amazon.nova-lite-v1:0`, or nothing at all for a dry run (`RSI_BRAIN_PROVIDER=fake`).
- A local disk for the volume. Network file systems such as NFS are not supported, because SQLite needs real file locks.

## Install

The script below writes only two files in the current folder and asks no questions. [Read it first](../deploy/install.sh).

```bash
mkdir rsi && cd rsi
curl -fsSL https://raw.githubusercontent.com/Shrinet82/rsi/v0.2.0/deploy/install.sh | sh
```

Then edit `.env`:

| Setting | What to put |
| --- | --- |
| `RSI_BASE_URL` | the address people open, for example `https://rsi.example.com` or `http://localhost:8080` |
| `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | credentials allowed to call Bedrock; or `RSI_BRAIN_PROVIDER=fake` for a dry run |

Start it and create the first admin:

```bash
docker compose up -d
docker compose logs rsi-server | grep "setup link"
```

Open the setup link once. It works for 24 hours. If it expires, print a fresh one with `docker compose exec rsi-server /rsi-server setup-link`.

### Without the script

```bash
mkdir rsi && cd rsi
curl -fsSLo docker-compose.yml https://raw.githubusercontent.com/Shrinet82/rsi/v0.2.0/deploy/docker-compose.release.yml
curl -fsSLo .env https://raw.githubusercontent.com/Shrinet82/rsi/v0.2.0/deploy/.env.example
openssl rand -hex 32   # paste this as RSI_BRAIN_TOKEN in .env, then fill in the table above
docker compose up -d
```

## First steps after signing in

1. **Settings › Areas.** Add the parts of your product that tickets belong to (for example billing, frontend, infra), each with a one-line description and an optional default assignee. The agent needs at least one area before it can suggest anything.
2. **Settings › People.** Invite your team. RSI sends no email: you get a one-time link to pass on.
3. Create tickets. Each one gets a suggested area and priority within seconds. Review them on the **Review** page. Every review becomes learning data.

## HTTPS

Put RSI behind any reverse proxy that terminates TLS, and set `RSI_BASE_URL` to the `https://` address so cookies are marked Secure. If the proxy runs on the same Docker network, add its address range to `RSI_TRUSTED_PROXIES` so sign-in limits see real client addresses.

For example, with Caddy:

```
rsi.example.com {
    reverse_proxy localhost:8080
}
```

## Backups, restore and upgrades

- **Backup:** run `docker compose exec rsi-server /rsi-server backup`. It writes an online copy to `/data/backups/` inside the volume. RSI also makes one before every database upgrade, and it keeps the last 10.
- **Restore:**

  ```bash
  docker compose stop rsi-server
  docker compose run --rm rsi-server restore /data/backups/<file>
  docker compose start rsi-server
  ```

  The database being replaced is backed up first.
- **Upgrade:** set `RSI_VERSION` in `.env` to the new version, then run `docker compose pull && docker compose up -d`. Database changes apply on start, after an automatic backup.

## Settings reference

| Variable | Default | Meaning |
| --- | --- | --- |
| `RSI_BASE_URL` | required | public address, scheme and host (and port), no path |
| `RSI_BRAIN_TOKEN` | required | shared secret between the two containers, at least 32 characters |
| `RSI_BRAIN_PROVIDER` | `bedrock` | `fake` answers every ticket with the first area and low priority, without model calls |
| `AWS_REGION` and keys or `AWS_PROFILE` | none | model access for the brain |
| `RSI_MODEL` | `us.amazon.nova-lite-v1:0` | Bedrock model id |
| `RSI_GATE_MIN_FRESH` | `100` | reviews (at least 14 days old) needed before the first self-improvement attempt |
| `RSI_TRUSTED_PROXIES` | none | comma-separated CIDRs of your reverse proxy |
| `RSI_PORT` | `8080` | host port in the compose file |
| `RSI_VERSION` | the installed version | image tag to run |
| `RSI_LOG_LEVEL` | `info` | `debug`, `info`, `warn` or `error` |

## What RSI sends where

- **Ticket titles and descriptions** go to the model provider (Amazon Bedrock in your AWS account) to make suggestions.
- **Nothing else** leaves the machine. There is no telemetry.
- **Model cost** is recorded per call and shown on the Learning page. Measured during development, a suggestion cost $0.00002 to $0.00005 on Nova Lite.
