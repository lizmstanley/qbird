import configparser
import subprocess
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "build-plugin-zip.sh"
METADATA_PATH = REPO_ROOT / "qbird" / "metadata.txt"
LICENSE_PATH = REPO_ROOT / "LICENSE"


def run_build(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed repo script, no user input
        [SCRIPT, *args], capture_output=True, text=True, check=False
    )


def test_builds_zip_with_only_qbird_package_and_license(tmp_path: Path) -> None:
    output = tmp_path / "qbird-1.2.3.zip"
    metadata_before = METADATA_PATH.read_text(encoding="utf-8")

    result = run_build("v1.2.3", str(output))

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    assert METADATA_PATH.read_text(encoding="utf-8") == metadata_before

    with zipfile.ZipFile(output) as zf:
        names = zf.namelist()
        assert names
        assert all(name.startswith("qbird/") for name in names)
        assert "qbird/__init__.py" in names
        assert "qbird/metadata.txt" in names
        assert "qbird/LICENSE" in names
        assert "qbird/icon.svg" in names
        assert not any("__pycache__" in name or name.endswith((".pyc", ".pyo")) for name in names)
        assert "qbird/LICENSE-CC-BY-NC.txt" not in names
        assert "qbird/README.md" not in names

        assert zf.read("qbird/LICENSE") == LICENSE_PATH.read_bytes()

        parser = configparser.ConfigParser()
        parser.read_string(zf.read("qbird/metadata.txt").decode("utf-8"))
        assert parser["general"]["version"] == "1.2.3"


def test_accepts_plain_semver_without_v_prefix(tmp_path: Path) -> None:
    output = tmp_path / "qbird-0.2.0-rc.1.zip"

    result = run_build("0.2.0-rc.1", str(output))

    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(output) as zf:
        parser = configparser.ConfigParser()
        parser.read_string(zf.read("qbird/metadata.txt").decode("utf-8"))
        assert parser["general"]["version"] == "0.2.0-rc.1"


def test_rejects_invalid_version(tmp_path: Path) -> None:
    output = tmp_path / "bad.zip"

    result = run_build("not-a-version", str(output))

    assert result.returncode == 1
    assert "invalid version" in result.stderr
    assert not output.exists()
