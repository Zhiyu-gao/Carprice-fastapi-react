.PHONY: check gate test format check-python check-web check-types deploy logs ps

check:
	./scripts/quality/check_all.sh

gate:
	bash scripts/quality_gate.sh

test:
	python3 -m pytest -q tests

format:
	./scripts/quality/format_all.sh

check-python:
	uv run --project ai_service ruff check ai_service/app
	uv run --project backend ruff check backend/app

check-web:
	npm --prefix frontend run lint:strict
	npm --prefix frontend run typecheck
	npm --prefix mobile2 run lint
	npm --prefix mobile2 run typecheck

check-types:
	uv run --project ai_service mypy ai_service/app
	uv run --project backend mypy backend/app

deploy:
	bash deploy.sh

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps
