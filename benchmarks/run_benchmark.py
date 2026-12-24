"""Precision/recall of canpii on a synthetic bilingual corpus.

Usage::

    uv run python benchmarks/run_benchmark.py [--n 10] [--seed 2026] [--threshold 0.4]
    uv run python benchmarks/run_benchmark.py --write   # update RESULTS.md and README.md
    uv run python benchmarks/run_benchmark.py --check   # fail if either is out of date

The corpus comes from :func:`canpii.synthetic.build_corpus`:
template sentences in English and French with fake identifiers, with and
without context words, plus generic numbers (phones, dates, order IDs,
amounts) and near-miss identifiers as negatives.

It measures two things:

1. Precision/recall of canpii per entity, for Presidio's two context matching
   modes (substring vs whole-word).
2. A head-to-head recall comparison of stock Presidio (default recognizers
   only) against Presidio + canpii on the same sentences. See
   :func:`head_to_head` for how a "hit" is counted.

By default it prints the tables. ``--write`` puts them in ``benchmarks/RESULTS.md``,
together with the text around them, and fills the marked blocks in ``README.md``. Edit
that text here, not in those files.

Caveat: this measures behaviour on *synthetic, template-based* text. It is a
regression benchmark, not an estimate of real-world accuracy.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import presidio_analyzer
import yaml
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider

from canpii import create_analyzer
from canpii.registry import SPACY_MODELS
from canpii.synthetic import LabeledExample, build_corpus

ROOT = Path(__file__).resolve().parents[1]

#: The published figures always come from these settings.
DEFAULTS = {"n": 10, "seed": 2026, "threshold": 0.4}

ENTITIES = [
    "CA_HEALTH_NUMBER",
    "CA_PASSPORT",
    "CA_BN",
    "CA_BANK_ACCOUNT",
    "CA_DRIVER_LICENSE",
    "CA_SIN",
]

#: Entities that only canpii provides (CA_SIN ships with Presidio, disabled by default).
CANPII_ENTITIES = ENTITIES[:-1]

#: Columns of the head-to-head table: key -> header.
H2H_COLUMNS = {
    "stock_same": "Stock: same type",
    "stock_any": "Stock: any type",
    "stock_any_full": "Stock: any type, full span",
    "stock_any_t0": "Stock: any type, threshold 0",
    "canpii_same": "canpii: same type",
    "canpii_any": "canpii: any type",
}

#: Lowercase RAMQ corpus kinds -> row label.
LOWERCASE_RAMQ_ROWS = {
    "ramq_lower": "Lowercase NAMs (positives)",
    "ramq_lookalike_lower": "Lowercase look-alikes with a valid date (negatives)",
    "ramq_bad_date_lower": "Lowercase codes with an impossible date (negatives)",
}


@dataclass(frozen=True)
class BenchmarkRun:
    """Raw counts of one run.

    In the dicts keyed by bool, ``True`` leaves out the positives without a context word
    and ``False`` keeps every positive. Negatives always count.
    """

    sentences: int
    positives: int
    seed: int
    threshold: float
    #: {context_only: {entity: [tp, fp, fn]}} per context matching mode
    substring: dict[bool, dict[str, list[int]]]
    whole_word: dict[bool, dict[str, list[int]]]
    #: {kind: (flagged, total)}
    lowercase_ramq: dict[str, tuple[int, int]]
    #: {context_only: {entity: counts}}, see :func:`head_to_head`
    recall: dict[bool, dict[str, Counter]]
    stock_labels: dict[str, Counter]
    false_positives: list[str]


def create_stock_analyzer(languages: tuple[str, ...] = ("en", "fr")) -> AnalyzerEngine:
    """Stock Presidio: default recognizers, default NER mapping, default context matching.

    The only change from ``AnalyzerEngine()`` is the spaCy models: the same small English
    and French models canpii's analyzer uses, so that both engines see the same NLP
    output and French sentences can be analyzed at all. The score threshold is left at
    Presidio's default (0); :func:`head_to_head` applies the threshold itself.
    """
    conf_file = Path(presidio_analyzer.__file__).parent / "conf" / "default.yaml"
    conf = yaml.safe_load(conf_file.read_text()) if conf_file.exists() else {}
    conf["nlp_engine_name"] = "spacy"
    conf["models"] = [{"lang_code": lang, "model_name": SPACY_MODELS[lang]} for lang in languages]
    nlp_engine = NlpEngineProvider(nlp_configuration=conf).create_engine()
    return AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=list(languages))


def head_to_head(
    stock: AnalyzerEngine,
    canpii_analyzer: AnalyzerEngine,
    corpus: list[LabeledExample],
    context_only: bool,
    threshold: float,
) -> tuple[dict[str, Counter], dict[str, Counter]]:
    """Count, per gold entity, how many gold spans each engine finds.

    Both engines analyze every positive sentence with *all* their recognizers. A gold
    span counts as found when a prediction with score >= ``threshold`` overlaps it:

    * ``*_same``: the prediction has the gold entity type.
    * ``*_any``: the prediction has any entity type (stock Presidio has no Canadian
      health/passport/BN/bank/licence recognizer, but may tag the same characters as
      PHONE_NUMBER, DATE_TIME, US_DRIVER_LICENSE, ...).
    * ``stock_any_full``: as ``stock_any``, but one prediction must cover the whole
      gold span (a partial overlap leaves part of the identifier in the text).
    * ``stock_any_t0``: as ``stock_any`` at threshold 0, Presidio's default.

    Returns ``(counts, labels)``: ``counts[entity]`` holds ``gold`` plus the keys above;
    ``labels[entity]`` counts the entity types stock Presidio assigned to gold spans.
    """
    counts: dict[str, Counter] = defaultdict(Counter)
    labels: dict[str, Counter] = defaultdict(Counter)
    for ex in corpus:
        if not ex.spans or (context_only and not ex.has_context):
            continue
        stock_all = stock.analyze(ex.text, language=ex.language, score_threshold=0.0)
        stock_preds = [p for p in stock_all if p.score >= threshold]
        canpii_preds = canpii_analyzer.analyze(
            ex.text, language=ex.language, score_threshold=threshold
        )
        for g in ex.spans:

            def overlaps(p, g=g) -> bool:
                return p.start < g.end and g.start < p.end

            c = counts[g.entity]
            c["gold"] += 1
            c["stock_same"] += any(overlaps(p) and p.entity_type == g.entity for p in stock_preds)
            c["stock_any"] += any(overlaps(p) for p in stock_preds)
            c["stock_any_full"] += any(p.start <= g.start and p.end >= g.end for p in stock_preds)
            c["stock_any_t0"] += any(overlaps(p) for p in stock_all)
            c["canpii_same"] += any(overlaps(p) and p.entity_type == g.entity for p in canpii_preds)
            c["canpii_any"] += any(overlaps(p) for p in canpii_preds)
            for label in {p.entity_type for p in stock_preds if overlaps(p)}:
                labels[g.entity][label] += 1
    return counts, labels


def head_to_head_table(counts: dict[str, Counter]) -> str:
    """Markdown recall table: stock Presidio vs Presidio + canpii."""
    lines = [
        "| Entity | Gold | " + " | ".join(H2H_COLUMNS.values()) + " |",
        "|---|---:|" + "---:|" * len(H2H_COLUMNS),
    ]

    def row(name: str, c: Counter) -> str:
        cells = [f"{c[k] / c['gold']:.3f}" if c["gold"] else "nan" for k in H2H_COLUMNS]
        return f"| {name} | {c['gold']} | " + " | ".join(cells) + " |"

    total: Counter = Counter()
    for e in CANPII_ENTITIES:
        lines.append(row(e, counts[e]))
        total.update(counts[e])
    lines.append(row("**All five canpii entities**", total))
    lines.append(row("CA_SIN (upstream, off by default)", counts["CA_SIN"]))
    return "\n".join(lines)


def stock_labels_table(counts: dict[str, Counter], labels: dict[str, Counter]) -> str:
    """Markdown table of the entity types stock Presidio gave to gold spans."""
    lines = ["| Gold entity | Gold | Stock Presidio labels (spans) |", "|---|---:|---|"]
    for e in ENTITIES:
        ranked = sorted(labels[e].items(), key=lambda item: (-item[1], item[0]))
        found = ", ".join(f"{label} ({n})" for label, n in ranked) or "none"
        lines.append(f"| {e} | {counts[e]['gold']} | {found} |")
    return "\n".join(lines)


def evaluate(
    analyzer,
    corpus: list[LabeledExample],
    context_only: bool,
    errors: list[str] | None = None,
) -> dict[str, list[int]]:
    """Return {entity: [tp, fp, fn]}; optionally collect false positives."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for ex in corpus:
        if context_only and ex.spans and not ex.has_context:
            continue
        preds = analyzer.analyze(ex.text, language=ex.language, entities=ENTITIES)
        unmatched = list(ex.spans)
        for p in preds:
            hit = next(
                (
                    g
                    for g in unmatched
                    if g.entity == p.entity_type and p.start < g.end and g.start < p.end
                ),
                None,
            )
            if hit is not None:
                counts[p.entity_type][0] += 1
                unmatched.remove(hit)
            else:
                counts[p.entity_type][1] += 1
                if errors is not None:
                    errors.append(
                        f"FP {p.entity_type} {ex.text[p.start : p.end]!r} "
                        f"score={p.score:.2f} [{ex.kind}] {ex.text!r}"
                    )
        for g in unmatched:
            counts[g.entity][2] += 1
    return counts


