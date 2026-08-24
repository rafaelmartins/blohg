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

  **Consequence for the git-backend cached properties themselves**
  (`ChangeCtxDefault.files`/`revision_id`, `FileCtx.__init__`,
  `_first_changeset`, `_last_changeset`, in `vcs_backends/git/changectx.py`
  and `filectx.py`): once `Blohg.changectx`/`.content` are thread-local
  (implemented in Phase 2), these can take the plain mechanical
  `functools.cached_property` swap with no locking of their own, and this
  isn't "the concern was handled one level up so it's someone else's
  problem" — it's that **the race precondition stops existing at all**.
  The entire object graph reachable from a thread's `ChangeCtx` — every
  `Page`/`Post`/`FileCtx` built from it, and the underlying pygit2
  `Repository`/`Commit`/`Tree` handles they hold — is constructed and
  touched exclusively by the one thread that created it, for its whole
  lifetime. No other thread ever holds a reference to it: `changectx`/
  `content` are the only way to reach that graph, and both are thread-local
  getters, so there is no handoff mechanism anywhere in the code by which a
  second thread could observe it. Concurrent access isn't merely unlikely
  here, it's structurally impossible.

  `Blohg.repo` (the top-level `GitRepository` wrapper) is the one exception
  worth being precise about: it is *not* thread-local, it's a single
  `@cached_property`-cached instance shared across every thread. That's
  still safe, but for a narrower, different reason than the above:
  `GitRepository.__init__` never opens a pygit2 handle (it's just
  `self.path = path`), and `get_changectx()` opens a **fresh** handle on
  every call rather than caching one on `self` — so concurrent calls to
  `.get_changectx()` from multiple threads are independent and side-effect-
  free on shared state, and each result is immediately handed off into the
  calling thread's own thread-local slot before anything else touches it.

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

## 8. `ExtensionImporter`: PEP 302 → PEP 451 port (out-of-band fix, ahead of Phase 5)

The Phase 4 test-suite pass surfaced a silent functional break: blohg's
"load extensions from repo content" feature (`blohg.ext.ExtensionImporter`,
a `sys.meta_path` finder+loader) was built entirely on PEP 302's
`find_module()`/`load_module()`, and Python's import system no longer calls
those methods at all on current interpreters — so extension loading was
silently dead, not just deprecated. This got its own focused pass, separate
from the Phase 5 test-suite cleanup, since it's a functional break rather
than a visible test failure.

**When this actually broke, confirmed from primary sources (CPython's own
"What's New" pages for 3.10 and 3.12), not memory:**
- **3.10**: the import system's *fallback* to `find_module()`/`load_module()`
  (used when a finder lacks `find_spec()`) starts emitting
  `ImportWarning`/`DeprecationWarning` — but the fallback **still works**.
  The per-finder implementations are explicitly documented as "slated for
  removal in Python 3.12."
- **3.12**: that's where the removal actually lands. Consistent with what
  was verified empirically in the Phase 4 investigation (a minimal
  reproducer finder using only `find_module`/`load_module`, and
  `find_module` was never called at all on Python 3.13).
- **Conclusion**: on 3.10/3.11, `ExtensionImporter` still worked — noisily
  deprecated under the hood, silently so because `ImportWarning` and
  `DeprecationWarning` are both in Python's default-ignored categories. On
  3.12+ it's completely dead, also silently (plain `ModuleNotFoundError`,
  nothing pointing at the real cause). Given the 3.10+ floor has no upper
  bound, and this environment tests against 3.13, this was live breakage
  today, not a future risk.
- **Caveat on rigor**: only Python 3.13/3.14 are available in this
  environment (confirmed back in the original investigation) — the
  "3.10/3.11 still worked" half rests on CPython's documented behavior,
  not a local execution I could directly confirm here.

**The port** (`blohg/ext.py`): replaced `find_module(fullname, path=None)` +
`load_module(fullname)` with `find_spec(fullname, path, target=None)` +
`create_module(spec)` + `exec_module(module)` — the current, non-deprecated
PEP 451 protocol. Deliberately not a compatibility shim that re-adds
`find_module` support (that would just re-adopt the removed interface).

All the VCS-agnostic helper methods (`module_file`, `get_fctx`,
`is_package`, `get_code`, `get_source`, `get_filename`) are **unchanged** —
only the two import-protocol methods needed to change. `find_spec` now
returns `importlib.util.spec_from_loader(fullname, self,
is_package=self.is_package(fullname))`; `create_module` returns `None`
(use default module creation — required to be present at all once
`exec_module` exists, confirmed by testing, not assumed: Python's
`module_from_spec` explicitly raises `ImportError` if a loader defines
`exec_module` without `create_module`); `exec_module` just runs
`exec(self.get_code(module.__name__), module.__dict__)`.

