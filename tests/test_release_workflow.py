"""Regression and contract coverage for the release workflow."""

import os
import re
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

import yaml

_WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/release-please.yml"
_SHA_PIN_RE = re.compile(r"^[^@]+@[0-9a-f]{40}$")


def test_release_workflow_provenance_permissions_and_pins() -> None:
    """Scope provenance permissions to upload-assets and pin every action by SHA."""
    workflow = yaml.safe_load(_WORKFLOW.read_text())

    assert workflow["permissions"] == {"contents": "read"}

    release_job = workflow["jobs"]["release-please"]
    assert "attestations" not in release_job["permissions"]

    upload_job = workflow["jobs"]["upload-assets"]
    assert upload_job["permissions"] == {
        "contents": "write",
        "id-token": "write",
        "attestations": "write",
    }

    for job in workflow["jobs"].values():
        for step in job["steps"]:
            uses = step.get("uses")
            if uses is not None:
                assert _SHA_PIN_RE.match(uses), f"Action {uses!r} must be pinned to a 40-char SHA"

    checkout_step = next(
        step
        for step in upload_job["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout@")
    )
    assert checkout_step["with"].get("ref") == (
        "refs/tags/${{ needs.release-please.outputs.tag_name }}"
    ), "Release assets must be built from the release tag"
    assert checkout_step["with"]["persist-credentials"] is False

    attest_step = next(
        step
        for step in upload_job["steps"]
        if str(step.get("uses", "")).startswith("actions/attest-build-provenance@")
    )
    assert attest_step["with"]["subject-path"] == "autopi.zip"


def test_release_upload_assets_builds_zip_checksum_and_bundle(tmp_path: Path) -> None:
    """Build the flat HACS zip, generate its checksum, and upload the provenance bundle."""
    workflow = yaml.safe_load(_WORKFLOW.read_text())
    steps = workflow["jobs"]["upload-assets"]["steps"]
    create_zip_script = next(
        step["run"] for step in steps if step.get("name") == "Create integration zip"
    )
    upload_script = next(
        step["run"] for step in steps if step.get("name") == "Upload release assets"
    )

    integration = tmp_path / "custom_components/autopi"
    (integration / "translations").mkdir(parents=True)
    (integration / "manifest.json").write_text('{"domain": "autopi"}\n')
    (integration / "translations/en.json").write_text("{}\n")
    (integration / "__pycache__").mkdir()
    (integration / "__pycache__/cached.pyc").write_text("ignored")
    (integration / ".DS_Store").write_text("ignored")

    bundle_src = tmp_path / "runner-temp-bundle.jsonl"
    bundle_src.write_text('{"_type":"https://in-toto.io/Statement/v1"}\n')

    uploaded_log = tmp_path / "uploaded_args.txt"
    gh = tmp_path / "gh"
    gh.write_text(
        """#!/bin/bash
set -euo pipefail
printf '%s\\n' "$*" > uploaded_args.txt
"""
    )
    gh.chmod(0o700)

    env = {
        "HOME": str(tmp_path),
        "PATH": f"{tmp_path}{os.pathsep}{os.environ.get('PATH', os.defpath)}",
        "GITHUB_WORKSPACE": str(tmp_path),
        "NEEDS_RELEASE_PLEASE_OUTPUTS_VERSION": "0.11.2",
        "NEEDS_RELEASE_PLEASE_OUTPUTS_TAG_NAME": "v0.11.2",
        "BUNDLE_PATH": str(bundle_src),
    }

    subprocess.run(  # noqa: S603
        ["/bin/bash", "-e", "-c", create_zip_script],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=10,
    )

    zip_path = tmp_path / "autopi.zip"
    sha_path = tmp_path / "autopi.zip.sha256"
    assert zip_path.is_file()
    assert sha_path.is_file()

    with ZipFile(zip_path) as archive:
        names = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
    assert names == {"manifest.json", "translations/en.json"}

    assert sha_path.read_text().strip().endswith("  autopi.zip")
    sha256sum = shutil.which("sha256sum")
    assert sha256sum is not None, "sha256sum is required to verify the release checksum"
    subprocess.run(  # noqa: S603
        [sha256sum, "-c", sha_path.name],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=10,
    )

    subprocess.run(  # noqa: S603
        ["/bin/bash", "-e", "-c", upload_script],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=10,
    )

    bundle_dest = tmp_path / "autopi.zip.intoto.jsonl"  # codespell:ignore intoto
    assert bundle_dest.read_text() == bundle_src.read_text()
    assert uploaded_log.read_text().strip() == (
        # codespell:ignore-next-line intoto
        "release upload v0.11.2 autopi.zip autopi.zip.sha256 autopi.zip.intoto.jsonl --clobber"
    )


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
