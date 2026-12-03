"""Cost of one solution: every sample in bench/samples on all its tests, --repeat times.

JOBE_URL=http://127.0.0.1:4000 JOBE_API_KEY_FILE=.jobe-key/api_key \
    uv run --project backend python bench/measure_single.py --repeat 20

Jobe's address and key come from the environment, as for the app. See
bench/README.md for the columns.
"""

import argparse
import asyncio
import csv
import math
import os
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.config import Settings
from app.judging.compare import verdict_for
from app.sandbox import get_sandbox
from app.sandbox.base import Limits, Sandbox

BENCH = Path(__file__).resolve().parent
SAMPLES = BENCH / "samples"
LIMITS = Limits(time_ms=1000, memory_mb=256)
LANGS = {".cpp": "cpp", ".py": "python"}
VARIANTS = ("ok", "wa", "tle")
COLUMNS = [
    "task",
    "lang",
    "variant",
    "verdicts",
    "wall_ms_median",
    "wall_ms_p95",
]


@dataclass(frozen=True)
class Sample:
    task: str
    lang: str
    variant: str
    source: str
    stdins: list[str]
    expected: list[str]


@dataclass(frozen=True)
class Run:
    """One run_many of a sample on all its tests."""

    verdicts: list[str]
    wall_ms: int  # the whole run_many, seen from here: Jobe reports no CPU time


def load_samples(root: Path = SAMPLES) -> list[Sample]:
    samples = []
    for task in sorted(p for p in root.iterdir() if p.is_dir()):
        tests = sorted((task / "tests").glob("*.in"))
        stdins = [t.read_text(encoding="utf-8") for t in tests]
        expected = [t.with_suffix(".out").read_text(encoding="utf-8") for t in tests]
        for suffix, lang in LANGS.items():
            for variant in VARIANTS:
                source = task / f"{variant}{suffix}"
                if source.exists():
                    text = source.read_text(encoding="utf-8")
                    samples.append(
                        Sample(task.name, lang, variant, text, stdins, expected)
                    )
    return samples


def as_expected(variant: str, verdicts: list[str]) -> bool:
    """ok: every test OK; wa, tle: only OK and that verdict, at least once."""
    if variant == "ok":
        return set(verdicts) == {"OK"}
    wanted = variant.upper()
    return wanted in verdicts and set(verdicts) <= {"OK", wanted}


def p95(values: list[int]) -> int:
    """Nearest rank: the value 95% of the runs do not exceed."""
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def stats(values: list[int]) -> tuple[str, str]:
    """Median and p95."""
    return str(round(statistics.median(values))), str(p95(values))


def verdict_cell(runs: list[Run]) -> str:
    """Verdict of each test; when the repeats disagree, all of them: OK/TLE."""
    cells = []
    for per_test in zip(*(run.verdicts for run in runs), strict=True):
        cells.append("/".join(dict.fromkeys(per_test)))
    return " ".join(cells)


async def run_once(sandbox: Sandbox, sample: Sample) -> Run:
    started = time.monotonic()
    results = await sandbox.run_many(sample.lang, sample.source, sample.stdins, LIMITS)
    wall_ms = round((time.monotonic() - started) * 1000)
    verdicts = [
        verdict_for(result, expected)
        for result, expected in zip(results, sample.expected, strict=True)
    ]
    return Run(verdicts=verdicts, wall_ms=wall_ms)


def row(sample: Sample, runs: list[Run]) -> dict[str, str]:
    wall = stats([r.wall_ms for r in runs])
    return dict(
        zip(
            COLUMNS,
            [sample.task, sample.lang, sample.variant, verdict_cell(runs)] + [*wall],
            strict=True,
        )
    )


async def measure(sandbox: Sandbox, samples: list[Sample], repeat: int, out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    mismatches = 0
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for sample in samples:
            name = f"{sample.task}/{sample.variant} ({sample.lang})"
            runs = [await run_once(sandbox, sample) for _ in range(repeat)]
            for i, run in enumerate(runs, 1):
                if not as_expected(sample.variant, run.verdicts):
                    mismatches += 1
                    got = " ".join(run.verdicts)
                    print(f"MISMATCH {name}, repeat {i}: {got}", file=sys.stderr)
            line = row(sample, runs)
            writer.writerow(line)
            f.flush()
            print(f"{name}: {line['verdicts']}, wall {line['wall_ms_median']} ms")
    return mismatches


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repeat", type=int, default=20)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")
    # required by Settings; the bench does not touch the database
    os.environ.setdefault("DATABASE_URL", "sqlite://")
    os.environ.setdefault("SECRET_KEY", "bench")
    settings = Settings()
    if not settings.jobe_url:
        parser.error("set JOBE_URL (and JOBE_API_KEY_FILE) in the environment")
    out = args.out or BENCH / "results" / "single-jobe.csv"
    samples = load_samples()
    mismatches = asyncio.run(measure(get_sandbox(settings), samples, args.repeat, out))
    print(f"{len(samples)} samples x {args.repeat} repeats -> {out}")
    if mismatches:
        print(f"{mismatches} runs with an unexpected verdict", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
