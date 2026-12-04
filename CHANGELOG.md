# Changelog

All notable changes to this project are recorded here. Versions follow
[Semantic Versioning](https://semver.org/).

## [0.4.0] - 2026-12-04

### Added

- Fast cross-platform parser and stat/hash cache (`2.6x` warm text speedup, `2.3x` warm section speedup on the 28-doc corpus; verified 1-byte same-size mutation cache invalidation).
- Shrinking property-based test suite (`tests/test_diataxis_properties.py`, 50 passed) and per-version Python 3.10+ explicit-mode glob oracle table.
- Formal TLA+ history-log specification (`docs/formal/DiataxisAdjudication.tla`) verified by TLC2 (`8,404,190` states generated, `693,468` distinct states, `10/10` planted safety mutants killed).

### Fixed

- Windows atomic replace retry on transient `PermissionError`, isolated publish retry, handle-based `_publish` chmod, rollback unlink retry, and `lstat`-classified open `FileNotFoundError`.

## [0.3.2] - 2026-12-01

### Added

- The repository map now shows the `evals/` harness, drawn into the stored isodia project at
  revision 12 with `edit_diagram` so every other tile stayed where it was. Only the repository map
  changed; the audit path, docs tree and evidence chain re-rendered byte-identical.
- `docs/diagrams/README.md` names the commit the pictures describe, so a reader can see how far the
  tree has moved since the render, and its regeneration section now prescribes `edit_diagram` with
  `add_item` plus `connect` and `export_project standalone:false` instead of the REST export, which
  embeds icon artwork.

### Changed

- `docs/walkthrough/omp-diataxis-jevify-onboarding-v1.json` was re-prepared from the updated model,
  so the published tour carries the same four views and seven steps with the `evals/` node present.

## [0.3.1] - 2026-12-01

### Fixed

- The audit how-to and `reference.md` recipe failed as written: `jv.remaining()` narrows the states,
  and `jv.run` refuses an extraction manifest whose state IDs do not match the states it is handed,
  with `extraction does not match the submitted states or source`. Both now build a second manifest
  for the sweep subset, and the review inbox binds to the sweep rows rather than to the combined list,
  which has no receipt of its own.
- Docs claimed the single `%load` wires the session's `judge_batch`. It cannot: the harness is a
  module and cannot see the session namespace, so the tutorial, `SKILL.md` and `reference.md` now call
  `dj.bind_host(judge_batch, completion=completion, wait=wait)` after loading.
- The tutorial said the consistency list would be empty for two clean documents. Every row on a stock
  host carries `provenance_unknown`, so the list is never empty; the text now says that and reads the
  remaining reasons. `missing_quadrants` counts only labels above `min_confidence`, which the tutorial
  and README now state instead of presenting it as a verdict on the folder.
- `evals/README.md` and `run.py` described `--arm both` as `plain` plus `rubric`; it runs all five
  arms, and is the default.

### Changed

- `docs/explanation/method-first.md` said nothing in the repository measures a quadrant label against
  an intent. `evals/` does exactly that on a 28-document fixture, so the paragraph now says which
  claim the numbers do and do not support.
- `docs/reference/rubrics.md` said an empty file settles every question. It settles choice and bool
  questions only, so a rubric carrying a score question (`antipattern_rubric`) still judges an empty
  unit and names it in `report["missing"]`.
- `docs/diagrams/README.md` counted seven how-to guides; there are six.
  `docs/reference/package-layout.md` lists `evals/`.

## [0.3.0] - 2026-12-01

### Added

- `evals/`: a fixed 28-document fixture and five arms (`plain`, `rubric`, `antipattern`,
  `antipattern-chained`, `split`) with a grader that scores each arm against the answer map its
  question asks. First run recorded in `evals/README.md`.
- `dj.export_adjudications()` and `dj.adjudications_status()`: review decisions export to a JSON
  ledger that expires when a cited source or the rubric changes. Ledgers never grant edit authority.

### Changed

- Documentation calls a model label a finding, not a verdict, and states that a model probability is
  not accuracy. The README leads with the two properties that have ground truth (drift and quadrant
  coverage); quadrant classification is described as a lint.
- CI runs Python 3.10 and 3.14 on Linux only; macOS was dropped from the matrix.

## [0.2.0] - 2026-12-01

### Added

- An onboarding documentation set under `docs/`: a tutorial, how-to guides for installs, audits,
  mixed-mode splits, drift checks and releases, reference pages for the helper, rubrics and package
  layout, and an explanation of the method. The root README is now a router into it.
- `dj.bind_host()` so a session that loads `jevify.py` and `diataxis_jevify.py` in separate cells can
  give the harness the kernel's `judge_batch`, `completion` and `wait`; without it the first sweep
  failed with `judge submission failed: 'judge_batch'`.
- Isometric diagrams of the repository, audit path, documentation tree and evidence chain in
  `docs/diagrams/`, plus a publishable isodia walkthrough in `docs/walkthrough/`.

## [0.1.1] - 2026-12-01

### Changed

- The README installs the plugin over public `git+https`, and the "other agents" install uses
  a plain `git clone`.

### Fixed

- `setup.sh` no longer copies Python bytecode (`__pycache__`) into installed skills.

### Added

- GitHub Actions CI: tests on Python 3.10 and 3.14 on Linux and 3.14 on macOS, a `setup.sh` install
  smoke test, and a check that the packed package contains both skills.
- A test that keeps the package version, skill metadata, README install pin and changelog in
  step.

## [0.1.0] - 2026-12-01

### Added

- Oh My Pi plugin manifest (`package.json` with an `omp` field). `omp plugin install` discovers
  the `omp-diataxis-jevify` and `diataxis` skills from `skills/`.
- `omp-diataxis-jevify` skill: rubric-first Diátaxis classification, doc-set audits,
  anti-pattern detection, mixed-mode split planning and doc-to-code drift review, built on
  [omp-jevify](https://github.com/ericjuta/omp-jevify).
- Unmodified vendored copy of
  [keithpatton/diataxis-agent-skill](https://github.com/keithpatton/diataxis-agent-skill) at
  `5b095a5e`.

[0.3.2]: https://github.com/ericjuta/omp-diataxis-jevify/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/ericjuta/omp-diataxis-jevify/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/ericjuta/omp-diataxis-jevify/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/ericjuta/omp-diataxis-jevify/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/ericjuta/omp-diataxis-jevify/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ericjuta/omp-diataxis-jevify/releases/tag/v0.1.0
