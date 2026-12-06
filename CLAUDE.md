# CLAUDE.md

Taiwan stock trend monitor: Python data pipeline (`src/twtm`), SQLite database
(`data/twtm.db`), and a static website (`web/` source, `site/` generated) deployed to
Cloudflare Pages for the owner's private use.

- The owner speaks Traditional Chinese; reply in Traditional Chinese.
- **Setting up on the owner's Windows PC?** Follow `docs/claude-local-setup.md` step by step.
- Main CLI: `twtm` (see `src/twtm/cli.py`). Daily/manual update: `twtm daily`, or
  `scripts/update.bat` (update + deploy).
- Tests: `python -m pytest -q`. They are offline (recorded fixtures); keep them passing.
- Never commit `data/` or `site/`. Never write the owner's holdings into the repository.
- Research is pre-registered and versioned (`src/twtm/signals/*.toml`, `reports/`, and
  `docs/mvp-spec-v1.2.md`): don't change frozen configs or existing reports; new rules get a
  new version and are written down before results are seen.
- External sources rate-limit; TWSE returns HTTP 307 when it blocks. Jobs are resumable —
  wait and rerun rather than lowering delays.
