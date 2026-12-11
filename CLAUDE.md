# CLAUDE.md

This project's agent instructions live in [AGENTS.md](AGENTS.md). Read and follow
them.

@AGENTS.md

Key reminders for this repo:

- Run the full quality gate before committing (see AGENTS.md): ruff,
  ruff-format, codespell, deptry, interrogate, mypy, ty, pytest (pytest also
  checks the version agrees across pyproject, CITATION, the README,
  `__version__` and the User-Agent), the Sphinx build and `uv lock --check`.
- Branch, open a PR, squash-merge when CI is green.
- Commit as the repository owner.
- Tests never hit a live service: stub HTTP with `responses`, serving the
  trimmed answers in `tests/fixtures`. `tests/test_live.py` is marked `live`
  and deselected by default.
- No response cache: every call asks the service. Do not add a disk cache.
- The services need no key. Never commit secrets.
- Releases bump the version in `pyproject.toml`, `CITATION.cff`,
  `src/pxweb/__init__.py`, `pxweb.client.VERSION`, the README citation and
  `uv.lock` together.
- Keep the README "Data and terms" section and `tests/fixtures/NOTICE.md` true
  for every preset.
