.PHONY: install test lint run demo docker

install:
	pip install -e ".[dev]"

test:
	pytest --cov=site_upgrade --cov-report=term-missing

lint:
	ruff check src tests

run:
	python -m site_upgrade.cli samples/sites.jsonl --summary

demo:
	@echo "--- default operator ---"
	@python -m site_upgrade.cli samples/sites.jsonl --summary
	@echo "--- beta operator (same data, different ruleset) ---"
	@python -m site_upgrade.cli samples/sites.jsonl -r config/operator_beta.yaml --summary

docker:
	docker build -t site-upgrade-engine .
