.PHONY: format lint check

# Path to virtual environment binaries
VENV_BIN = .venv/bin

format:
	$(VENV_BIN)/isort .
	$(VENV_BIN)/black .

lint:
	$(VENV_BIN)/ruff check .

check: format lint

run:
	$(VENV_BIN)/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
