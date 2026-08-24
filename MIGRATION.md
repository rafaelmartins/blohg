# blohg Modernization — Investigation Report & Migration Plan

Investigation date: 2026-08-24
Investigated against: fresh Python 3.13 venv, current PyPI package versions.

## 1. Python version this was written for

This is **not a Python 2 codebase** — no `__future__` imports, no `unicode()`, no
`print` statements as statements (the two `print "Hello, World!"` hits in
`rst_parser/directives.py` are inside RST/docstring *usage examples*, not
executable code), no `xrange`/`basestring`/`has_key`. `setup.py` classifiers say
`Programming Language :: Python :: 3.6/3.7/3.8`, and `docs/install.rst` states
"blohg works on Python >= 3.6." Code uses Python-3-only syntax
(`metaclass=ABCMeta`, `abstractproperty`, etc.).

**Conclusion:** this is an aging Python 3.6–3.8 codebase, not a 2→3 port. The
work is "upgrade a mid-2010s Flask app's dependencies to 2025-era APIs," not
2to3 cleanup.

## 2. Project structure

| Module | Responsibility |
|---|---|
| `blohg/__init__.py` | App factory (`create_app`), `Blohg` controller (repo lifecycle: load/reload/config), Flask subclass wiring the custom Jinja loader |
| `blohg/script.py` | Click CLI: `freeze` (static-site generation via Frozen-Flask, with URL-rule rewriting for extensions), `initrepo`, `runserver` (dev server) |
| `blohg/vcs.py` | Abstract `Repository`/`ChangeCtx`/`FileCtx` base classes (ABCs); backend auto-discovery via `__subclasses__()` |
| `blohg/vcs_backends/hg/*` | Mercurial backend — in-process library bindings (`import mercurial`), not shelling out |
| `blohg/vcs_backends/git/*` | Git backend — pygit2/libgit2 bindings, not shelling out |
| `blohg/models.py` | `Page`/`Post`/`Blog` — turns repo files into blog content (metadata parsing, tags, archives, aliases, pagination-adjacent helpers) |
| `blohg/rst_parser/*` | Custom docutils writer/directives/roles/nodes (YouTube embeds, syntax-highlighted code blocks, OpenGraph image nodes) |
| `blohg/views.py` | Flask blueprint: home/pagination, tag pages, atom/rss feed, raw-source view, robots.txt |
| `blohg/templating.py` | Jinja2 loader that reads templates out of the VCS repo itself rather than the filesystem |
| `blohg/static.py` | Serves static/attachment files out of the repo's change-context (ETag, cache headers) |
| `blohg/ext.py` | Plugin system: a `sys.meta_path` finder/loader that imports `blohg_*` extension modules straight out of repo blobs (PEP 302-style) |
| `blohg/signals.py` | One Blinker signal (`reloaded`) |
| `bin/blohg` | Thin shim adding repo root to `sys.path`, then calls `blohg.script.cli` |
| i18n | Flask-Babel, used minimally (locale/timezone selectors + Jinja `_()` presumably in templates) |

## 3. Dependencies: maintenance status & API-gap size

Installed cleanly into a fresh Python 3.13 venv via `pip install -r requirements.txt`
(all had current prebuilt wheels, no compiler needed):

