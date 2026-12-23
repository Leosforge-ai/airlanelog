# Directory of the lake that the purge targets work on, and an optional date for tests ("today" of the purge).
DATA_DIR ?= data
PURGE_TODAY ?=
PURGE = uv run --locked airlanelog purge --data-dir $(DATA_DIR) $(if $(PURGE_TODAY),--today $(PURGE_TODAY))

.PHONY: test purge purge-execute
test:
	uv run --locked pytest
	uv run --locked ruff check

# What the daily purge would delete (a dry run, changes nothing). Prints the partitions and bytes as JSON.
purge:
	$(PURGE)

# The daily purge: deletes expired Bronze and Silver position partitions (and expired day workspaces) and logs to
# $(DATA_DIR)/retention_log.jsonl. Safe to repeat. Exits non-zero if a partition had to be skipped. Nothing schedules it
# (docs/OWNER_CHECKLIST.md says how it could be).
purge-execute:
	$(PURGE) --execute
