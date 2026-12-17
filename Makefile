.PHONY: install check test build compose

install:
	cd backend && uv sync --locked --python 3.12
	cd frontend && npm ci

check:
	cd backend && uv run --locked ruff check .
	cd backend && uv run --locked ruff format --check .
	cd backend && uv run --locked mypy app tests
	cd frontend && npm run lint
	cd frontend && npm run typecheck

test:
	cd backend && uv run --locked pytest -q
	cd frontend && npm test

build:
	cd frontend && npm run build

compose:
	docker compose up --build
