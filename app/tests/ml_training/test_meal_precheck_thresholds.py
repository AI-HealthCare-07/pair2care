"""ml/meal_precheck_thresholds.py: 잰 사진이 없을 때도 실험 결과를 정리함 (#316 CodeRabbit)."""

import csv
import logging
from pathlib import Path

import pytest

from ml.meal_precheck_thresholds import Measurement, report, write_csv


def test_report_without_measured_photo_logs_counts_only(caplog: pytest.LogCaptureFixture) -> None:
    results = [Measurement("a.jpg", "too_small"), Measurement("b.gif", "format")]
    with caplog.at_level(logging.INFO, logger="ml.meal_precheck_thresholds"):
        report(results)
    assert "잰 사진: 0장" in caplog.text
    assert "백분위" not in caplog.text


def test_write_csv_without_results_writes_header(tmp_path: Path) -> None:
    path = tmp_path / "result.csv"
    write_csv([], path)
    with path.open(encoding="utf-8") as file:
        assert next(csv.reader(file))[:2] == ["path", "status"]
