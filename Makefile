.PHONY: gen-api check-api check-backend check-frontend check

BACKEND_PYTHON ?= backend/.venv/bin/python

gen-api:
	PYTHONPATH=backend PYTHONDONTWRITEBYTECODE=1 $(BACKEND_PYTHON) backend/scripts/export_openapi.py
	frontend/node_modules/.bin/openapi-typescript backend/openapi.json -o frontend/src/lib/api/schema.d.ts

check-api:
	./scripts/check-api-contract.sh

check-backend:
	cd backend && .venv/bin/ruff check app tests scripts
	cd backend && .venv/bin/mypy --follow-imports=silent --ignore-missing-imports app/v2 scripts/export_openapi.py
	cd backend && .venv/bin/pytest -q

check-frontend:
	npm run lint --prefix frontend
	npm run build --prefix frontend

check: check-backend check-frontend check-api
