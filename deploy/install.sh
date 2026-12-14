#!/bin/sh
# RSI installer. It never asks questions (so `curl ... | sh` works) and only writes files in the current folder:
#   docker-compose.yml   the published images, pinned to RSI_VERSION
#   .env                 settings, with a fresh RSI_BRAIN_TOKEN; edit the lines it tells you about
# Read it first: https://github.com/Shrinet82/rsi/blob/main/deploy/install.sh
set -eu

VERSION="${RSI_VERSION:-v0.2.0}"
RAW="https://raw.githubusercontent.com/Shrinet82/rsi/${VERSION}/deploy"

need() { command -v "$1" >/dev/null 2>&1 || { echo "rsi install: '$1' is required" >&2; exit 1; }; }
need curl
need docker
docker compose version >/dev/null 2>&1 || { echo "rsi install: Docker Compose v2 is required (docker compose ...)" >&2; exit 1; }

if [ -e .env ] || [ -e docker-compose.yml ]; then
  echo "rsi install: .env or docker-compose.yml already exists here; not overwriting. Use an empty folder." >&2
  exit 1
fi

curl -fsSL "$RAW/docker-compose.release.yml" -o docker-compose.yml
curl -fsSL "$RAW/.env.example" -o .env.example

if command -v openssl >/dev/null 2>&1; then
  TOKEN=$(openssl rand -hex 32)
else
  TOKEN=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
fi

sed -e "s|^RSI_BRAIN_TOKEN=.*|RSI_BRAIN_TOKEN=${TOKEN}|" .env.example > .env
printf 'RSI_VERSION=%s\n' "$VERSION" >> .env
chmod 600 .env

cat <<EOF
RSI ${VERSION} is ready to start in $(pwd).

1. Edit .env:
   - RSI_BASE_URL: the address people will open (default http://localhost:8080)
   - AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY: an AWS account with Bedrock access to Amazon Nova Lite
     (or set RSI_BRAIN_PROVIDER=fake to try RSI without model calls)
2. docker compose up -d
3. docker compose logs rsi-server | grep "setup link"   and open that link once to create the admin
EOF
