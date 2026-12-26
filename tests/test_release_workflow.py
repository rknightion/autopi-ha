"""Regression coverage for the release notes workflow step."""

import os
import subprocess
from pathlib import Path

import yaml

_WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/release-please.yml"


def test_release_notes_installation_is_idempotent(tmp_path: Path) -> None:
    """Preserve the original notes and add one section for the flat release ZIP."""
    workflow = yaml.safe_load(_WORKFLOW.read_text())
    steps = workflow["jobs"]["upload-assets"]["steps"]
    script = next(step["run"] for step in steps if step.get("name") == "Comment on release")

    original = "## Changes\n\n- Keep `## Installation` when it appears in running text.\n"
    body = tmp_path / "body.md"
    body.write_text(original)
    gh = tmp_path / "gh"
    gh.write_text(
        """#!/bin/bash
set -euo pipefail
case "$*" in
    "release view v0.0.1 --json body -q .body")
        cat body.md
        printf '\\n'
        ;;
    "release edit v0.0.1 --notes-file "*) cp "$5" body.md ;;
    *) printf 'Unexpected gh arguments: %s\\n' "$*" >&2; exit 1 ;;
esac
"""
    )
    gh.chmod(0o700)
    env = {
        "HOME": str(tmp_path),
        "PATH": f"{tmp_path}{os.pathsep}{os.defpath}",
        "NEEDS_RELEASE_PLEASE_OUTPUTS_TAG_NAME": "v0.0.1",
    }

    def run_step() -> str:
        # Run the checked-in shell step with the fake gh and no inherited credentials.
        subprocess.run(  # noqa: S603
            ["/bin/bash", "-e", "-c", script],
            cwd=tmp_path,
            env=env,
            check=True,
            timeout=10,
        )
        return body.read_text()

    first_body = run_step()
    rerun_body = run_step()

    assert rerun_body == first_body, "Rerunning the notes step changed the release body"
    assert rerun_body.startswith(original)
    assert rerun_body.splitlines().count("## Installation") == 1
    installation = rerun_body.partition("\n## Installation\n")[2]
    assert "`autopi.zip`" in installation
    assert "`custom_components/autopi/`" in installation
