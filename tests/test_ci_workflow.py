"""Regression coverage for the required CI check."""

import subprocess
from pathlib import Path

import pytest
import yaml

_WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/tests.yml"


@pytest.mark.parametrize(("result", "expected_exit"), [("success", 0), ("skipped", 1)])
def test_ci_success_requires_dependency_review(result: str, expected_exit: int) -> None:
    """Require consolidated PR metadata (including dependency review) to pass before merge."""
    workflow = yaml.safe_load(_WORKFLOW.read_text())
    pr_meta = workflow["jobs"]["pr-metadata"]
    assert pr_meta["with"]["check-dependency-review"] is True
    gate = workflow["jobs"]["ci-success"]
    assert "pr-metadata" in gate["needs"], "ci-success must wait for pr-metadata"

    step = next(
        step for step in gate["steps"] if step["name"] == "Fail if a pull request check did not run"
    )
    assert step["env"]["PR_METADATA"] == "${{ needs.pr-metadata.result }}"
    completed = subprocess.run(  # noqa: S603
        ["/bin/bash", "-e", "-c", step["run"]],
        env={
            "AC_EVIDENCE": "success",
            "PR_METADATA": result,
        },
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert completed.returncode == expected_exit, completed.stdout + completed.stderr
