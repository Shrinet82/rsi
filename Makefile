# Go runs inside the official image, so the host's Go version does not matter.
GO_IMAGE := golang:1.27
GO := docker run --rm -u $$(id -u):$$(id -g) -e HOME=/tmp -e GOCACHE=/cache/build -e GOMODCACHE=/cache/mod \
	-v $(CURDIR)/server:/src -v rsi-go-cache:/cache -w /src $(GO_IMAGE) go

.PHONY: go-test go-vet go-tidy go-build image brain-image contract up down python-test check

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

brain-image:
	docker build -f deploy/Dockerfile.brain -t rsi-brain:dev .

# The Go client against a real brain container (dry-run provider), as CI does.
contract: brain-image
	@TOK=$$(openssl rand -hex 32); docker rm -f rsi-brain-contract >/dev/null 2>&1; \
	docker run -d --name rsi-brain-contract -p 127.0.0.1:18000:8000 -e RSI_BRAIN_TOKEN=$$TOK -e RSI_BRAIN_PROVIDER=fake rsi-brain:dev >/dev/null; \
	for i in $$(seq 1 60); do curl -fs 127.0.0.1:18000/v1/health >/dev/null && break; sleep 1; done; \
	docker run --rm --network host -u $$(id -u):$$(id -g) -e HOME=/tmp -e GOCACHE=/cache/build -e GOMODCACHE=/cache/mod \
	  -e RSI_BRAIN_TEST_URL=http://127.0.0.1:18000 -e RSI_BRAIN_TEST_TOKEN=$$TOK -v $(CURDIR)/server:/src -v rsi-go-cache:/cache -w /src \
	  $(GO_IMAGE) go test -count=1 -run TestBrainContract ./internal/brain/; s=$$?; docker rm -f rsi-brain-contract >/dev/null; exit $$s

up:
	docker compose -f deploy/docker-compose.yml up -d --build

down:
	docker compose -f deploy/docker-compose.yml down

python-test:
	uv run pytest -q && uv run ruff check src tests research && uv run mypy src

check: go-vet go-test python-test
