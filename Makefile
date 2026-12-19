.PHONY: setup run api web test eval docker

setup:
	uv sync --locked --group dev
	cd frontend && npm ci
	test -f .env || cp .env.example .env
	test -f frontend/.env.local || cp frontend/.env.example frontend/.env.local

run:
	$(MAKE) -j2 api web

api:
	uv run uvicorn app.main:app --reload --port 8000

web:
	cd frontend && npm run dev -- --port 3000

test:
	uv run pytest
	uv run ruff check app tests evals
	uv run ruff format --check app tests evals

eval:
	mkdir -p evals/results
	uv run python -m evals.run --output evals/results/v2-$$(date -u +%Y%m%dT%H%M%SZ).json

docker:
	docker build --file Dockerfile.api --tag leadscore-api:local .
