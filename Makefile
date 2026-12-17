.PHONY: check lint fmt types test dev dev-fixture smoke eval seal ship

check: lint types test  ## ruff, ruff format --check, mypy --strict, pytest

lint:
	uv run ruff check src tests eval
	uv run ruff format --check src tests eval

fmt:
	uv run ruff check --fix src tests eval
	uv run ruff format src tests eval

types:
	uv run mypy

test:
	uv run pytest -q

dev:  ## live checker (needs OPENAI_API_KEY in .env), reloads on change
	uv run --env-file .env uvicorn --factory temoin.main:app --port 8080 --reload --no-access-log

dev-fixture:  ## no model: every check is labelled fixture
	TEMOIN_FIXTURE=1 uv run uvicorn --factory temoin.main:app --port 8080 --reload --no-access-log

smoke:  ## reads and one test task against a running server: make smoke URL=https://<host>
	uv run python -m temoin.smoke $(or $(URL),http://localhost:8080)

seal:  ## move 8 clips (4 genuine, one per fake kind) into sealed/ before any result is seen
	uv run python eval/seal.py

eval:  ## run the eval on the tuning clips (or SET=sealed at the gate), live, costs tokens
	uv run --env-file .env python eval/run.py $(or $(SET),tune)

ship:  ## deploy the committed tree to Railway and wait for it to answer on that commit
	sh scripts/ship.sh
