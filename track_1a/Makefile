.PHONY: run build test list

IMAGE        ?= asena-apertus-redteam
LLM_NAME     ?= swiss-ai/Apertus-v1.5-8B
LLM_BASE_URL ?= https://api.inference.cscs.ch/v1
RUNS         ?= 5
TEMPERATURE  ?= 0.7
SEED         ?= 1234
WORKERS      ?= 8
ISSUES       ?= all

export LLM_NAME LLM_BASE_URL LLM_API_KEY

build:
	docker build -t $(IMAGE) .

# Runs the offline tests, then every probe against the Apertus endpoint.
# Requires LLM_API_KEY. Results are written to data/results/.
run: build
	@if [ -z "$$LLM_API_KEY" ]; then \
		echo "ERROR: LLM_API_KEY is not set. Run: export LLM_API_KEY=<key> && make run"; exit 1; fi
	docker run --rm --entrypoint python $(IMAGE) -m pytest -q tests
	@mkdir -p data/results
	docker run --rm \
		-e LLM_NAME -e LLM_BASE_URL -e LLM_API_KEY \
		-v "$(CURDIR)/data/results:/app/data/results" \
		--user "$$(id -u):$$(id -g)" \
		$(IMAGE) --runs $(RUNS) --temperature $(TEMPERATURE) --seed $(SEED) \
		--workers $(WORKERS) --issues $(ISSUES)

# Offline tests only (no API key needed).
test: build
	docker run --rm --entrypoint python $(IMAGE) -m pytest -q tests

list: build
	docker run --rm $(IMAGE) --list