def _fmt(tp: int, fp: int, fn: int) -> tuple[str, str, str]:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if p + r else float("nan")
    return f"{p:.3f}", f"{r:.3f}", f"{f:.3f}"


def table(sub: dict[str, list[int]], whole: dict[str, list[int]]) -> str:
    """Markdown table comparing substring vs whole-word context matching."""
    lines = [
        "| Entity | Gold | P (substring) | R (substring) | P (whole-word) | R (whole-word) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for e in ENTITIES:
        tp, fp, fn = sub.get(e, [0, 0, 0])
        tp2, fp2, fn2 = whole.get(e, [0, 0, 0])
        p, r, _ = _fmt(tp, fp, fn)
        p2, r2, _ = _fmt(tp2, fp2, fn2)
        lines.append(f"| {e} | {tp + fn} | {p} | {r} | {p2} | {r2} |")
    return "\n".join(lines)


def count_lowercase_ramq(
    analyzer: AnalyzerEngine, corpus: list[LabeledExample]
) -> dict[str, tuple[int, int]]:
    """Count flagged sentences for the lowercase RAMQ kinds without a context word.

    The look-alikes carry a valid birth date and are labeled negative by choice, so
    how many of them the corpus holds moves the CA_HEALTH_NUMBER precision above. The
    raw counts here do not depend on that choice.
    """
    total: Counter = Counter()
    flagged: Counter = Counter()
    for ex in corpus:
        if ex.kind not in LOWERCASE_RAMQ_ROWS or ex.has_context:
            continue
        total[ex.kind] += 1
        preds = analyzer.analyze(ex.text, language=ex.language, entities=["CA_HEALTH_NUMBER"])
        flagged[ex.kind] += bool(preds)
    return {kind: (flagged[kind], total[kind]) for kind in LOWERCASE_RAMQ_ROWS}


def lowercase_ramq_table(counts: dict[str, tuple[int, int]]) -> str:
    """Markdown table of the lowercase RAMQ counts."""
    lines = ["| Sentences without a context word | Flagged as CA_HEALTH_NUMBER |", "|---|---:|"]
    for kind, (flagged, total) in counts.items():
        lines.append(f"| {LOWERCASE_RAMQ_ROWS[kind]} | {flagged} of {total} |")
    return "\n".join(lines)


def run_benchmark(n: int, seed: int, threshold: float) -> BenchmarkRun:
    """Build the corpus, run every analyzer over it and return the counts."""
    corpus = build_corpus(n_per_template=n, seed=seed)
    sub = create_analyzer(score_threshold=threshold, context_matching_mode="substring")
    whole = create_analyzer(score_threshold=threshold, context_matching_mode="whole_word")
    stock = create_stock_analyzer()
    false_positives: list[str] = []
    with_context, _ = head_to_head(stock, whole, corpus, True, threshold)
    everything, labels = head_to_head(stock, whole, corpus, False, threshold)
    return BenchmarkRun(
        sentences=len(corpus),
        positives=sum(1 for ex in corpus if ex.spans),
        seed=seed,
        threshold=threshold,
        substring={
            True: evaluate(sub, corpus, True),
            False: evaluate(sub, corpus, False, false_positives),
        },
        whole_word={c: evaluate(whole, corpus, c) for c in (True, False)},
        lowercase_ramq=count_lowercase_ramq(whole, corpus),
        recall={True: with_context, False: everything},
        stock_labels=labels,
        false_positives=false_positives,
    )


def tables_markdown(run: BenchmarkRun, show_errors: bool = False) -> str:
    """Every table of the run, with the text that says how each was counted."""
    parts = [
        f"Corpus: {run.sentences} sentences ({run.positives} positive, "
        f"{run.sentences - run.positives} negative), en+fr, seed={run.seed}, "
        f"threshold={run.threshold}"
    ]
    for label, context_only in (("with context words only", True), ("all positives", False)):
        parts += [
            f"### Positives {label}",
            table(run.substring[context_only], run.whole_word[context_only]),
        ]
    if show_errors:
        parts.append("\n".join(sorted(run.false_positives)))
    parts += [
        "### Lowercase RAMQ without context words",
        "The look-alikes are lowercase codes whose digits form a valid birth date. Without "
        "a context word they cannot be told from a NAM, and labeling them negative is a "
        "choice: the CA_HEALTH_NUMBER precision above moves with how many the corpus "
        "holds. These counts do not.",
        lowercase_ramq_table(run.lowercase_ramq),
        "## Stock Presidio vs Presidio + canpii",
        "Recall only. Stock Presidio = `AnalyzerEngine` with its default recognizers and the "
        "same spaCy small models; canpii = `create_analyzer()`. Both run all their "
        f"recognizers. A gold span is found when a prediction with score >= {run.threshold} "
        'overlaps it. "same type": the prediction has the gold entity type. "any type": any '
        'entity type at all. "full span": one prediction covers the whole gold span. '
        '"threshold 0": Presidio\'s default threshold instead.',
    ]
    for scope, context_only in (
        ("sentences with context words", True),
        ("all positive sentences", False),
    ):
        parts += [f"### Head-to-head recall, {scope}", head_to_head_table(run.recall[context_only])]
    parts += [
        f"### What stock Presidio calls the gold spans (all positives, >= {run.threshold})",
        stock_labels_table(run.recall[False], run.stock_labels),
    ]
    return "\n\n".join(parts) + "\n"


def _found_without_context(run: BenchmarkRun, entity: str) -> str:
    """ "x of y" gold spans canpii finds in the sentences without a context word."""
    everything, with_context = run.recall[False][entity], run.recall[True][entity]
    found, gold = (everything[k] - with_context[k] for k in ("canpii_same", "gold"))
    return f"{found} of {gold}"


def results_markdown(run: BenchmarkRun) -> str:
    """Render benchmarks/RESULTS.md."""
    presidio_version = version("presidio-analyzer")
    spacy_version = ".".join(version("spacy").split(".")[:2])
    passport = _found_without_context(run, "CA_PASSPORT")
    bank = _found_without_context(run, "CA_BANK_ACCOUNT")
    return f"""\
# Benchmark results (canpii {version("canpii")})

<!-- Generated by benchmarks/run_benchmark.py --write - do not edit by hand. -->

Run with presidio-analyzer {presidio_version} and spaCy {spacy_version} (`en_core_web_sm`,
`fr_core_news_sm`). Synthetic template corpus: a regression benchmark, **not** a
real-world accuracy estimate. See README.

The first two tables are canpii's precision and recall per entity under Presidio's two
context matching modes. The "Stock Presidio vs Presidio + canpii" section runs the same
positive sentences through a stock Presidio `AnalyzerEngine` and reports recall only;
how a hit is counted is stated there. Things to keep in mind when reading it:

* Stock Presidio's "same type" recall is 0 by construction: it has no recognizer for
  these five entities, and it ships `CA_SIN` disabled.
* "Any type" is the generous reading for stock Presidio: the span was flagged, but as
  `PHONE_NUMBER`, `DATE_TIME`, `US_DRIVER_LICENSE`, … (last table). A redaction pipeline
  would still mask those characters; an entity filter or a policy keyed on entity type
  would not. "Full span" is the stricter variant: a partial overlap leaves part of the
  identifier in the text.
* canpii's weak spot is positives **without** context words: passport and bank numbers
  are context-only patterns, so their recall in bare sentences is {passport} and {bank}
  ("all positive sentences" minus "sentences with context words").
* Stock Presidio is run with the same small spaCy models and its default NER label
  mapping (which ignores `ORGANIZATION`); `create_analyzer()` does not ignore
  `ORGANIZATION`, which slightly favours canpii in the "any type" column only.

{tables_markdown(run)}"""


def _ratio(part: int, whole: int, digits: int = 3) -> str:
    return f"{part / whole:.{digits}f}" if whole else "nan"


def readme_blocks(run: BenchmarkRun) -> dict[str, str]:
    """The README's two short tables and the sentences that quote figures, by marker name."""
    recall = run.recall[False]
    total: Counter = Counter()
    total_with_context: Counter = Counter()
    for e in CANPII_ENTITIES:
        total.update(recall[e])
        total_with_context.update(run.recall[True][e])

    def recall_row(name: str, c: Counter) -> str:
        cells = [_ratio(c[k], c["gold"]) for k in ("stock_same", "stock_any", "canpii_same")]
        return f"| {name} | {c['gold']} | " + " | ".join(cells) + " |"

    # Same counts as the accuracy table, which the sentence with the range links to.
    accuracy = {e: run.whole_word[True].get(e, [0, 0, 0]) for e in CANPII_ENTITIES}
    precisions = [tp / (tp + fp) for tp, fp, _ in accuracy.values() if tp + fp]
    recall_block = [
        f"Recall on the {total['gold']} labeled Canadian identifiers of the benchmark corpus, "
        f"threshold {run.threshold}, same spaCy models for both:",
        "",
        "| Entity | Gold spans | Stock Presidio: right entity "
        "| Stock Presidio: flagged as anything | Presidio + canpii: right entity |",
        "|---|---:|---:|---:|---:|",
        *[recall_row(e, recall[e]) for e in CANPII_ENTITIES],
        recall_row("**All five**", total),
        "",
        '"Flagged as anything" counts a span as soon as stock Presidio tags any part of it as '
        "any entity, usually `PHONE_NUMBER`, `DATE_TIME` or `US_DRIVER_LICENSE`; it covers the "
        f"whole identifier for {_ratio(total['stock_any_full'], total['gold'])} of the spans. "
        "In sentences with a context word, canpii's recall over the five entities is "
        f"{_ratio(total_with_context['canpii_same'], total_with_context['gold'])}. In sentences "
        f"with **no context word** it finds {_found_without_context(run, 'CA_PASSPORT')} passport "
        f"numbers and {_found_without_context(run, 'CA_BANK_ACCOUNT')} bank numbers "
        "(context-only patterns, by design). Recall is not the whole story: canpii's precision "
        "on this corpus, with context words present, is "
        f"{min(precisions):.2f} to {max(precisions):.2f} "
        "([details](#how-accurate-is-it)).",
    ]
    accuracy_block = [
        f"On a bilingual synthetic benchmark ({run.sentences:,} sentences, threshold "
        f"{run.threshold}), with context words present:",
        "",
        "| Entity | Precision | Recall |",
        "|---|---:|---:|",
    ]
    for e, (tp, fp, fn) in accuracy.items():
        accuracy_block.append(f"| {e} | {_ratio(tp, tp + fp, 2)} | {_ratio(tp, tp + fn, 2)} |")
    return {"recall": "\n".join(recall_block), "accuracy": "\n".join(accuracy_block)}


def fill_block(text: str, name: str, content: str) -> str:
    """Replace what is between the ``benchmark:<name>`` markers in ``text``."""
    start, end = (f"<!-- benchmark:{name}:{edge} -->" for edge in ("start", "end"))
    pattern = re.compile(f"{re.escape(start)}\n.*?{re.escape(end)}", re.DOTALL)
    if text.count(start) != 1 or text.count(end) != 1 or not pattern.search(text):
        raise ValueError(f"README.md needs exactly one {start} ... {end} block")
    return pattern.sub(lambda _: f"{start}\n{content}\n{end}", text)


def generated_files(run: BenchmarkRun) -> dict[Path, str]:
    """What benchmarks/RESULTS.md and README.md should contain for this run."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name, content in readme_blocks(run).items():
        readme = fill_block(readme, name, content)
    return {
        ROOT / "benchmarks" / "RESULTS.md": results_markdown(run),
        ROOT / "README.md": readme,
    }


def main(argv: list[str] | None = None) -> None:
    """Run the benchmark, then print, write or check the figures."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=DEFAULTS["n"], help="examples per template")
    ap.add_argument("--seed", type=int, default=DEFAULTS["seed"])
    ap.add_argument("--threshold", type=float, default=DEFAULTS["threshold"])
    ap.add_argument("--show-errors", action="store_true", help="print false positives")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="update RESULTS.md and README.md")
    mode.add_argument("--check", action="store_true", help="fail if either is out of date")
    args = ap.parse_args(argv)

    settings = {k: getattr(args, k) for k in DEFAULTS}
    if (args.write or args.check) and settings != DEFAULTS:
        ap.error("--write and --check only work with the default --n, --seed and --threshold")
    run = run_benchmark(**settings)

    if not (args.write or args.check):
        print(tables_markdown(run, args.show_errors), end="")
        return
    files = generated_files(run)
    if args.write:
        for path, text in files.items():
            path.write_text(text, encoding="utf-8", newline="\n")
        return
    stale = [
        path.relative_to(ROOT).as_posix()
        for path, text in files.items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    ]
    if stale:
        print(
            f"Out of date: {', '.join(stale)}. "
            "Run `uv run python benchmarks/run_benchmark.py --write`."
        )
        raise SystemExit(1)


if __name__ == "__main__":
    main()
