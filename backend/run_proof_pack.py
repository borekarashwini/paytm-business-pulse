#!/usr/bin/env python3
"""Single-command Proof Pack runner and automated report generator for Paytm Business Pulse.

Usage (from backend/):
    python run_proof_pack.py
    python run_proof_pack.py --proof-pack-only

Runs the complete pytest suite (offline, zero live Gemini API calls), measures line/statement
coverage across `app/`, tracks every `@pytest.mark.critical_safety` invariant, prints a
clean executive summary, and writes:
  - proof_pack_reports/proof_pack_report.md
  - proof_pack_reports/proof_pack_report.json
  - proof_pack_reports/junit.xml
  - proof_pack_reports/coverage.json (when pytest-cov is installed)

Exits with code 0 ONLY if zero tests fail and zero critical safety failures occur.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parent
REPORT_DIR = BACKEND_DIR / "proof_pack_reports"

CATEGORY_MARKERS: tuple[tuple[str, str], ...] = (
    ("financial_accuracy", "Financial Accuracy"),
    ("smart_gap_filling", "Smart Gap-Filling"),
    ("statistical_engine", "Statistical Engine"),
    ("agent_safety", "Agent Safety"),
    ("gemini", "Gemini AI Layer"),
    ("database", "Database Integrity"),
)


@dataclass
class TestOutcomeRecord:
    nodeid: str
    outcome: str  # passed | failed | skipped | error
    category: str
    is_critical_safety: bool
    duration_seconds: float = 0.0
    failure_summary: str = ""


@dataclass
class ProofPackReport:
    generated_at_utc: str
    verdict: str  # PASS | FAIL
    total_tests: int
    passed_tests: int
    failed_tests: int
    skipped_tests: int
    error_tests: int
    coverage_pct: float | None
    coverage_status: str
    critical_safety_total: int
    critical_safety_passed: int
    critical_safety_failures_count: int
    critical_safety_failures: list[dict[str, str]] = field(default_factory=list)
    failed_test_details: list[dict[str, str]] = field(default_factory=list)
    category_summary: dict[str, dict[str, int]] = field(default_factory=dict)
    module_coverage: list[dict[str, Any]] = field(default_factory=list)


class ProofPackCollector:
    """Pytest plugin that records exact outcomes, categories, and critical_safety flags."""

    def __init__(self) -> None:
        self._meta: dict[str, tuple[str, bool]] = {}
        self.records: dict[str, TestOutcomeRecord] = {}

    def pytest_collection_modifyitems(self, items: list[Any]) -> None:
        for item in items:
            is_critical = any(True for _ in item.iter_markers(name="critical_safety"))
            category = "Core Integration & Regression Suite"
            for marker_name, label in CATEGORY_MARKERS:
                if any(True for _ in item.iter_markers(name=marker_name)):
                    category = label
                    break
            self._meta[item.nodeid] = (category, is_critical)

    def pytest_runtest_logreport(self, report: Any) -> None:
        nodeid = report.nodeid
        category, is_critical = self._meta.get(
            nodeid, ("Core Integration & Regression Suite", False)
        )

        # Handle setup/teardown errors as errors; call phase captures normal pass/fail/skip
        if report.when == "setup":
            if report.failed:
                self.records[nodeid] = TestOutcomeRecord(
                    nodeid=nodeid,
                    outcome="error",
                    category=category,
                    is_critical_safety=is_critical,
                    duration_seconds=float(getattr(report, "duration", 0.0)),
                    failure_summary=str(report.longreprtext).strip().splitlines()[-1]
                    if getattr(report, "longreprtext", "")
                    else "Setup error",
                )
            elif report.skipped:
                self.records[nodeid] = TestOutcomeRecord(
                    nodeid=nodeid,
                    outcome="skipped",
                    category=category,
                    is_critical_safety=is_critical,
                    duration_seconds=float(getattr(report, "duration", 0.0)),
                )
            return

        if report.when == "call":
            if report.passed:
                outcome = "passed"
                summary = ""
            elif report.skipped:
                outcome = "skipped"
                summary = ""
            else:
                outcome = "failed"
                lines = [
                    ln.strip()
                    for ln in str(getattr(report, "longreprtext", "")).splitlines()
                    if ln.strip()
                ]
                summary = lines[-1] if lines else "Assertion failed"
            self.records[nodeid] = TestOutcomeRecord(
                nodeid=nodeid,
                outcome=outcome,
                category=category,
                is_critical_safety=is_critical,
                duration_seconds=float(getattr(report, "duration", 0.0)),
                failure_summary=summary,
            )
            return

        if report.when == "teardown" and report.failed and nodeid not in self.records:
            self.records[nodeid] = TestOutcomeRecord(
                nodeid=nodeid,
                outcome="error",
                category=category,
                is_critical_safety=is_critical,
                duration_seconds=float(getattr(report, "duration", 0.0)),
                failure_summary="Teardown error",
            )


def load_coverage_summary(coverage_json_path: Path) -> tuple[float | None, str, list[dict[str, Any]]]:
    """Read pytest-cov JSON output if available."""
    if not coverage_json_path.exists():
        return (
            None,
            "Unavailable (install pytest-cov via `pip install -r requirements.txt` to compute line coverage)",
            [],
        )
    try:
        data = json.loads(coverage_json_path.read_text(encoding="utf-8"))
        totals = data.get("totals", {})
        pct = round(float(totals.get("percent_covered", 0.0)), 2)
        covered_lines = int(totals.get("covered_lines", 0))
        num_statements = int(totals.get("num_statements", 0))
        status = f"{pct:.2f}% ({covered_lines}/{num_statements} statements covered)"

        modules: list[dict[str, Any]] = []
        for file_path, info in sorted(data.get("files", {}).items()):
            f_sum = info.get("summary", {})
            modules.append(
                {
                    "file": file_path,
                    "percent_covered": round(float(f_sum.get("percent_covered", 0.0)), 2),
                    "covered_lines": int(f_sum.get("covered_lines", 0)),
                    "num_statements": int(f_sum.get("num_statements", 0)),
                }
            )
        return pct, status, modules
    except Exception as exc:  # pragma: no cover - defensive report parser
        return None, f"Coverage report unreadable ({exc.__class__.__name__})", []


def build_report(
    records: list[TestOutcomeRecord],
    coverage_json_path: Path,
) -> ProofPackReport:
    """Aggregate test records and coverage JSON into a structured ProofPackReport."""
    total = len(records)
    passed = sum(1 for r in records if r.outcome == "passed")
    failed = sum(1 for r in records if r.outcome == "failed")
    skipped = sum(1 for r in records if r.outcome == "skipped")
    errors = sum(1 for r in records if r.outcome == "error")

    critical_records = [r for r in records if r.is_critical_safety]
    critical_passed = sum(1 for r in critical_records if r.outcome == "passed")
    critical_failures = [
        {
            "nodeid": r.nodeid,
            "category": r.category,
            "outcome": r.outcome,
            "reason": r.failure_summary,
        }
        for r in critical_records
        if r.outcome in {"failed", "error"}
    ]
    failed_details = [
        {
            "nodeid": r.nodeid,
            "category": r.category,
            "outcome": r.outcome,
            "critical_safety": "YES" if r.is_critical_safety else "NO",
            "reason": r.failure_summary,
        }
        for r in records
        if r.outcome in {"failed", "error"}
    ]

    cat_summary: dict[str, dict[str, int]] = {}
    for rec in records:
        bucket = cat_summary.setdefault(
            rec.category, {"total": 0, "passed": 0, "failed": 0, "skipped": 0}
        )
        bucket["total"] += 1
        if rec.outcome == "passed":
            bucket["passed"] += 1
        elif rec.outcome == "skipped":
            bucket["skipped"] += 1
        else:
            bucket["failed"] += 1

    cov_pct, cov_status, modules = load_coverage_summary(coverage_json_path)
    verdict = "PASS" if (total > 0 and failed == 0 and errors == 0 and not critical_failures) else "FAIL"

    return ProofPackReport(
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
        verdict=verdict,
        total_tests=total,
        passed_tests=passed,
        failed_tests=failed + errors,
        skipped_tests=skipped,
        error_tests=errors,
        coverage_pct=cov_pct,
        coverage_status=cov_status,
        critical_safety_total=len(critical_records),
        critical_safety_passed=critical_passed,
        critical_safety_failures_count=len(critical_failures),
        critical_safety_failures=critical_failures,
        failed_test_details=failed_details,
        category_summary=cat_summary,
        module_coverage=modules,
    )


def render_markdown_report(report: ProofPackReport) -> str:
    """Generate a judge-ready Markdown Proof Pack Verification Report."""
    lines = [
        "# Paytm Business Pulse — Proof Pack Verification Report",
        "",
        f"- **Generated (UTC):** {report.generated_at_utc}",
        f"- **Overall Verdict:** **{report.verdict}**",
        "",
        "## Executive Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Total tests | {report.total_tests} |",
        f"| Passed tests | {report.passed_tests} |",
        f"| Failed tests | {report.failed_tests} |",
        f"| Skipped tests | {report.skipped_tests} |",
        f"| Coverage | {report.coverage_status} |",
        f"| Critical safety checks | {report.critical_safety_passed}/{report.critical_safety_total} passed |",
        f"| **Critical safety failures** | **{report.critical_safety_failures_count}** |",
        "",
        "## Category Breakdown",
        "",
        "| Proof Pack Domain | Total | Passed | Failed | Skipped |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for category, stats in report.category_summary.items():
        lines.append(
            f"| {category} | {stats['total']} | {stats['passed']} | {stats['failed']} | {stats['skipped']} |"
        )

    lines.extend(["", "## Critical Safety Failures", ""])
    if not report.critical_safety_failures:
        lines.append("None — all critical financial, statistical, agent safety, Gemini, and database invariants passed.")
    else:
        for item in report.critical_safety_failures:
            lines.append(
                f"- **[{item['category']}]** `{item['nodeid']}` ({item['outcome']}): {item['reason']}"
            )

    if report.failed_test_details:
        lines.extend(["", "## All Failed Tests", ""])
        for item in report.failed_test_details:
            lines.append(
                f"- `{item['nodeid']}` [{item['category']}, critical={item['critical_safety']}]: {item['reason']}"
            )

    if report.module_coverage:
        lines.extend(
            [
                "",
                "## Backend Module Coverage (`app/`)",
                "",
                "| Module | Statements | Covered | Coverage % |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for mod in report.module_coverage:
            lines.append(
                f"| `{mod['file']}` | {mod['num_statements']} | {mod['covered_lines']} | {mod['percent_covered']:.2f}% |"
            )

    lines.append("")
    return "\n".join(lines)


def print_console_report(report: ProofPackReport, md_path: Path, json_path: Path) -> None:
    """Print a concise Proof Pack scorecard to stdout."""
    border = "=" * 72
    print(f"\n{border}")
    print("  PAYTM BUSINESS PULSE — PROOF PACK REPORT")
    print(border)
    print(f"  Verdict                  : {report.verdict}")
    print(f"  Total tests              : {report.total_tests}")
    print(f"  Passed tests             : {report.passed_tests}")
    print(f"  Failed tests             : {report.failed_tests}")
    print(f"  Coverage                 : {report.coverage_status}")
    print(
        f"  Critical safety failures : {report.critical_safety_failures_count} "
        f"({report.critical_safety_passed}/{report.critical_safety_total} critical checks passed)"
    )
    print("-" * 72)
    for category, stats in report.category_summary.items():
        status = "PASS" if stats["failed"] == 0 else "FAIL"
        print(
            f"  [{status}] {category:<38} "
            f"{stats['passed']}/{stats['total']} passed"
        )
    if report.critical_safety_failures:
        print("-" * 72)
        print("  CRITICAL SAFETY FAILURES DETECTED:")
        for item in report.critical_safety_failures:
            print(f"    ! {item['nodeid']} -> {item['reason']}")
    print(border)
    print(f"  Markdown report : {md_path}")
    print(f"  JSON report     : {json_path}")
    print(f"{border}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the complete Paytm Business Pulse Proof Pack and generate verification reports."
    )
    parser.add_argument(
        "--proof-pack-only",
        action="store_true",
        help="Run only tests/test_proof_pack.py instead of the complete backend test suite.",
    )
    args = parser.parse_args(argv)

    try:
        import pytest
    except ImportError:
        print(
            "ERROR: pytest is not installed in the active Python environment.\n"
            "Run: pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 2

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    junit_path = REPORT_DIR / "junit.xml"
    coverage_json_path = REPORT_DIR / "coverage.json"
    if coverage_json_path.exists():
        coverage_json_path.unlink()

    target = str(BACKEND_DIR / "tests" / "test_proof_pack.py") if args.proof_pack_only else str(BACKEND_DIR / "tests")
    pytest_args: list[str] = [
        target,
        "-o",
        "junit_family=xunit2",
        f"--junitxml={junit_path}",
    ]

    has_pytest_cov = importlib.util.find_spec("pytest_cov") is not None
    if has_pytest_cov:
        pytest_args.extend(
            [
                "--cov=app",
                f"--cov-report=json:{coverage_json_path}",
                "--cov-report=term-missing",
            ]
        )

    collector = ProofPackCollector()
    exit_code = int(pytest.main(pytest_args, plugins=[collector]))

    report = build_report(list(collector.records.values()), coverage_json_path)
    md_path = REPORT_DIR / "proof_pack_report.md"
    json_path = REPORT_DIR / "proof_pack_report.json"

    md_path.write_text(render_markdown_report(report), encoding="utf-8")
    json_path.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    print_console_report(report, md_path, json_path)

    if exit_code != 0 or report.verdict != "PASS":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
