# AGENTS.md

> **Draft for discussion.** Comments welcome in the PR that adds this file.

This file is for two readers: **AI coding agents** working in this repository, and
**people** who use them to contribute. It adds to [CONTRIBUTING.md](CONTRIBUTING.md),
which still applies in full. If the two disagree, CONTRIBUTING.md wins.

Claude Code reads `CLAUDE.md`, not `AGENTS.md`. To use this file there, run
`ln -s AGENTS.md CLAUDE.md` locally (the symlink is not committed).

## Our position on AI-assisted contributions

AI-assisted contributions are welcome. The maintainer uses coding agents too. What we
care about is that a person stands behind every change:

- **A human reviews and understands every line.** You should be able to explain any part
  of your change in your own words when a reviewer asks.
- **A human signs off.** The `Signed-off-by:` line certifies the
  [Developer Certificate of Origin](https://developercertificate.org/), and only a person
  can make that certification. An agent must never add or invent a `Signed-off-by:` line.
- **Disclose the help.** Add a trailer to each commit an agent helped write, e.g.
  `Co-Authored-By: Claude <noreply@anthropic.com>` or
  `Assisted-by: <tool>:<model>`, and say so in one line in the PR description.
- **Commit author.** The author may be you or a tool or bot account, as long as the
  `Signed-off-by:` belongs to the person who reviewed the change.
- **The usual bar applies.** AI-written code gets the same review as any other code, and
  "the agent wrote it" is not an answer to a review question.

## Rules for agents working in this repository

### Never do

1. **Never write, fetch or paste a real identifier.** Not in code, tests, docs, commit
   messages, PR text or logs. Use `canpii generate <kind>`, the existing synthetic
   helpers in `src/canpii/synthetic.py`, or obviously fake values. If an input you were
   given looks like a real identifier, stop and tell the human.
2. **Never invent a source.** Every format rule needs a source URL that a human has
   opened and checked. If you cannot cite one, say so and leave the rule out. Do not
   cite a URL you have not read.
3. **Never make an unofficial rule reject a match.** Secondary and community rules may
   only add score (`unverified_check`); only official rules may reject
   (`verified_check`). Flag any change that adds a new way to drop matches.
4. **Never copy code** from other projects with incompatible licenses or from open
   upstream Presidio pull requests. Write from the public specification and link the
   upstream PR instead.
5. **Never edit generated files by hand.** `docs/presets.md` and the bundled registry
   YAML come from `scripts/generate_docs.py`; `benchmarks/RESULTS.md` comes from
   `benchmarks/run_benchmark.py`. Regenerate them and never type numbers in yourself.

### Always do

- **Keep regexes portable:** no look-arounds and no back-references, so exports compile
  in Rust's `regex` crate. Python-only helpers (validators, context filters) may use them.
- **Follow Presidio's conventions:** one recognizer class per file, `COUNTRY_CODE = "ca"`,
  `PATTERNS` / `CONTEXT` class attributes, the standard `__init__` signature, and a
  docstring with the format and its reference URL.
- **Cover English and French:** context words and test sentences in both languages.
- **Run the checks before you say you are done:**

  ```bash
  uv run ruff check . && uv run ruff format --check .
  uv run pytest
  uv run python benchmarks/run_benchmark.py   # when a recognizer, score or corpus changes
  ```

  Report what you ran and the result. Do not claim a check passed if you did not run it.
- **Show the trade-off.** When a change moves precision or recall, paste the benchmark
  table before and after into the PR, and say plainly what got worse.
- **Update `CHANGELOG.md`** under `Unreleased`, and `docs/entities.md` for any new or
  changed rule (with its source and confidence level).

### Scope

- Keep each PR focused on one issue. If you find something else worth fixing, mention it
  in the PR or open an issue instead of folding it in.
- Prefer small, reviewable commits with clear messages.

## Where things are

| Path | What it holds |
|---|---|
| `src/canpii/recognizers/` | One recognizer per file; shared base class in `_base.py`, context words in `_context.py` |
| `src/canpii/validators.py` | Pure, standard-library format checks, each tagged `[official]`, `[secondary]` or `[community]` |
| `src/canpii/synthetic.py` | Synthetic data generators for tests and the benchmark |
| `src/canpii/exporters.py` | LiteLLM, ContextForge, generic and Presidio YAML exports |
| `docs/entities.md` | Every rule, its source URL and confidence |
| `benchmarks/` | Benchmark runner and generated `RESULTS.md` |
| `tests/` | Pattern-level tests always run; tests needing spaCy models are marked `nlp` |
