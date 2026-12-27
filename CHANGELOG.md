# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/) (0.x: minor versions may break APIs).

## [Unreleased]

## [0.2.0] - 2026-12-27

### Added

- `demo/`: Streamlit demo app, ready to deploy on Streamlit Community Cloud.
- `examples/cohere_rag_redaction/`: redact with canpii, then RAG with Cohere Embed and
  Chat; reversible pseudonymization, outgoing-payload leak check, `--dry-run`. New
  optional extra `canpii[examples]` (installs `cohere`).
- Benchmark: head-to-head recall of stock Presidio vs Presidio + canpii in
  `benchmarks/run_benchmark.py`, `benchmarks/RESULTS.md` and the README.
- `docs/blog/`: draft article "What Presidio misses for Canadian PII".
- `AGENTS.md`: rules for AI-assisted contributions and for coding agents.

### Changed

- French context words reviewed for Québec usage: added `tvq` (business number);
  removed `ontarienne` (OHIP) and `poste` (negative context), so a phone extension after
  "poste" can now be reported when a bank or health word is nearby. Two French test
  sentences reworded, and a "Numéros de TPS et de TVQ" sentence added to the benchmark
  corpus (`benchmarks/RESULTS.md` and all README benchmark tables regenerated).
- Development: `uv sync` installs the spaCy models, from a new `models` dependency
  group. Before, they were a separate `uv pip install` that the next `uv sync` removed.
- `_context.py` and `docs/entities.md` explain why the context lists must stay safe
  under substring matching even though `create_analyzer()` defaults to whole-word.
- Benchmark: the corpus gains lowercase RAMQ positives, lowercase impossible-date
  near-misses and lowercase valid-date look-alikes labeled negative (1,970 sentences).
  `benchmarks/RESULTS.md` is regenerated and has a new "Lowercase RAMQ without context
  words" table of raw counts.
- Benchmark: `run_benchmark.py --write` generates `benchmarks/RESULTS.md` and the README's
  figures, and `--check` fails in CI when they are out of date. The README's two full tables
  are gone; they are in `benchmarks/RESULTS.md`.
- README: the banner and the links to repository files are absolute, so that they also work
  on PyPI.
- `CaQcRamqRecognizer`: the pattern now carries the birth month (01-12, 51-62) and day
  (01-31) ranges, so regex exports reject impossible dates too. The Python package
  still checks that the day exists in the month; exports do not.
- `CaQcRamqRecognizer`: a match without the uppercase bonus is dropped when a negative
  context word ("order", "commande", ...) comes within 48 characters before it, unless
  one of the recognizer's own context words is there too. Uppercase matches are
  unaffected. Python package only; exports have no negative context.
  Known limitation: the context word must appear in its listed form, so a lowercase NAM
  after "order for patients" or "commande de cartes" (plurals) was found by 0.1.0 and is
  not found by 0.2.0.

### Fixed

- `CaQcRamqRecognizer`: lowercase and title-case NAMs without context scored 0.35 and
  were dropped at Presidio's default 0.4 threshold (#9). Base score raised to 0.40 and
  the uppercase bonus cut to 0.10, so uppercase matches still score 0.50.
  Regex exports carry the new 0.40: in the LiteLLM export, at its 0.4 threshold, RAMQ
  now matches without context in any letter case. A `--min-score` of up to 0.40 now
  keeps the RAMQ pattern in regex exports, ContextForge included.
  The cost: lowercase codes that have the RAMQ shape and a valid birth date, with no context
  word, are now reported too. On the same 1,970-sentence benchmark corpus, 0.1.0 finds 0 of
  20 lowercase NAMs without context and flags 0 of 80 look-alikes; 0.2.0 finds 20 of 20 and
  flags 80 of 80. `CA_HEALTH_NUMBER` precision with context words goes from 0.88 to 0.65.

## [0.1.0] - 2026-11-05

### Added

- Recognizers (English and French instances): `CaOnOhipRecognizer`,
  `CaQcRamqRecognizer`, `CaBcPhnRecognizer`, `CaAbPhnRecognizer`
  (`CA_HEALTH_NUMBER`); `CaPassportRecognizer` (`CA_PASSPORT`);
  `CaBusinessNumberRecognizer` (`CA_BN`); `CaBankAccountRecognizer`
  (`CA_BANK_ACCOUNT`); `CaOnDriverLicenseRecognizer`, `CaQcDriverLicenseRecognizer`,
  `CaBcDriverLicenseRecognizer` (`CA_DRIVER_LICENSE`).
- Two-tier validation: official rules reject, secondary/community rules only add score
  (`strict=True` to reject on them too); negative context for weak matches.
- Pure-Python `canpii.validators` module (no Presidio dependency).
- `register_all()`, `get_recognizers()`, `create_analyzer()` and a bundled
  `RecognizerRegistryProvider` YAML; enables upstream `CA_SIN` / `CA_POSTAL_CODE`.
- Policy presets `pipeda`, `phipa`, `quebec_law25`.
- CLI `canpii export` for LiteLLM (`presidio_ad_hoc_recognizers` JSON and
  guardrail config), ContextForge `custom_patterns`, generic regex JSON and Presidio YAML.
- Synthetic data generator, labeled bilingual benchmark, docs with sourced format table.

[Unreleased]: https://github.com/ArthurJZL/canpii/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/ArthurJZL/canpii/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/ArthurJZL/canpii/releases/tag/v0.1.0
