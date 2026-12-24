"""The benchmark writes RESULTS.md and the README figures, and can tell when they are stale.

These tests use made-up counts, so they need no spaCy model. CI runs the real
benchmark with ``--check``.
"""

import importlib.util
import re
from collections import Counter, defaultdict
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "benchmarks" / "run_benchmark.py"

README = """# canpii

Written by hand, above.

<!-- benchmark:recall:start -->
old figures
<!-- benchmark:recall:end -->

Written by hand, between.

<!-- benchmark:accuracy:start -->
old figures
<!-- benchmark:accuracy:end -->

Written by hand, below.
"""


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """The benchmark script, pointed at a scratch repo and at made-up counts."""
    spec = importlib.util.spec_from_file_location("run_benchmark", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, "run_benchmark", module)
    spec.loader.exec_module(module)

    def fake_run(n, seed, threshold):
        # Every count differs, so a swapped column, scope or matching mode shows.
        def accuracy(tp, fp, fn):
            return defaultdict(lambda: [0, 0, 0], {"CA_HEALTH_NUMBER": [tp, fp, fn]})

        def recall(**counts):
            return defaultdict(Counter, {"CA_HEALTH_NUMBER": Counter(counts)})

        return module.BenchmarkRun(
            sentences=1234,
            positives=8,
            seed=seed,
            threshold=threshold,
            substring={True: accuracy(1, 9, 1), False: accuracy(2, 8, 3)},
            whole_word={True: accuracy(3, 1, 2), False: accuracy(4, 6, 1)},
            lowercase_ramq={},
            recall={
                True: recall(gold=5, stock_any=1, canpii_same=4),
                False: recall(gold=8, stock_any=2, canpii_same=6),
            },
            stock_labels=defaultdict(Counter),
            false_positives=["a made-up false positive"],
        )

    monkeypatch.setattr(module, "run_benchmark", fake_run)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "benchmarks").mkdir()
    (tmp_path / "README.md").write_text(README, encoding="utf-8")
    return module


def test_write_fills_the_readme_blocks_and_keeps_the_rest(bench, tmp_path):
    bench.main(["--write"])
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "old figures" not in readme
    assert "| CA_HEALTH_NUMBER | 8 | 0.000 | 0.250 | 0.750 |" in readme
    assert "| CA_HEALTH_NUMBER | 0.75 | 0.60 |" in readme
    assert "1,234 sentences" in readme
    blocks = re.compile(
        r"(<!-- benchmark:(\w+):start -->).*?(<!-- benchmark:\2:end -->)", re.DOTALL
    )
    assert blocks.sub(r"\1\3", readme) == blocks.sub(r"\1\3", README)


def test_readme_precision_range_matches_the_table_it_links_to(bench, tmp_path):
    bench.main(["--write"])
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    # 3 / (3 + 1), with context words. Over every sentence it would be 4 / (4 + 6).
    assert "with context words present, is 0.75 to 0.75" in " ".join(readme.split())


@pytest.mark.parametrize(
    ("name", "other"), [("README.md", "RESULTS.md"), ("benchmarks/RESULTS.md", "README.md")]
)
def test_check_fails_when_a_figure_is_edited_by_hand(bench, tmp_path, name, other, capsys):
    bench.main(["--write"])
    bench.main(["--check"])  # up to date: does not exit

    path = tmp_path / name
    path.write_text(path.read_text(encoding="utf-8").replace("0.750", "0.999"), encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        bench.main(["--check"])
    assert stop.value.code == 1
    message = capsys.readouterr().out
    assert name in message and other not in message
    assert "run_benchmark.py --write" in message


@pytest.mark.parametrize("edge", ["start", "end"])
@pytest.mark.parametrize("fault", ["missing", "duplicated"])
def test_write_stops_when_a_readme_marker_is_missing_or_duplicated(bench, tmp_path, edge, fault):
    readme = tmp_path / "README.md"
    marker = f"<!-- benchmark:recall:{edge} -->"
    if fault == "missing":
        broken = README.replace(marker, "")
    else:
        # A second start above the block, or a second end below it.
        broken = f"{marker}\n{README}" if edge == "start" else f"{README}{marker}\n"
    readme.write_text(broken, encoding="utf-8")
    with pytest.raises(ValueError, match="benchmark:recall"):
        bench.main(["--write"])
    assert readme.read_text(encoding="utf-8") == broken
    assert not (tmp_path / "benchmarks" / "RESULTS.md").exists()


@pytest.mark.parametrize("mode", ["--write", "--check"])
@pytest.mark.parametrize("setting", [("--n", "2"), ("--seed", "1"), ("--threshold", "0.5")])
def test_published_figures_only_come_from_the_default_settings(bench, tmp_path, mode, setting):
    with pytest.raises(SystemExit) as stop:
        bench.main([mode, *setting])
    assert stop.value.code == 2
    assert not (tmp_path / "benchmarks" / "RESULTS.md").exists()


def test_without_a_mode_the_tables_and_errors_are_only_printed(bench, tmp_path, capsys):
    bench.main(["--n", "2", "--show-errors"])
    printed = capsys.readouterr().out
    assert "| CA_HEALTH_NUMBER |" in printed
    assert "a made-up false positive" in printed
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == README
    assert not (tmp_path / "benchmarks" / "RESULTS.md").exists()
