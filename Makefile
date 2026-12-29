PYTHON ?= python3
REFERENCE_FLAGS ?=
VENV := .venv
PY := $(CURDIR)/$(VENV)/bin/python

export PYTHONPATH := $(CURDIR)/backend

.PHONY: setup demo reset test test-offline reference screenshots

setup:
	@$(PYTHON) -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else "Python 3.11-3.13 is required")'
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q -r backend/requirements.lock
	cd frontend && npm ci --no-audit --no-fund && npm run build
	cd tests/e2e && npm ci --no-audit --no-fund
	@if [ -z "$$PLAYWRIGHT_BROWSERS_PATH" ]; then cd tests/e2e && npx playwright install chromium; fi
	mkdir -p data/runtime
	$(MAKE) reference
	$(MAKE) reset
	@echo "Setup complete. Run: make demo"

reference:
	cd backend && $(PY) -m scripts.reference $(REFERENCE_FLAGS)

demo:
	@cd backend && $(PY) -m scripts.demo

reset:
	cd backend && $(PY) -m scripts.reset $(if $(NEW_KEY),--new-key)

test:
	cd backend && $(PY) -m pytest -q
	cd frontend && npm run build && npm test
	cd tests/e2e && npx playwright test

# Linux only: runs the browser tests in a network namespace that has nothing but loopback.
test-offline:
	cd frontend && npm run build
	unshare $$([ $$(id -u) = 0 ] && echo -n || echo -r) -n sh -c '$(PY) backend/scripts/loopback_up.py && if curl -s -m 3 https://pypi.org >/dev/null; then echo "Network is NOT isolated"; exit 1; fi && echo "OS network isolation confirmed" && cd tests/e2e && LIFEGRAPH_OS_OFFLINE=1 npx playwright test'

# Recapture the README images (needs Pillow for the tour GIF).
screenshots:
	cd frontend && npm run build
	cd tests/e2e && CAPTURE=1 npx playwright test --trace off
	@$(PY) -c "import PIL" 2>/dev/null || $(PY) -m pip install -q pillow
	$(PY) backend/scripts/make_tour.py