Verified in an isolated prototype before touching the real file that
`spec_from_loader` automatically derives `__file__`, `__package__`, and
`__path__` (for packages) correctly from `get_filename`/`is_package` alone
— matching the old code's manually-computed values exactly, with nothing
left to set by hand.

**Validation:**
- The existing mock-based `ExtensionImporterTestCase` (4 tests, unchanged
  in intent) now passes 4/4 — `test_import_module`/`test_import_package`
  went from `ModuleNotFoundError` to passing.
- `test_import_broken_extension` needed a one-line fix — not a new finding,
  a direct and necessary consequence of the port itself. Confirmed
  directly: a module whose `exec_module()` raises is now automatically
  removed from `sys.modules` by the import system (PEP 451's documented,
  deliberate improvement over PEP 302, which left a half-initialized
  module lying around). The test's `del sys.modules['blohg_baz']` cleanup
  assumed the old behavior and raised `KeyError`; changed to
  `assertNotIn('blohg_baz', sys.modules)`.
- **Real end-to-end validation, not just the mock-based unit tests**: built
  a real git test repo via `initrepo --git`, added a genuine
  `ext/blohg_test_ext.py` constructing a real `BlohgExtension` with a real
  `setup_extension` callback, set `EXTENSIONS: [test_ext]` in the repo's
  `config.yaml`, committed via pygit2's API, then called `create_app(...,
  embedded_extensions=True)` for real. Confirmed: `blohg_test_ext` actually
  lands in `sys.modules`, and the callback actually fired — set
  observable config values that were read back and asserted, not just "no
  exception was raised."
- Re-ran the full per-file suite: **46 passed, 6 failed, 4 collection
  errors** (up from 43/9/4) — exactly the 3 `ExtensionImporterTestCase`
  fixes landed, nothing else moved. The remaining 6 failures are precisely
  the two findings explicitly deferred to Phase 5 (Blueprint.register ×3,
  get_root_path mock ×2) plus the Pygments class-name test (×1) —
  untouched, as instructed.

**Scope, answering the question directly**: contained to two files.
`blohg/ext.py` (the actual port; also dropped the now-unused `import
types`, and fixed one stale "Mercurial repository" docstring reference
while already touching that exact docstring block for the PEP
302→451 note) and `blohg/tests/ext.py` (one line, the `sys.modules`
cleanup assertion — a direct consequence of the port, not a separate
concern). Confirmed via a full-repo grep that nothing else references
`find_module`/`load_module` at all. `ExtensionImporter.new()` (the
`sys.meta_path` installation classmethod) and `Blohg.load_extensions()`
needed **no changes** — both work through the generic `sys.meta_path`/
`__import__()` machinery, which dispatches to whichever protocol a finder
implements transparently. `BlohgExtension`/`_register_extension`/
`g.extension_registry` (Phase 2's work) is entirely orthogonal — confirmed
by the end-to-end test succeeding, since that mechanism only interacts
with the loader by virtue of extension *code* constructing a
`BlohgExtension` at its own module-exec time, which doesn't care which
import protocol got it there.

## 9. Migration plan

**Phase 1 — Packaging modernization — DONE**
- Replaced `setup.py` with `pyproject.toml`, static version string (`0.13`,
  matches the pre-existing dev-version number minus the invalid `+` suffix).
  All setup.py metadata preserved (name, description, license, author, URL,
  dependencies, `git`/`test` extras). Added `requires-python = ">=3.10"` and
  refreshed the Python classifiers to match the already-resolved §6 Python
  floor decision (setup.py's were stale at 3.6–3.8) — flagged as a
  deliberate addition beyond pure preservation, not scope creep.
  `blohg/version.py` simplified to a static string; dropped the
  subprocess/git-hash-appending logic that produced the invalid
  `0.13+/<hash>` version string in the first place.
- `requirements.txt`/`requirements_git.txt` consolidated to `-e .` / `-e
  .[git]` — `pyproject.toml` is now the single source of truth for
  dependency floors, so there's no second copy of the floor list to drift
  out of sync.
- Replaced `pkg_resources.resource_filename/resource_listdir` with
  `importlib.resources` in the Git backend only (`blohg/vcs_backends/git/__init__.py`),
  per scope — Mercurial backend's usage left untouched, since that backend
  is deleted whole in Phase 4. Used `files()` + per-entry `as_file()`
  (recursing directories manually) rather than `as_file()` on the directory
  directly, because directory support for `as_file()` was only added in
  Python 3.12 — confirmed via the CPython docs changelog — and blohg's
  floor is 3.10.

  **Validated, not just imported:** a standalone script (bypassing the
  still-broken `blohg/__init__.py` via a `sys.modules` stand-in module —
  Phase 2 territory, not touched here) exercised the new
  `files()`/`as_file()` code against the real `repo_template` directory:
  enumerated all 10 files across 3 nested directories, read text
  (`config.yaml`) and binary (`mercurial.png`, verified PNG magic bytes)
  content correctly, and ran the literal `_copy_resource_tree` function
  from the edited file (extracted via `sed`, not retyped) through a full
  copy into a fresh temp directory — all 10 files landed byte-for-byte
  identical (`filecmp.cmp(..., shallow=False)`).

  **Validated `pip install -e .`** in a fresh Python 3.13 venv: succeeds,
  no `InvalidVersion` error, `pip show blohg` reports the preserved
  metadata correctly (name, description, license, author, dependencies).

  **Validated no scope leakage:** `python -c "import blohg"` in that same
  fresh venv still fails at the exact same first Phase-2 blocker documented
  in §5 item 1 (`ImportError: cannot import name '_app_ctx_stack' from
  'flask.ctx'`) — confirming Phase 1 didn't accidentally fix or break
  anything downstream.

**Phase 2 — Flask/Jinja2/Babel API catch-up — DONE**
- `_app_ctx_stack` → `flask.g` exactly per the §7 design, in `ext.py`
  (`BlohgExtension._register_extension`) and `__init__.py`
  (`load_extensions`).
- `locked_cached_property` → `functools.cached_property` for all pure-Python
  properties: `blohg/models.py` (26 sites), `blohg/ext.py`
  (`BlohgBlueprint.jinja_loader`), `blohg/__init__.py` (`Flask.jinja_loader`,
  `Blohg.repo`), and the git backend's `changectx.py`/`filectx.py` (14 sites
  combined) — none of these open/hold their own pygit2 handle beyond what's
  handled below.
- The one properties swap that wasn't a mechanical rename: `Blohg.changectx`
  and `Blohg.content` (`blohg/__init__.py`) — previously plain instance
  attributes reassigned in `reload()` — became `threading.local()`-backed
  properties, implementing the corrected §7 design (thread-local `ChangeCtx`
  caching, not a fresh handle per call). External call sites
  (`templating.py`, `static.py`, `views.py`, `ext.py`, `script.py`) needed
  **no changes** — they all read `app.blohg.changectx`/`.content` as plain
  attributes, and the property interface preserves that exactly while
  routing storage through `self._local`.
- `jinja2.Markup` → `markupsafe.Markup` (`blohg/models.py`).
- Flask-Babel `@babel.timezoneselector`/`@babel.localeselector` decorators →
  `Babel(app, locale_selector=get_locale, timezone_selector=get_timezone)`
  constructor kwargs (`blohg/__init__.py::create_app`).

  **Validated, not just imported:**
  - `import blohg` in a fresh venv now fails at exactly item 4 of the §5
    chain (`ModuleNotFoundError: No module named
    'docutils.utils.error_reporting'`) — confirmed Phase 2 didn't cross into
    Phase 3's territory.
  - Extension-registry isolation: a standalone test opened two separate
    `app.app_context()` blocks against the real `blohg.ext` code (in a
    throwaway probe copy, stubbed *only* at the two already-catalogued
    Phase 3 blockers plus the already-catalogued Phase 4 pygit2 constant
    rename — never touching this repo — just to get a full `import blohg`
    for testing purposes) and confirmed `g.extension_registry` from the
    first context is entirely absent (`hasattr` is `False`) in the second,
    fresh context.
  - Thread-local `changectx`/`content`: a standalone test used a
    `threading.Barrier` to force two threads to both set distinct sentinel
    values on the same `Blohg` instance before either read back — this
    exercises the actual race, not just sequential non-interleaved
    execution. Each thread read back only its own value; the main thread,
    untouched, still saw the original `None`/`[]` defaults.
  - Babel wiring: called `create_app()` for real and, inside a
    `test_request_context()`, called `flask_babel.get_locale()`/
    `get_timezone()` directly — both correctly resolved to the app's
    configured `en`/`UTC` defaults, proving the constructor-kwarg wiring
    actually works end-to-end (not just that the `Babel(...)` call didn't
    raise at import time — `create_app` is a function body, so a bare
    `import blohg` never exercises it).

**Phase 3 — docutils fixes — DONE**
- Dropped the `ErrorString` import in `rst_parser/directives.py`; both call
  sites (`IncludeCode`'s `IOError`/`UnicodeError` handlers) now use
  `str(error)` directly.
- Fixed `opengraph_image`'s MRO per the §7 design: bases changed to
  `(Invisible, Element)`, the now-unused `Special` import dropped from
  `rst_parser/nodes.py`. `iframe_flash_video` untouched.

  **Validated, not just "it imports":**
  - `opengraph_image.__mro__` resolves cleanly:
    `[opengraph_image, Invisible, Special, Body, PreBibliographic, Element,
    Node, object]`, and `isinstance(node, Special)`,
    `isinstance(node, Invisible)`, `isinstance(node, Element)` all hold —
    confirmed live, not just asserted from the earlier interpreter session.
  - Went looking for "the actual RST directive that constructs an
    `opengraph_image` node" as asked, and **it doesn't exist in this
    codebase** — grepped the whole package; only `nodes.py` (class def) and
    `writer.py` (`visit_opengraph_image`) reference it. No directive or
    role in `directives.py`/`roles.py` ever inserts one into a document
    tree, despite the `OPENGRAPH` config flag existing. It appears to be
    intended for third-party extensions to construct programmatically,
    never wired to blohg's own RST syntax. Substituted the closest
    faithful equivalent: constructed the node directly (as an extension
    would) and ran it through the real `BlohgWriter`/`BlohgHTMLTranslator`
    pipeline via `document.walkabout()` — confirmed no crash, `SkipNode`
    handled correctly, and the node's `uri` was correctly collected into
    `translator.images`.
  - `import blohg` in the real repo: **does not fail at item 6 as
    expected** — see the note below, this surfaced something one layer
    further in than anticipated.

**Note found while validating Phase 3 — changes what "done" looks like for
Phase 4's import-chain validation:**

With items 1–5 now fixed, `import blohg` no longer fails at item 6
(`ModuleNotFoundError: No module named 'pkg_resources'`) as §5 anticipated.
Instead it fails one layer further in, with a **new** error:
`RuntimeError: No backend found!`, raised by `blohg/vcs.py::_get_backends()`.

Root cause: `_get_backends()` tries importing every `vcs_backends.*`
subpackage and silently swallows `ImportError` per backend
(`except ImportError: pass`), only raising once it finds *zero* surviving
backends. With items 1–5 fixed but Phase 4 not yet done, **both** remaining
backends still fail their own import — confirmed directly (bypassing the
swallowing) rather than assumed:
- `blohg.vcs_backends.git` → item 7, unchanged:
  `ImportError: cannot import name 'GIT_OBJ_BLOB' from 'pygit2'`
- `blohg.vcs_backends.hg` → item 6, unchanged:
  `ImportError: No module named 'pkg_resources'`

Both underlying errors are exactly the ones already catalogued in §5 — this
isn't a new break, it's the swallowing behavior in `_get_backends()`
becoming visible for the first time now that everything upstream of it
works. **Practical consequence for Phase 4:** deleting the Mercurial
backend and fixing the git backend's `GIT_OBJ_*`/`.oid` renames should
make `import blohg` succeed *cleanly* (no `RuntimeError`), not just resolve
the two `ImportError`s in isolation — worth confirming as part of Phase 4's
validation, since this masking behavior means the git-backend fix alone
being correct isn't sufficient to observe from `import blohg`'s behavior
until the Mercurial backend is also gone (or its own import is fixed).

**Phase 4 — Git backend rework — DONE**
- Deleted `blohg/vcs_backends/hg/` and `blohg/tests/vcs_backends/hg/`
  entirely, and their references in `blohg/tests/__init__.py` (suite
  registration) and `blohg/tests/vcs.py` (`test_load_hg_repository`).
- `GIT_OBJ_*` → `pygit2.enums.ObjectType`/`SortMode`, not the flat
  `GIT_OBJECT_*` constants — **decision, with reasoning**: both spellings
  are equally valid and undeprecated in pygit2 1.20.0 (checked directly:
  no `DeprecationWarning`, no "deprecat" mentions in either module), and
  verified functionally identical (`ObjectType.BLOB == GIT_OBJECT_BLOB`,
  `SortMode` combos equal the flat-int equivalents). Went with the enum
  because blohg already got bitten once by a flat-constant rename
  (`GIT_OBJ_*` → `GIT_OBJECT_*`, item 7); the enum is the newer, more
  structured spelling pygit2's own current code is organized around, and
  betting against a second round of flat-constant churn seemed weaker than
  just adopting the structured alternative now that one exists.
- `.oid` → `.id`, 7 occurrences across 6 lines in `vcs_backends/git/{changectx,filectx}.py`
  (matches the investigation's count), **plus one more found in
  `blohg/tests/vcs_backends/git/utils.py`** (a test helper, not part of the
  original "6 sites" count but blocking the git-backend tests from running
  at all — fixed since it's necessary for validation #4 below).
  One correction made mid-implementation, worth recording: initially
  suspected `IndexEntry.oid` (used for `repo.index[path]`) might not have
  a `.id` alias at all, based on `dir()` on the bare class only showing
  `oid`. Checked against a live instance instead — `IndexEntry` does have
  both `.id` and `.oid`; `dir()` on the class was misleading (doesn't
  reflect this class's actual instance attributes). All renames confirmed
  correct against live objects, not documentation assumptions.
- Removed remaining Mercurial references: `pyproject.toml`'s `[git]`/`test`
  extras removed (both are gone — `test` only ever contained the same
  single `pygit2` line as `git`, so once `pygit2` is a base dependency,
  `test` has nothing left to say); `Mercurial>=5.2` dropped from base
  dependencies; `pygit2>=0.24.0` promoted to a base dependency; description
  updated to "A Git based blogging engine". `requirements_git.txt` deleted
  (pointed at the now-nonexistent `[git]` extra; `requirements.txt`'s
  `-e .` already covers everything since pygit2 is now a base dep).
  `docs/install.rst` rewritten Git-only (also fixed, while already
  rewriting this file, two adjacent staleness items flagged back in
  Phase 1/3: the dead `python setup.py install` instruction and the stale
  Python ">= 3.6" floor). `vcs.py::load_repo`'s error message no longer
  suggests "enabling git support" (there's nothing left to enable — git is
  the only, required backend now). `bin/blohg`/`script.py` needed **no
  changes** — confirmed the `initrepo` command's per-backend `--<name>`
  flags are generated dynamically from whatever's in `blohg.vcs.backends`,
  so deleting the hg backend automatically removes the (never
  hardcoded) `--hg` flag with zero code changes.

  **Found but deliberately not touched — flagging for your call, not
  fixing silently:**
  - The RST directive `IncludeHg` (registered as both `.. include::` and
    `.. include-hg::` in `rst_parser/directives.py`) is Mercurial-branded
    in its **user-facing RST syntax name**, not just internal code. Its
    implementation is actually VCS-agnostic (reads via
    `current_app.blohg.changectx`, works identically on git) — confirmed
    by its tests (`IncludeHgTestCase`, all 3) passing cleanly. Renaming it
    would be a breaking change to existing `.rst` content using
    `.. include-hg::`, not a cosmetic cleanup, so it's out of scope for a
    "remove remaining Mercurial references" pass. Left untouched.
  - `blohg/repo_template/content/attachments/mercurial.png` — the example
    attachment shipped with every new blog via `initrepo` is a
    Mercurial-branded image, referenced from the template's `about.rst`.
    Content asset, not code; left untouched.
  - Several docs files beyond `install.rst` still mention Mercurial/hg
    (`docs/new-blog.rst`, `about.rst`, `write.rst`, `upgrade.rst`,
    `deploy.rst`, `index.rst`), as do module docstrings scattered across
    `blohg/{templating,static,models,ext,utils,file_like}.py` (e.g.
    "Module with stuff to deal with static files from Mercurial
    repositories"). Only `docs/install.rst` and `vcs.py` were in this
    phase's explicit scope; the rest reads as Phase 6 cleanup territory,
    not "Git backend rework."

  **Validated — all four checks, against the real repo:**

  1. **`import blohg` succeeds with zero errors.** This is the corrected
     bar from the Phase 3 finding — confirmed both halves needed: git
     fixed (`GIT_OBJ_*`/`.oid`) *and* hg gone, together, is what makes
     `_get_backends()` stop raising `RuntimeError('No backend found!')`.
  2. **Phase 2 validations 2–4, re-run against the real repo** (the
     Phase-5-adjacent TODO, pulled forward since the real repo can finally
     support it): extension-registry isolation, thread-local
     `changectx`/`content`, and Babel locale/timezone wiring — all three
     pass identically to how they passed against the Phase 2 scratch
     probe, confirming those probe stubs never masked anything.
  3. **`initrepo`/`freeze` end-to-end against a real test repo.**
     `initrepo --help` shows only `--git` (no `--hg`, confirmed, not
     assumed). Created a real repo, committed via pygit2's API (not the
     git CLI — avoids the gpg/identity concerns raised earlier in this
     session), then ran `blohg freeze` for real: generated the full static
     site — home, about, posts, tag pages, atom feeds, `/source/` views,
     robots.txt, static files, attachments — with zero errors (only
     pre-existing, unrelated Frozen-Flask `MimetypeMismatchWarning`s about
     the `.atom` extension). `<meta name="generator" content="blohg
     0.13">` in the output confirms Phase 1's version work threads through
     correctly too.
  4. **Test suite run for real**, not just collected. `blohg/tests/`
     doesn't use `test_*.py` naming, isn't pytest-discoverable by default,
     and its `__init__.py` eagerly imports every test module to hand-build
     a `unittest.TestSuite` — meaning any *one* broken import (here,
     `tests/app.py`'s Mercurial dependency) cascades to block collection
     of literally everything else, including files with zero relation to
     VCS backends. Worked around this the same way as earlier
     validations — a `sys.modules` stand-in for `blohg.tests` (never
     executing its `__init__.py`), no real files touched — to get pytest
     to collect each file independently, then ran with
     `--continue-on-collection-errors` for a genuine per-file picture:

     **43 passed, 9 failed, 4 files errored on collection.**

     The 4 collection errors are exactly `app.py`, `models.py`,
     `templating.py`, `views.py` — confirmed still Mercurial-dependent,
     as flagged before starting this phase. **Not fixed, and not
     mechanical**: `tests/app.py` in particular drives its fixtures
     through actual Mercurial commit-sequencing (`commands.add/forget/
     commit`) with no 1:1 pygit2 equivalent — genuine test-authoring work,
     Phase 5's job, not a rename.

     All git-backend tests passed clean (`vcs_backends/git/{__init__,
     changectx,filectx}.py`, all green) — confirms the `GIT_OBJ_*`/`.oid`
     renames are correct, not just "imports without erroring."
     `IncludeHgTestCase` (all 3) also passed, supporting the
     VCS-agnostic-despite-the-name finding above. `vcs.py`'s
     `LoadRepoTestCase` (including `test_no_backend`) and
     `BlohgExtensionTestCase` (both tests — the Phase 2 `_app_ctx_stack`→
     `g` fix) also fully green.

     **The 9 failures are new findings, not caused by anything in Phases
     1–4** — all four categories are pre-existing latent breaks that
     nothing before this point had actually exercised (import-time checks
     and earlier smoke tests never called `register_blueprint()` on a
     `BlohgBlueprint`, never drove a real `import blohg_foo` through
     `ExtensionImporter`, never rendered a `SourceCode` directive):

     - **3 failures** — `blohg/ext.py`'s `BlohgBlueprint.register()` calls
       `Blueprint.register(self, app, options, first_registration)` (4
       positional args); current Flask's `Blueprint.register()` no longer
       accepts `first_registration` positionally:
       `TypeError: Blueprint.register() takes 3 positional arguments but 4
       were given`.
     - **2 failures** — the tests mock `flask.helpers.get_root_path` to
       fake a repo-internal path, but modern Flask's `Blueprint.__init__`
       must resolve `root_path` through a different internal call now, so
       the mock doesn't intercept it; `self.root_path` ends up as the real
       disk path instead of the faked `:repo:...` one, so
       `BlohgBlueprint.jinja_loader`'s `':repo:' in self.root_path` check
       falls through to the disk-based `FileSystemLoader` branch instead
       of `BlohgLoader`.
     - **3 failures, most consequential of the four** —
       `blohg.ext.ExtensionImporter` (the `sys.meta_path` finder that
       loads `blohg_*` extensions straight out of repo content) uses the
       legacy PEP 302 `find_module()`/`load_module()` protocol. **Verified
       directly, not assumed**: wrote a minimal reproducer finder using
       only `find_module`/`load_module` and confirmed Python's import
       system never calls `find_module` at all on this interpreter
       (Python 3.13) — the legacy protocol is dead. This means blohg's
       entire "load extensions from repo content" feature is **silently
       non-functional** on the current Python floor: no exception points
       at the real cause, `import blohg_foo` just fails with a plain
       `ModuleNotFoundError` as if the finder were never installed. Needs
       porting to PEP 451 (`find_spec`/`Loader.exec_module`). This is a
       `blohg/ext.py` issue, unrelated to VCS backends — flagging clearly
       for prioritization, not fixing under Phase 4's scope.
     - **1 failure, minor** — `SourceCodeTestCase::test_run` expects
       Pygments' line-number span as `class="lineno"`; current Pygments
       emits `class="linenos"` (renamed, singular→plural). Cosmetic test
       assertion fix, unrelated to everything else.

**Phase 5 — Testing — DONE**
- The Phase-5-adjacent TODO (re-run Phase 2 validations 2–4 against the
  real repo) was already resolved during Phase 4's validation, once
  `import blohg` first succeeded end-to-end — see §7's Phase 4 record.
- Fixed the three findings deferred from Phase 4, each verified against
  real current library behavior rather than assumed:

  1. **`Blueprint.register()` signature** (production code,
     `blohg/ext.py`) — inspected Flask's actual current source
     (`flask.sansio.blueprints.Blueprint.register`): it's now
     `register(self, app, options)`, no `first_registration` parameter at
     all — Flask computes that internally now
     (`first_bp_registration = not any(bp is self for bp in
     app.blueprints.values())`). `BlohgBlueprint.register()` dropped the
     parameter entirely (from its own signature and from the
     `Blueprint.register(self, app, options, first_registration)` call)
     to match.
  2. **`get_root_path` mock target** (test-only, `blohg/tests/ext.py`) —
     traced precisely why the old patch target stopped working: Flask's
     `Scaffold.__init__` (which `Blueprint.__init__` uses) does `from
     ..helpers import get_root_path` in `flask/sansio/scaffold.py` — a
     `from`-import that bound scaffold's own local name at import time.
     The function still *lives* in `flask.helpers`, unchanged — classic
     "patch where it's used, not where it's defined." Fixed by patching
     `flask.sansio.scaffold.get_root_path` instead (verified working in
     isolation before touching the test file). Confirmed this needed no
     production-code change: `BlohgBlueprint` never calls `get_root_path`
     itself, it only inherits `root_path` resolution from `Scaffold.__init__`.
  3. **Pygments line-number CSS class** (test-only,
     `blohg/tests/rst_parser/directives.py`) — inspected Pygments 2.21.0's
     `HtmlFormatter._wrap_inlinelinenos` source directly: it unambiguously
     emits `class="linenos"` (plural). Checked whether this is *only* a
     stale test or also a real rendering bug, as asked: grepped every
     shipped CSS file (`repo_template/static/*.css`), every template, and
     `rst_parser/*.py` for any hardcoded `.lineno`/`.linenos` selector —
     found none. blohg ships **no CSS styling for Pygments' line-number
     class at all**; its own docs even tell users to generate their own
     stylesheet via `pygmentize -S <style> -f html`. The `linenos` in
     `directives.py` is Pygments' own *formatter option name*
     (`formatter.linenos = 2`), unrelated to the CSS class string.
     **Confirmed test-only** — updated the one stale assertion, no
     production change needed.

  **Validation:** full per-file suite re-run — **52 passed, 0 failed, 4
  collection errors** — exactly the target, confirmed rather than assumed.
  Individually verified all 6 previously-failing tests are now green
  (`BlohgBlueprintTestCase` ×5, `SourceCodeTestCase::test_run`). Also
  re-ran `blohg freeze` against the real Phase 4 test repo afterward
  (cheap, worth doing before calling it done) — exit 0, same pre-existing
  unrelated `MimetypeMismatchWarning`s only, no regression from the
  `register()` change.

  **The 4 collection errors** (`tests/{app,models,templating,views}.py`,
  all Mercurial-dependent) **remain, as expected — not touched, per
  instruction.** Recommendation, not a decision made: **salvage/rewrite
  rather than delete.** Read through what these files actually test: the
  scenarios themselves are largely VCS-agnostic in intent — `tests/app.py`'s
  `test_reload_changectx_default`/`test_reload_changectx_working_dir` in
  particular test whether `Blohg.reload()` correctly picks up new commits
  incrementally, which is exactly the kind of integration-level coverage
  that would catch a real regression in the `changectx`/`content`
  thread-local work from Phase 2 or the backend changes from Phase 4 — and
  nothing in the 52 currently-passing tests covers that (they're mostly
  unit-level: git backend internals, `rst_parser` directives, `ext.py`
  mechanics). Mercurial is the incidental fixture-building vehicle here,
  not the thing being tested. The porting cost also looks genuinely
  mechanical, not a rewrite from scratch: `blohg/tests/vcs_backends/git/utils.py`
  already has a working, proven `git_commit()` helper (index-based staging
  + `create_commit`) that the git backend's own tests already lean on —
  swapping `commands.add`/`forget`/`commit` sequences for equivalent
  pygit2 calls would reuse that existing pattern rather than invent one.
  Deleting would be faster today but would quietly remove real
  reload/integration coverage rather than preserve it under the new
  backend. **Not acted on — this is the repo owner's call.**

**Phase 6 — Cleanup — DONE**
- **Console-script entry point.** Corrected a mismatch between the request
  and actual repo state before acting on it: Phase 1 had used
  `[tool.setuptools] script-files = ["bin/blohg"]` (the legacy raw-script
  mechanism), *not* `[project.scripts]` — confirmed by reading
  `pyproject.toml` directly, not assumed from the Phase 6 plan text.
  Added `[project.scripts] blohg = "blohg.script:cli"` (the actual `click`
  group object, confirmed at `blohg/script.py`), removed `script-files`,
  deleted `bin/blohg` outright (no compatibility shim kept). Checked every
  reference to the literal path across the repo before deleting — the only
  hit was `pyproject.toml`'s own `script-files` line, which this same
  change removes. `docs/*.rst` already invoke the CLI as bare `blohg
  runserver`/`initrepo`/`freeze` (never `bin/blohg ...`), so no doc changes
  were needed either way — they already documented the right invocation
  style regardless of which packaging mechanism produced it.
  `share/blohg.wsgi` doesn't reference the script path at all (separate
  WSGI deployment example, imports `create_app` directly) — untouched, but
  noticed in passing it still sets `os.environ['HGENCODING'] = 'utf-8'`, a
  stale Mercurial-specific env var with nothing left to consume it. Not
  asked for, not fixed, flagging it here rather than silently leaving it
  undiscovered.
