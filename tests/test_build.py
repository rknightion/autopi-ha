"""Check the layout of the ZIP created by the local build recipe."""

import os
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

_JUSTFILE = Path(__file__).resolve().parents[1] / "justfile"


def test_build_zip_has_release_layout(tmp_path: Path) -> None:
    """Build and rebuild a flat ZIP without cache files or removed sources."""
    shutil.copyfile(_JUSTFILE, tmp_path / "justfile")
    integration = tmp_path / "custom_components/autopi"
    files = {"manifest.json", "translations/en.json", "obsolete.py"}
    caches = {
        ".DS_Store",
        "__pycache__/marker",
        "translations/.DS_Store",
        "translations/__pycache__/marker",
        "compiled.pyc",
    }
    for name in files | caches:
        path = integration / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")

    just = shutil.which("just")
    assert just is not None, "just is required to build the integration ZIP"

    def build_and_check(expected: set[str]) -> None:
        subprocess.run(  # noqa: S603 - run the checked-in build recipe in the scratch checkout
            [just, "build"],
            cwd=tmp_path,
            env={"HOME": str(tmp_path), "PATH": os.environ.get("PATH", os.defpath)},
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=10,
        )
        with ZipFile(tmp_path / "dist/autopi.zip") as archive:
            assert "manifest.json" in archive.namelist(), "manifest.json is missing at the ZIP root"
            assert not any("__pycache__/" in name for name in archive.namelist())
            assert {
                entry.filename for entry in archive.infolist() if not entry.is_dir()
            } == expected

    build_and_check(files)
    (integration / "obsolete.py").unlink()
    build_and_check(files - {"obsolete.py"})
