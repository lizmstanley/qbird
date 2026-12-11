from __future__ import annotations

from typing import Any

import pytest
from qgis.core import QgsAuthMethodConfig
from qgis.PyQt.QtWidgets import QDialog, QLineEdit

from qbird.auth import AUTH_CFG_ID_SETTING, EbirdAuthStorageError, EbirdKeyStore
from qbird.core.ebird import EBIRD_API_TOKEN_HEADER, EbirdKeyRejectedError
from qbird.settings_dialog import EbirdSettingsDialog


class _FakeAuthManager:
    def __init__(self, *, disabled: bool = False) -> None:
        self._disabled = disabled
        self._configs: dict[str, tuple[str, str, dict[str, str]]] = {}
        self._counter = 0

    def isDisabled(self) -> bool:
        return self._disabled

    def storeAuthenticationConfig(self, cfg: QgsAuthMethodConfig) -> bool:
        self._counter += 1
        cfg_id = f"cfg{self._counter:04d}"
        cfg.setId(cfg_id)
        self._configs[cfg_id] = (cfg.method(), cfg.name(), dict(cfg.configMap()))
        return True

    def updateAuthenticationConfig(self, cfg: QgsAuthMethodConfig) -> bool:
        cfg_id = cfg.id()
        if cfg_id not in self._configs:
            return False
        self._configs[cfg_id] = (cfg.method(), cfg.name(), dict(cfg.configMap()))
        return True

    def loadAuthenticationConfig(self, cfg_id: str, cfg: QgsAuthMethodConfig, full: bool) -> bool:
        if cfg_id not in self._configs:
            return False
        method, name, config_map = self._configs[cfg_id]
        cfg.setId(cfg_id)
        cfg.setMethod(method)
        cfg.setName(name)
        if full:
            cfg.setConfigMap(config_map)
        return True

    def removeAuthenticationConfig(self, cfg_id: str) -> bool:
        return self._configs.pop(cfg_id, None) is not None


class _FakeSettings:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def value(self, key: str, default: Any = None, type: type | None = None) -> Any:
        val = self.data.get(key, default)
        if type is not None and val is not None:
            return type(val)
        return val

    def setValue(self, key: str, value: Any) -> None:
        self.data[key] = value

    def remove(self, key: str) -> None:
        self.data.pop(key, None)


def test_key_store_saves_updates_and_clears_without_storing_key_in_settings() -> None:
    auth_mgr = _FakeAuthManager()
    settings = _FakeSettings()
    store = EbirdKeyStore(auth_manager=auth_mgr, settings=settings)

    assert store.get_key() is None
    assert not store.has_key()

    api_key = "my-personal-ebird-key"
    cfg_id = store.save_key(api_key)

    assert settings.data[AUTH_CFG_ID_SETTING] == cfg_id
    assert api_key not in str(settings.data)
    assert store.get_key() == api_key
    assert store.has_key()

    updated_key = "my-rotated-ebird-key"
    updated_id = store.save_key(updated_key)
    assert updated_id == cfg_id
    assert store.get_key() == updated_key
    assert auth_mgr._configs[cfg_id][2][EBIRD_API_TOKEN_HEADER] == updated_key

    store.clear_key()
    assert store.get_key() is None
    assert AUTH_CFG_ID_SETTING not in settings.data


def test_key_store_raises_when_auth_manager_disabled() -> None:
    store = EbirdKeyStore(
        auth_manager=_FakeAuthManager(disabled=True),
        settings=_FakeSettings(),
    )
    with pytest.raises(EbirdAuthStorageError):
        store.save_key("some-key")


def test_settings_dialog_masks_input_validates_and_saves() -> None:
    store = EbirdKeyStore(auth_manager=_FakeAuthManager(), settings=_FakeSettings())
    validated: list[str] = []

    dialog = EbirdSettingsDialog(key_store=store, validate_key=validated.append)
    assert dialog._key_input.echoMode() == QLineEdit.Password

    dialog._key_input.setText("valid-ebird-key")
    dialog._on_save()

    assert validated == ["valid-ebird-key"]
    assert store.get_key() == "valid-ebird-key"
    assert dialog.result() == QDialog.Accepted
    assert "valid-ebird-key" not in dialog.status_text


def test_settings_dialog_shows_error_on_rejected_key_without_saving_or_leaking() -> None:
    store = EbirdKeyStore(auth_manager=_FakeAuthManager(), settings=_FakeSettings())
    api_key = "rejected-ebird-key"

    def reject_key(_: str) -> None:
        raise EbirdKeyRejectedError("eBird rejected the API key.")

    dialog = EbirdSettingsDialog(key_store=store, validate_key=reject_key)
    dialog._key_input.setText(api_key)
    dialog._on_save()

    assert store.get_key() is None
    assert "rejected" in dialog.status_text.lower()
    assert api_key not in dialog.status_text


def test_settings_dialog_clears_saved_key() -> None:
    store = EbirdKeyStore(auth_manager=_FakeAuthManager(), settings=_FakeSettings())
    store.save_key("saved-key")

    dialog = EbirdSettingsDialog(key_store=store, validate_key=lambda _: None)
    assert dialog._clear_button.isEnabled()

    dialog._on_clear()
    assert store.get_key() is None
    assert not dialog._clear_button.isEnabled()
