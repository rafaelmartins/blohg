# AGENTS.md

Guidance for AI agents working in this repository.

## What this is

blohg is a Git-based blogging engine (Flask WSGI app). Blog content
(reStructuredText posts/pages), Jinja2 templates, static files, and even
Python extensions all live **inside a Git repository**, not on the app's
filesystem. The app reads everything through pygit2 "change contexts" at
request time. There is no database and no admin UI.

Recently modernized to Python >= 3.10 (see `MIGRATION.md` for the full
investigation report and rationale behind non-obvious fixes).

## Commands

```bash
pip install -e .            # install (requirements.txt is just "-e .")
python3 -m unittest blohg.tests   # run full test suite (unittest, no pytest config)
blohg initrepo --repo-path my_blog   # scaffold a new content repo
blohg runserver --repo-path my_blog  # dev server (reads working dir by default)
blohg freeze --repo-path my_blog     # generate static site into my_blog/build/
cd docs && make html        # build Sphinx docs
```

Note: `.travis.yml` is stale (references `./setup.py test` and Python 3.6-3.8;
`setup.py` no longer exists). The working test invocation is
`python3 -m unittest blohg.tests` from the repo root.

## Architecture

Request flow: `create_app()` (`blohg/__init__.py`) builds a Flask app with a
custom `Blohg` object attached as `app.blohg`. A `before_request` hook calls
`app.blohg.reload()`, which checks if the repo changed
(`changectx.needs_reload()`) and, if so, rebuilds the change context, re-reads
`config.yaml` from the repo into `app.config`, and re-parses all content into
a `Blog` model. Everything downstream (views, templates, static files,
extensions) reads from `current_app.blohg.changectx` / `.content`.

Key modules:

| Module | Role |
|---|---|
| `blohg/__init__.py` | `create_app` factory, `Blohg` controller (repo lifecycle, config loading, extension loading), custom `Flask` subclass |
| `blohg/vcs.py` | ABCs: `Repository`, `ChangeCtx`, `FileCtx`. Backends auto-discovered via `__subclasses__()` after importing every dir in `vcs_backends/` |
| `blohg/vcs_backends/git/` | Only remaining backend (Mercurial was removed). pygit2 bindings. Two change contexts: `ChangeCtxDefault` (tip of `master` branch) and `ChangeCtxWorkingDir` (working tree, incl. untracked files) |
| `blohg/models.py` | `Page`/`Post`/`Blog`: parse RST metadata (`.. key: value` lines), tags, dates from filectx |
| `blohg/rst_parser/` | Custom docutils writer + directives/roles (youtube, vimeo, sourcecode, math, attachment_image/figure, subpages, include). Registered globally at import time |
| `blohg/templating.py` | `BlohgLoader`: Jinja2 loader reading templates from the repo via changectx |
| `blohg/static.py` | `BlohgStaticFile`: serves `/static/` and `/attachments/` from repo blobs with ETag |
| `blohg/ext.py` | Extension system: `ExtensionImporter` is a `sys.meta_path` finder that imports `blohg_*` modules **from repo blobs** (see gotchas) |
| `blohg/script.py` | Click CLI (`freeze`, `initrepo`, `runserver`) |
| `blohg/repo_template/` | Template content repo copied by `initrepo` (accessed via `importlib.resources`) |

## Gotchas (read before editing)

- **Thread-local changectx**: `Blohg.changectx` and `Blohg.content` are
  `threading.local()` properties because pygit2 repo handles aren't safe to
  share across threads (`blohg/__init__.py:50`). Don't "simplify" this to a
  plain attribute; the Dockerfile runs gunicorn with `--worker-class gthread
  --threads 4`.
- **`:repo:` pseudo-paths**: repo-sourced modules/templates use the
  `:repo:<path>` placeholder as their filename/root_path. `ext.py` and
  `templating.py` string-match on `':repo:'` to decide whether to load from
  the repo or the filesystem. Preserve this convention.
