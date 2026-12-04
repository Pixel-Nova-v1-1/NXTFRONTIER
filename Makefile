.PHONY: api frontend test lint typecheck

api:
	python run_api.py

frontend:
	cd frontend && npm run dev

test:
	pytest -v
	cd frontend && npm run test

lint:
	ruff check api nova_study tests
	cd frontend && npm run lint

typecheck:
	mypy api nova_study
