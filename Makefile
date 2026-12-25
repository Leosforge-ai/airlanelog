# Directory of the lake that the purge targets work on, and an optional date for tests ("today" of the purge).
DATA_DIR ?= data
PURGE_TODAY ?=
PURGE = uv run --locked airlanelog purge --data-dir $(DATA_DIR) $(if $(PURGE_TODAY),--today $(PURGE_TODAY))

.PHONY: test purge purge-execute site-test site-data site-build site-preview site-public-check site-access-check site-deploy-preview site-deploy
test: site-test
	uv run --locked pytest
	uv run --locked ruff check

# The public site (site/): its tests and type check. Installs the packages from site/package-lock.json once.
site/node_modules: site/package-lock.json
	cd site && npm ci --no-audit --no-fund
site-test: site/node_modules
	cd site && npm run typecheck && npm test

# The static data of the site, from the published releases of DATA_DIR (Gold and static files only).
SITE_DATA_DIR ?= data
# The length of the window the site shows, when the data directory holds windows of several lengths for the newest day (daily publish passes it by itself).
SITE_DAYS ?=
site-data:
	uv run --locked airlanelog site-data --data-dir $(SITE_DATA_DIR) --out site/public/data $(if $(SITE_DAYS),--days $(SITE_DAYS))

# Build and preview the site locally: `make site-preview SITE_DATA_DIR=data/candidate-2026-12-18`, then open http://127.0.0.1:4173.
# The operator details of the Impressum come from site/.env.production.local (never in git); without them the preview shows marked placeholders.
site-build: site-data site/node_modules
	cd site && VITE_ALLOW_PLACEHOLDER_OPERATOR=$${VITE_ALLOW_PLACEHOLDER_OPERATOR-1} npx vite build
site-preview: site-build
	cd site && npx vite preview --host 127.0.0.1 --port 4173 --strictPort

# What the daily purge would delete (a dry run, changes nothing). Prints the partitions and bytes as JSON.
purge:
	$(PURGE)

# The daily purge: deletes expired Bronze and Silver position partitions (and expired day workspaces) and logs to
# $(DATA_DIR)/retention_log.jsonl. Safe to repeat. Exits non-zero if a partition had to be skipped. Nothing schedules it
# (docs/OWNER_CHECKLIST.md says how it could be).
purge-execute:
	$(PURGE) --execute

# Upload the built site to Cloudflare Pages (project airlanelog). Build first for real: `make site-build SITE_DATA_DIR=... VITE_ALLOW_PLACEHOLDER_OPERATOR=`
# (set but empty: no placeholders). site-deploy is production (branch main) and then checks the public site as a visitor sees it (site-public-check);
# site-deploy-preview is a preview that only has to stay behind Cloudflare Access (site-access-check, a warning).
site-public-check:
	uv run --locked airlanelog check-public --dist site/dist
site-access-check:
	uv run --locked airlanelog check-access $(HOSTS)
site-deploy-preview:
	scripts/site_deploy.sh preview
site-deploy:
	scripts/site_deploy.sh main

# Daily operation (R5). One command each; see README.md. DAILY_DATA_DIR is the standard data directory.
DAILY_DATA_DIR ?= data/candidate-2026-12-18
.PHONY: daily-prepare daily-publish
# make daily-prepare [DAY=2026-12-24 | THROUGH=2026-12-30]: run to AWAITING_APPROVAL and write the morning summary (exit 3: archive not there yet, 4: QA failed, 5: nothing to do)
daily-prepare:
	uv run --locked airlanelog daily prepare --data-dir $(DAILY_DATA_DIR) $(if $(DAY),--day $(DAY)) $(if $(THROUGH),--through $(THROUGH))
# make daily-publish DAYS="2026-12-24 2026-12-25" REF=TICKET: approve those days with one reference and publish (deploy, then the public check)
daily-publish:
	uv run --locked airlanelog daily publish --data-dir $(DAILY_DATA_DIR) --day $(DAYS) --approval-ref $(REF)
