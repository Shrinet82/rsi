# Go runs inside the official image, so the host's Go version does not matter.
GO_IMAGE := golang:1.27
GO := docker run --rm -u $$(id -u):$$(id -g) -e HOME=/tmp -e GOCACHE=/cache/build -e GOMODCACHE=/cache/mod \
	-v $(CURDIR)/server:/src -v rsi-go-cache:/cache -w /src $(GO_IMAGE) go

.PHONY: go-test go-vet go-tidy go-build image up down python-test check

go-test:
	$(GO) test -race -count=1 ./...

go-vet:
	$(GO) vet ./...

go-tidy:
	$(GO) mod tidy

go-build:
	$(GO) build -trimpath -o /tmp/rsi-server ./cmd/rsi-server

image:
	docker build -f deploy/Dockerfile.server -t rsi-server:dev .

up:
	docker compose -f deploy/docker-compose.yml up -d --build

down:
	docker compose -f deploy/docker-compose.yml down

python-test:
	uv run pytest -q && uv run ruff check src tests research && uv run mypy src

check: go-vet go-test python-test
