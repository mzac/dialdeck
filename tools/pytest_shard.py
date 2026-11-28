"""Print the pytest files of shard I of N (greedy balance by number of test functions), for the CI backend matrix.

    pytest -q $(python tools/pytest_shard.py 1 3)

Files are split deterministically, so every file lands in exactly one shard and a new test file is picked up
automatically. Rebalance by weighting a slow file in WEIGHT after reading `--durations` in the CI log.
"""

import re
import sys
from pathlib import Path

WEIGHT: dict[str, float] = {}  # file name -> multiplier, e.g. {"test_ops.py": 2.0} for a file whose tests are slow


def main(i: int, n: int) -> None:
    files = sorted(Path(__file__).resolve().parent.parent.joinpath("tests").glob("test_*.py"))
    cost = {f: len(re.findall(r"(?m)^\s*(?:async )?def test_", f.read_text())) * WEIGHT.get(f.name, 1.0) for f in files}
    bins: list[list[Path]] = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(files, key=lambda f: (-cost[f], f.name)):
        k = load.index(min(load))
        bins[k].append(f)
        load[k] += cost[f]
    print(" ".join(f"tests/{f.name}" for f in sorted(bins[i - 1])))


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]))
