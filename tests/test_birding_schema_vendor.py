import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR_PY_DIR = ROOT / "qbird" / "core" / "birding_schema"
VENDOR_CASES_DIR = ROOT / "tests" / "fixtures" / "birding_schema"
MANIFEST_PATH = VENDOR_PY_DIR / "MANIFEST.json"
CORE_DIR = ROOT / "qbird" / "core"

FORBIDDEN_CORE_IMPORTS = ("qgis", "PyQt5", "PyQt6")


def test_vendored_birding_schema_matches_manifest() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["repo"] == "lizmstanley/birding-schema"
    assert manifest["tag"] == "v0.1.0"

    expected: dict[str, str] = manifest["files"]
    actual: dict[str, str] = {}
    for base in (VENDOR_PY_DIR, VENDOR_CASES_DIR):
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path == MANIFEST_PATH or "__pycache__" in path.parts:
                continue
            rel = path.relative_to(ROOT).as_posix()
            actual[rel] = hashlib.sha256(path.read_bytes()).hexdigest()

    assert actual == expected


def test_qbird_core_has_no_qgis_or_pyqt_imports() -> None:
    for path in sorted(CORE_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    assert top not in FORBIDDEN_CORE_IMPORTS, f"{path} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                assert top not in FORBIDDEN_CORE_IMPORTS, f"{path} imports from {node.module}"