- **`master` branch is hardcoded**: `ChangeCtxDefault` looks up
  `refs/heads/master`. Repos without a `master` branch raise
  `RuntimeError('Branch "master" not found!')`.
- **`RUNNING_FROM_CLI` env var**: when set (by `runserver`), `_load_config`
  strips `GOOGLE_ANALYTICS` from repo config and forces `DISQUS_DEVELOPER`.
- **Extension import protocol**: repo extensions must be named `blohg_*` and
  are exec'd from repo blobs via a meta-path finder installed by
  `ExtensionImporter.new()`. Extensions register themselves by instantiating
  `BlohgExtension` at import time, which appends to `g.extension_registry`
  (requires an app context). `create_app(..., embedded_extensions=True)`
  enables this; CLI commands enable it unless
  `--disable-embedded-extensions`.
- **Backend discovery is import-side-effect based**: adding a new VCS backend
  means creating `vcs_backends/<name>/` with a `Repository` subclass;
  `vcs.py:_get_backends` imports every subdirectory and collects
  `__subclasses__()`. Import failures are silently swallowed.
- **`abstractproperty` usage**: `vcs.py` uses the deprecated
  `abc.abstractproperty`. It still works but don't copy it into new code; use
  `@property` + `@abstractmethod`.
- **Repo config overrides app config**: `_load_config()` does
  `app.config.update(yaml_from_repo)`, so `config.yaml` in the content repo
  wins over `create_app` defaults. Config keys are UPPERCASE
  (`TITLE`, `POSTS_PER_PAGE`, `TRANSLATE`, ...).
- **RST directives are registered globally** at `blohg/rst_parser/__init__.py`
  import time via `register_directive`/`register_local_role`. Importing the
  package mutates global docutils state.
- **`freeze` rewrites URL rules**: `script.py:freeze` mutates
  `app.url_map` via `remap_rules`, flipping non-leaf rules to leaf rules with
  file extensions (`.html`/`.txt`/`.atom`) so Frozen-Flask produces files.
  Endpoints not in the `mapping` dict pass through unchanged.

## Testing

- Framework: stdlib `unittest`. Test package: `blohg/tests/`, mirroring the
  source layout (`tests/models.py` tests `models.py`, etc.).
- `blohg/tests/__init__.py` builds an explicit `suite()`; running
  `python3 -m unittest blohg.tests` uses it. New test classes must be
  imported and added to `suite()` there, or use
  `python3 -m unittest discover blohg.tests` (file names don't follow the
  `test_*.py` pattern, so discovery needs `-p '*.py'`).
- Tests create real Git repos in `mkdtemp()` dirs via pygit2 and clean up in
  `tearDown`. Some tests reference a removed Mercurial backend
  (`blohg/tests/app.py` imports `blohg.vcs_backends.hg`); those are stale.

## Style conventions

- Every module starts with `# -*- coding: utf-8 -*-` and an RST-style
  docstring header (`blohg.module` underlined with `~`), with
  `:copyright:`/`:license:` lines. Match this when adding modules.
- Python >= 3.10. `functools.cached_property` is used heavily for lazy
  attributes (it replaced Flask's removed `locked_cached_property`).
- Continuation lines use backslash + hanging indent aligned after the opening
  paren (legacy style); match surrounding code rather than reformatting.
- No formatter/linter is configured; there is no pre-commit, tox, or CI
  lint step. Keep diffs minimal and stylistically consistent.

## Deployment artifacts

- `Dockerfile`: multi-stage, python:3.13-slim, gunicorn serving
  `docker/wsgi.py`, content repo mounted read-only at `/repo`
  (`REPO_PATH` env var).
- `share/blohg.wsgi`: installed as data file to `share/blohg` for classic
  mod_wsgi deployments.
- `.github/workflows/docker-publish.yml` + `scripts/docker-publish.sh`:
  Docker image publishing pipeline.