| Package | Pinned floor | Latest installed | Maintained? | API gap |
|---|---|---|---|---|
| Flask | ≥0.10.1 | 3.1.3 | active (Pallets) | **Breaking** — `flask.ctx._app_ctx_stack` and `flask.helpers.locked_cached_property` both removed |
| Jinja2 | ≥2.5.2 | 3.1.6 | active (Pallets) | Moderate — `Markup` moved to `markupsafe`; loader internals (`ChoiceLoader`, `BaseLoader`, `split_template_path`) still import fine |
| Flask-Babel | ≥0.7 | 4.0.0 | active | **Breaking** — `@babel.timezoneselector`/`@babel.localeselector` decorators removed; now constructor kwargs (`locale_selector=`, `timezone_selector=`) |
| Frozen-Flask | ≥0.7 | 1.0.2 | active (revived under its own GitHub org) | Small — imports fine, `werkzeug.routing.Rule.empty()`/`.is_leaf` (used by `script.py`'s URL remapping) still present |
| docutils | ≥0.11 | 0.23 | active | Moderate/breaking — `docutils.utils.error_reporting.ErrorString` removed; node base-class hierarchy changed enough that `class opengraph_image(Special, Invisible, Element)` now raises an MRO `TypeError` |
| Mercurial | ≥5.2 | 7.2.4 | active, but the package's own docstring says its API isn't stable | **Severe** — `mercurial.commands.init` is now a documented no-op stub; real repo creation moved elsewhere (`mercurial.initialization` per its docstring) |
| pygit2 | ≥0.24.0 (extra) | 1.20.0 | active | Moderate — `GIT_OBJ_BLOB`/`GIT_OBJ_TREE` renamed to `GIT_OBJECT_*`; `.oid` attribute renamed to `.id` (6 call sites); `GIT_SORT_*` constants unchanged |
| click | ≥2.0 | 8.4.2 | active (Pallets) | Small — CLI ran without click-specific errors |
| PyYAML | (unpinned) | 6.0.3 | active | None — already uses `yaml.SafeLoader` |
| Pygments | (unpinned) | 2.21.0 | active | None observed |
| feedgenerator | ≥1.9 | 2.2.1 | maintained (niche, low-traffic) | None — imports and used API unchanged |
| blinker | ≥1.1 | 1.9.0 | active | None |
| setuptools/`pkg_resources` | — | 84.0.0 | — | `pkg_resources` is **gone entirely** from current setuptools (not just deprecated) — both VCS backends use it to locate `repo_template` package data |

## 4. VCS backend risk assessment

Both backends use real library bindings, not subprocess/shell-out — good news
for correctness, bad news for API stability:

- **Mercurial** (`vcs_backends/hg/`): imports `mercurial.{commands,error,hg,ui,encoding}`
  directly. The package's own module docstring warns: *"Mercurial API isn't
  stable... needs to be well tested against new releases."* Confirmed in
  testing: `commands.init(ui, path)` used to create a repo; it's now a no-op,
  and the real init path has moved. This is an internal, undocumented API that
  Mercurial explicitly does not promise to keep stable. Also found a
  **pre-existing bug** unrelated to version drift: `except error as err` in
  `hg/__init__.py` catches the `mercurial.error` *module* object, not an
  exception class — always was broken, unrelated to Python/Mercurial version.
- **Git** (`vcs_backends/git/`): uses `pygit2` (libgit2 bindings). Breaking
  changes are small and mechanical: renamed top-level constants and one
  attribute rename (`.oid`→`.id`). `docs/install.rst` even already warns
  "libgit2 is experimental and breaks the ABI every minor release," and the
  code already contains one defensive shim (`filectx.py`'s `try/except
  AttributeError` around `patch.delta.new_file.path` vs `patch.new_file_path`)
  showing this has bitten the project before.

**Verdict:** Git/pygit2 is a bounded, mechanical fix. Mercurial is open-ended —
its internal API has been substantially restructured since the 5.2 floor, and
there's no stability contract going forward.

## 5. Actual run log (fresh Python 3.13 venv)

Chased the import/runtime chain one error at a time (stubbing just enough to
see the *next* failure — nothing fixed for real):

1. `ImportError: cannot import name '_app_ctx_stack' from 'flask.ctx'`
2. `ImportError: cannot import name 'locked_cached_property' from 'flask.helpers'`
   (used as `@locked_cached_property` in 7 files, ~40+ call sites — the app's
   primary caching decorator)
3. `ImportError: cannot import name 'Markup' from 'jinja2'` (`blohg/models.py`)
4. `ModuleNotFoundError: No module named 'docutils.utils.error_reporting'`
   (`rst_parser/directives.py`)
5. `TypeError: Cannot create a consistent method resolution order (MRO) for
   bases Special, Invisible, Element` (`rst_parser/nodes.py` — the
   OpenGraph-image docutils node)
6. `ModuleNotFoundError: No module named 'pkg_resources'` (both VCS backends'
   `create_repo`)
7. `ImportError: cannot import name 'GIT_OBJ_BLOB' from 'pygit2'`
8. Packaging (separate from runtime): `pip install -e .` fails outright —
   `packaging.version.InvalidVersion: Invalid version: '0.13+'`. Modern
   setuptools enforces PEP 440 version strings; blohg's git-derived dev
   version format (`0.13+/<hash>`) is no longer buildable at all.
9. Once import-clean, running `blohg freeze` against a real (freshly-created)
   git test repo hit runtime errors past import time:
   - `AttributeError: 'Babel' object has no attribute 'timezoneselector'`
   - `AttributeError: '_pygit2.Commit' object has no attribute 'oid'. Did you
     mean: 'id'?`
10. `blohg initrepo --hg` reached the Mercurial `commands.init` no-op bug
    described above, then hit the `except error` pre-existing bug.

None of this required a C compiler — both `Mercurial` and `pygit2` had
prebuilt wheels for Python 3.13.

## 6. Decisions (resolved)

- **VCS backends:** Drop Mercurial, go Git-only. Delete `blohg/vcs_backends/hg`
  and its tests. Smallest, most durable migration — avoids chasing an
  unstable internal API on future Mercurial releases too.
- **Python floor:** 3.10+.
- **Versioning:** Static version string in `pyproject.toml`, bumped manually
  per release (no build-time git dependency).

## 7. Design decisions worked out ahead of Phase 2

Two of the Phase 2/4 API swaps looked mechanical but had real semantics worth
checking before touching code. Both were traced against the actual installed
libraries rather than assumed.

### `_app_ctx_stack` in `ext.py` / `__init__.py`

Both call sites only ever used `_app_ctx_stack.top` (the current `AppContext`
object) as a scratch bucket: `ext.py::_register_extension` stashes each
`BlohgExtension` instance into a list hung off it; `__init__.py::load_extensions`
reads that list back after `__import__`-ing the configured `blohg_<name>`
extension modules, inside the same `with app.app_context():` block.

Verified against Flask 3.1.3: `flask.g` (`AppContextGlobals`) is the public,
purpose-built replacement — a fresh `g` per `app.app_context()` activation,
with the exact same isolation property the old code relied on (confirmed: a
new context does not see the previous block's `extension_registry`).

```python
# ext.py
from flask import g, has_app_context

def _register_extension(self):
    if not has_app_context():
        raise RuntimeError('Failed to initialize extension registry.')
    if not hasattr(g, 'extension_registry'):
        g.extension_registry = []
    g.extension_registry.append(self)
```

```python
# __init__.py
from flask import g

def load_extensions(self):
    if self.embedded_extensions:
        ExtensionImporter.new(self.changectx, self.app.config['EXTENSIONS_DIR'])
    with self.app.app_context():
        for ext in self.app.config['EXTENSIONS']:
            __import__('blohg_%s' % ext)
        if hasattr(g, 'extension_registry'):
            for ext in g.extension_registry:
                ext._load_extension(self.app)
```

`BlohgExtension.g` (the per-extension namespace property) needs **no change**
— it already stores its state as an attribute on `current_app` itself, never
touched `_app_ctx_stack`, and `Flask.app_ctx_globals_class` still exists and
behaves identically in 3.1.3 (verified).

**Plugin-loading contract is unaffected.** Third-party `blohg_<name>.py`
extensions only ever interact with `BlohgExtension(__name__)`,
`@ext.setup_extension`, and `ext.g` — none of which change. This is internal
plumbing only; fold into Phase 2 as originally planned, not a separate phase.

### `locked_cached_property` — what the lock actually protects

Traced to its real source, `flask/helpers.py` (not werkzeug — werkzeug 0.16
never had this class). The `RLock` is created **once per descriptor, shared
across every instance of the class** (not per-object), guarding the
check-compute-store sequence of the lazy value.

**It does not protect reload vs. read.** `Blohg.reload()` reassigns
`self.changectx`/`self.content` on every request with zero locking anywhere
around it — that race exists in the current code today, unrelated to this
decorator, and out of scope for the decorator swap.

**What it plausibly protects, and why that protection was already partial:**
the singleton `Blohg.content` → `Blog` → many `Page`/`Post`/`FileCtx` objects
are shared across request threads (`runserver --threaded` is supported), and
several cached properties in the git backend touch a shared `pygit2.Repository`
handle. But `FileCtx.__init__` (`vcs_backends/git/filectx.py`) touches that
same handle on *every construction*, completely unlocked — so the original
lock never provided full coverage of concurrent pygit2 access to begin with.

Verified directly (Python 3.13 stdlib source): `functools.cached_property`
has **no locking at all** — confirmed empty of any `Lock`/`RLock` import.

Also verified from CPython's own source history (fetched `Lib/functools.py`
at tags `v3.11.9` and `v3.12.0` directly): 3.11.9's `cached_property` had
`self.lock = RLock()` created once in `__init__` — i.e. one lock **per
descriptor, shared across every instance of the class**, the exact same
coarse-locking shape as blohg's `locked_cached_property`. 3.12.0 removed it
entirely. The removal is [CPython PR #101890](https://github.com/python/cpython/pull/101890)
(merged 2023-02-23, shipped in 3.12), whose own rationale mirrors this
analysis almost exactly: the lock "locked across all instances of the class,
leading to high lock contention," was undocumented behavior, and removing it
was judged an acceptable trade-off "since cached properties are typically
idempotent." That's CPython's own core team independently reaching the same
conclusion this migration reaches for blohg's decorator.

**Risk categorization:**
- Dict corruption from the race: none — CPython dict item-assignment is
  atomic under the GIL, and the wrapped functions are deterministic, so
  worst case is redundant computation, not a wrong result.
- Crash/UB from two OS threads touching one libgit2 handle concurrently: the
  one real risk category, and neither the old lock nor a plain swap resolves
  it, since `FileCtx.__init__` already does this unlocked today.

**Decisions:**
- Pure-Python properties (`Page`/`Post`/`Blog` metadata — title, slug, tags,
  aliases, dates parsed from already-fetched strings) → plain
  `functools.cached_property`. No VCS handle touched, no added risk.
- Git-backend properties that touch the shared pygit2 handle
  (`ChangeCtxDefault.files`/`revision_id`, `FileCtx.__init__`,
  `_first_changeset`, `_last_changeset`) → give each concurrently-active
  **thread** its own `pygit2.Repository` handle instead of sharing one off
  the `Blohg` singleton. Sidesteps the concurrent-access question entirely
  rather than reproducing the old decorator's partial, inconsistent locking.

  **Correction after closer look:** the original phrasing here ("open a
  fresh handle per request") conflated two different things and was
  imprecise about scope. Re-checking the actual code: `FileCtx` never opens
  its own handle — `ChangeCtxDefault.__init__` opens exactly **one**
  `pygit2.Repository` and passes it down to every `FileCtx` it constructs
  (`FileCtx(self._repo, self._ctx, path)`). So the real exposure isn't
  "too many handle opens" — it's `Blohg.changectx`/`Blohg.content` being a
  **singleton shared across every concurrently-running request thread** in
  `runserver --threaded`, meaning all threads funnel through the same one
  `Repository` handle at once. The correct fix is **thread-local caching of
  the `ChangeCtx` (and thus its handle)** on `Blohg`, not opening a new
  handle at every single VCS touch — each thread opens its own handle once
  and reuses it across all its own requests until that thread's copy
  actually needs a reload.

  **Cost check for the `freeze` workload, benchmarked, not assumed:**
  `pygit2.Repository(path)` open costs **~48 microseconds**, measured flat
  regardless of repo size (identical timing on a 1-commit repo and a
  synthetic 150-commit/150-file repo — libgit2's open path is mostly config
  discovery, not an object-database scan, so history size doesn't move
  this). `blohg freeze` runs Frozen-Flask's URL-generator loop
  **synchronously in a single thread** — there is never more than one
  thread active during a freeze run. Thread-local caching degenerates,
  under single-threaded execution, to exactly today's behavior: one handle,
  opened once, reused for the entire run. **Freeze pays zero extra cost.**
  The 48 µs figure only matters at all for `runserver --threaded`, where
  it's paid once per thread's lifetime (or once per reload cycle), and is
  negligible next to normal per-request overhead (network I/O, WSGI
  dispatch, template rendering — all single-to-double-digit milliseconds).
  For reference, a full single-threaded pass reading tree/blob data for 150
  files through one reused handle took ~11.5 ms total — handle-open cost is
  a rounding error against real VCS read work, let alone the RST-parsing
  and Jinja-rendering cost that dominates an actual freeze run.

  This changes the Git backend's object lifecycle in one specific way:
  `Blohg.changectx`/`Blohg.content` move from "one shared instance on the
  app singleton" to "cached per-thread on the app singleton" — worth keeping
  in mind while implementing Phase 4, but not a performance concern for
  `freeze`.

### `opengraph_image` MRO conflict (`rst_parser/nodes.py`)

Root cause, confirmed by inspecting `docutils.nodes` directly at both ends:

- **docutils 0.11** (blohg's pinned floor): `Special` and `Invisible` were
  independent, unrelated mixins —
  `class Special(Body): ...` and `class Invisible(PreBibliographic): ...`.
  Listing both as sibling bases in `class opengraph_image(Special, Invisible,
  Element)` linearized without conflict.
- **docutils 0.23** (current): `Invisible` was redefined as a *specialization*
  of `Special` — `class Invisible(Special, PreBibliographic): ...`. Now
  `opengraph_image`'s explicit base order (`Special` before `Invisible`,
  where `Invisible` itself derives from `Special`) violates C3 linearization,
  producing the `TypeError` seen in testing.

This isn't blohg-specific breakage to work around — it's docutils' own
node-category hierarchy changing shape. Confirmed by grepping docutils'
*own* node definitions in 0.23 (`nodes.py`): every built-in node that
combines "special + invisible + element" semantics writes it as
`(Invisible, Element)` and never lists `Special` alongside `Invisible`,
because `Invisible` already carries that lineage. Example, `pending`:

```python
class pending(Invisible, Element):
    ...
```

**Fix**, verified to resolve cleanly and preserve identical semantics:

```python
# blohg/rst_parser/nodes.py
from docutils.nodes import General, Element, Invisible

class iframe_flash_video(General, Element):
    pass

class opengraph_image(Invisible, Element):
    pass
```

Verified in a live interpreter against docutils 0.23: `opengraph_image.__mro__`
resolves cleanly, and instances still satisfy `isinstance(node, Special)`,
`isinstance(node, Invisible)`, and `isinstance(node, Element)` all at once —
dropping the explicit `Special` base loses no categorization, since
`Invisible` now carries it transitively. `Special` import can be dropped from
`nodes.py` entirely (no longer referenced). No other code in blohg touches
these node classes directly other than construction and the `isinstance`-free
`visit_opengraph_image`/`depart_opengraph_image` dispatch in
`rst_parser/writer.py`, so this is a self-contained, drop-in fix.

## 8. Migration plan

**Phase 1 — Packaging modernization**
- Replace `setup.py` with `pyproject.toml`, static version string.
- Replace `pkg_resources.resource_filename/resource_listdir` with
  `importlib.resources` for `repo_template` package data.

**Phase 2 — Flask/Jinja2/Babel API catch-up** (mechanical, low-risk,
high-value — unblocks everything downstream)
- `_app_ctx_stack` → current Flask app-context APIs (affects the
  extension-registry mechanism in `ext.py` — needs a small redesign, not just
  a rename, since Flask 2.x removed direct stack introspection).
- `locked_cached_property` → `functools.cached_property` (thread-locking
  semantics need a second look — the original used Werkzeug's *locked*
  variant deliberately).
- `jinja2.Markup` → `markupsafe.Markup`.
- Flask-Babel selector decorators → constructor kwargs.

**Phase 3 — docutils fixes**
- Drop `ErrorString` import, use `str(err)` directly.
- Fix the `opengraph_image` node's base-class MRO (root cause and concrete
  fix below).

**Phase 4 — Git backend rework**
- Delete the Mercurial backend and its tests.
- Rename `GIT_OBJ_*` → `GIT_OBJECT_*` (or move to `pygit2.enums`), `.oid` →
  `.id` (6 sites).

**Phase 5 — Testing**
- `blohg/tests/` already covers most modules (models, views, templating, ext,
  vcs, git vcs_backend) — get it running under the new stack rather than
  writing from scratch. Expect the test doubles in `tests/vcs_backends/git/`
  to need the same API updates as production code.
- Exercise `freeze`, `runserver`, and `initrepo` end-to-end against a real
  git repo, not just imports.

**Phase 6 — Cleanup**
- Console-script entry point instead of the `bin/blohg` path-hacking shim.
- Sweep the docstring `print "..."` examples to `print(...)` for cosmetic
  correctness (not functional, but they're user-facing documentation shown
  via the `Code`/`SourceCode` RST directives).
