"""Encode only whole-suite line coverage in the CI artifact name."""

from __future__ import annotations

import json
from pathlib import Path


def basis_points(covered: int, total: int) -> str:
    if type(covered) is not int or type(total) is not int or not 0 <= covered <= total:
        raise ValueError("Invalid coverage counts")
    return str(round(10000 * covered / total)) if total else "na"


def metrics(directory: Path) -> str:
    js = json.loads((directory / "js/coverage-summary.json").read_text())["total"]["lines"]
    py = json.loads((directory / "py.json").read_text())["totals"]
    return "_".join(
        (
            basis_points(js["covered"], js["total"]),
            basis_points(py["covered_lines"], py["num_statements"]),
        )
    )


if __name__ == "__main__":
    print(metrics(Path("coverage")))
