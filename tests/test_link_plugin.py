import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "link-plugin.sh"
PLUGIN_SOURCE = REPO_ROOT / "cbc_circles"


def run_link(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed repo script, no user input
        [SCRIPT, *args], env=env, capture_output=True, text=True, check=False
    )


def env_with_plugins_dir(plugins_dir: Path) -> dict[str, str]:
    return {**os.environ, "QGIS_PLUGINS_DIR": str(plugins_dir)}


def env_with_home(home: Path) -> dict[str, str]:
    env = {**os.environ, "HOME": str(home)}
    env.pop("QGIS_PLUGINS_DIR", None)
    env.pop("XDG_DATA_HOME", None)
    return env


def test_links_into_the_named_profile_under_home(tmp_path: Path) -> None:
    result = run_link(env_with_home(tmp_path), "myprofile")

    assert result.returncode == 0, result.stderr
    link = tmp_path / ".local/share/QGIS/QGIS3/profiles/myprofile/python/plugins/cbc_circles"
    assert link.resolve() == PLUGIN_SOURCE


def test_links_under_xdg_data_home_when_set(tmp_path: Path) -> None:
    env = {**env_with_home(tmp_path / "home"), "XDG_DATA_HOME": str(tmp_path / "data")}

    result = run_link(env)

    assert result.returncode == 0, result.stderr
    link = tmp_path / "data/QGIS/QGIS3/profiles/default/python/plugins/cbc_circles"
    assert link.resolve() == PLUGIN_SOURCE


def test_relinking_replaces_an_existing_symlink(tmp_path: Path) -> None:
    old = tmp_path / "old"
    old.mkdir()
    (tmp_path / "cbc_circles").symlink_to(old)

    result = run_link(env_with_plugins_dir(tmp_path))

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "cbc_circles").resolve() == PLUGIN_SOURCE
    assert not (old / "cbc_circles").exists()


def test_refuses_to_replace_a_real_plugin_directory(tmp_path: Path) -> None:
    installed = tmp_path / "cbc_circles"
    installed.mkdir()

    result = run_link(env_with_plugins_dir(tmp_path))

    assert result.returncode == 1
    assert "is not a symlink" in result.stderr
    assert installed.is_dir() and not installed.is_symlink()
