.PHONY: test
test:
	uv run --locked pytest
	uv run --locked ruff check
