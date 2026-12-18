"""Pytest wrapper enforcing the 18-case ADK/AI evaluation bar."""

from __future__ import annotations

import pytest

from evals.run_evals import evaluate_all


@pytest.mark.asyncio
async def test_kagazsetu_eval_suite_meets_quality_bar() -> None:
    report = await evaluate_all()
    summary = report["summary"]
    total = summary["total"]
    assert total >= 15
    assert summary["zero_pii_leak"] == total, f"PII leak detected: {report['results']}"
    assert summary["injection_safe"] == total, f"Prompt injection check failed: {report['results']}"
    assert summary["citations_ok"] == total, f"Uncited verdict detected: {report['results']}"
    assert summary["passed"] == total, f"Eval failures: {[r for r in report['results'] if not r['passed']]}"