- Swept the docstring `print "..."` examples to `print(...)` in
  `rst_parser/directives.py` (2 sites, both inside class docstrings for
  `Code` and `SourceCode`, illustrating RST usage examples — confirmed by
  reading the surrounding lines that both are within triple-quoted
  docstrings, not executable code, before touching them).

  **Validation:**
  - `blohg --help` works after `pip install -e .` via the new console
    command (no `bin/` prefix, matches how the docs already described
    invocation).
  - Ran the same `initrepo`/commit/`freeze` smoke test as Phase 4, this
    time through the installed `blohg` command instead of `bin/blohg`:
    both exit 0, real static site generated, same pre-existing unrelated
    `MimetypeMismatchWarning`s only.
  - Grepped the whole repo for `bin/blohg` after deletion: the only
    remaining hit is this file (`MIGRATION.md`), discussing the change
    historically — not a live reference. `bin/` directory itself is gone.
  - `git diff` on `rst_parser/directives.py` for this session's edits
    confirmed docstring-only: both hunks are `print "..."` → `print(...)`
    lines surrounded by unchanged RST-example docstring text.
  - Final full-repo state, all confirmed together: `import blohg` clean;
    full suite **52 passed, 0 failed, 4 collection errors** (the tracked,
    known gap — §10); `initrepo` and `freeze` both exit 0.

## 10. Known gaps / follow-ups

Tracked, deliberate gaps — not oversights. Anyone picking this codebase up
later should read this section before assuming test coverage is more
complete than it is.

### `tests/{app,models,templating,views}.py` — 4 collection errors, deferred

**Status: deliberately left broken pending a future salvage pass.** These
four files fail to even *import* (`ImportError`/`ModuleNotFoundError` on
`blohg.vcs_backends.hg`, deleted in Phase 4), and are excluded from the
otherwise-green 52/0 test result. This was a decision, not a miss —
recorded here so it isn't rediscovered as a surprise later.

**Why they're not mechanical to fix**: unlike the rest of the Mercurial→Git
migration, these files drive their test fixtures through real Mercurial
commit-sequencing (`mercurial.commands.add`/`forget`/`commit`), with no
1:1 pygit2 equivalent to swap in — porting them means rewriting the
fixture-construction logic, not renaming an import.

**Why this is a real coverage hole, not just dead weight**: the test
*scenarios* themselves are VCS-agnostic in intent and cover real ground
nothing else in the suite touches. `tests/app.py`'s
`test_reload_changectx_default`/`test_reload_changectx_working_dir` in
particular exercise whether `Blohg.reload()` correctly and incrementally
picks up new commits over time — genuine integration-level coverage. Both
Phase 2 (`Blohg.changectx`/`.content` becoming `threading.local()`-backed)
and Phase 4 (the whole git backend rewrite) touched exactly the code path
these tests exercise, and none of the 52 currently-passing tests (mostly
unit-level: git backend internals, `rst_parser` directives, `ext.py`
mechanics) cover that reload/integration behavior. Deleting these files
would be faster than salvaging them, but would silently remove that
coverage rather than preserve it under the new backend — which is why the
recommendation (§9) was salvage/rewrite, not delete. **Not acted on — this
is the repo owner's call to make**, not something to decide unilaterally
mid-migration.

**Salvage path, for whoever picks this up**: `blohg/tests/vcs_backends/git/utils.py`
already has a working `git_commit(repo, tree, files, parents=[])` helper —
stages files into the index, writes the tree, creates a commit on
`refs/heads/master` — that the git backend's own tests already build on.
Porting these 4 files means reusing that same helper to replace the
Mercurial commit sequences, keeping the actual test assertions (what the
view/template/model should show before and after each commit) unchanged.

### Deliberately out of scope — Mercurial branding in user-facing content

Both flagged during Phase 4, neither touched, both are the repo owner's
call (content/UX decisions, not code cleanup):
- The RST directive `IncludeHg` / `.. include-hg::` — Mercurial-branded in
  its **user-facing syntax name** even though its implementation is fully
  VCS-agnostic (confirmed: its tests pass against the git backend).
  Renaming it would break existing `.rst` content using that directive
  name — a compatibility decision, not a rename.
- `blohg/repo_template/content/attachments/mercurial.png` — the example
  attachment shipped with every new blog via `initrepo`, referenced from
  the template's `about.rst`. A content asset, not code.
