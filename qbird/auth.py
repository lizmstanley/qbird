from __future__ import annotations

from typing import Any

from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsSettings

from qbird.core.ebird import EBIRD_API_TOKEN_HEADER

AUTH_CONFIG_NAME = "QBird eBird API Key"
AUTH_METHOD = "APIHeader"
AUTH_CFG_ID_SETTING = "qbird/ebird_auth_cfg_id"


class EbirdAuthStorageError(RuntimeError):
    """Raised when QGIS's encrypted credential store cannot save or read the eBird key."""


class EbirdKeyStore:
    """Stores and retrieves the user's eBird API key in QGIS's encrypted credential store."""

    def __init__(
        self,
        auth_manager: Any | None = None,
        settings: Any | None = None,
    ) -> None:
        self._auth_manager = auth_manager
        self._settings = settings

    def _get_auth_manager(self) -> Any:
        manager = (
            self._auth_manager if self._auth_manager is not None else QgsApplication.authManager()
        )
        if manager is None or manager.isDisabled():
            raise EbirdAuthStorageError(
                "QGIS's encrypted credential store is not available. "
                "Set up a QGIS master password in Settings > Options > Authentication."
            )
        return manager

    def _get_settings(self) -> Any:
        return self._settings if self._settings is not None else QgsSettings()

    def get_key(self) -> str | None:
        """Return the stored eBird API key, or None if no key is configured."""
        settings = self._get_settings()
        cfg_id = settings.value(AUTH_CFG_ID_SETTING, "", type=str)
        if not cfg_id:
            return None

        manager = self._get_auth_manager()
        cfg = QgsAuthMethodConfig()
        loaded = manager.loadAuthenticationConfig(cfg_id, cfg, True)
        if not loaded or not cfg.isValid():
            return None

        key = cfg.config(EBIRD_API_TOKEN_HEADER, "")
        return str(key) if key else None

    def save_key(self, api_key: str) -> str:
        """Store or update the eBird API key in QGIS's encrypted credential store."""
        cleaned = api_key.strip()
        if not cleaned:
            raise EbirdAuthStorageError("Cannot save an empty eBird API key.")

        manager = self._get_auth_manager()
        settings = self._get_settings()
        existing_id = settings.value(AUTH_CFG_ID_SETTING, "", type=str)

        cfg = QgsAuthMethodConfig(AUTH_METHOD)
        cfg.setName(AUTH_CONFIG_NAME)
        cfg.setConfig(EBIRD_API_TOKEN_HEADER, cleaned)

        if existing_id:
            existing_cfg = QgsAuthMethodConfig()
            if manager.loadAuthenticationConfig(existing_id, existing_cfg, False):
                cfg.setId(existing_id)
                if not manager.updateAuthenticationConfig(cfg):
                    raise EbirdAuthStorageError(
                        "Could not update the eBird API key in QGIS's credential store."
                    )
                return str(existing_id)

        if not manager.storeAuthenticationConfig(cfg):
            raise EbirdAuthStorageError(
                "Could not store the eBird API key in QGIS's credential store."
            )

        new_id = str(cfg.id())
        settings.setValue(AUTH_CFG_ID_SETTING, new_id)
        return new_id

    def clear_key(self) -> None:
        """Remove the stored eBird API key from QGIS's encrypted credential store."""
        settings = self._get_settings()
        cfg_id = settings.value(AUTH_CFG_ID_SETTING, "", type=str)
        if cfg_id:
            manager = self._get_auth_manager()
            manager.removeAuthenticationConfig(cfg_id)
        settings.remove(AUTH_CFG_ID_SETTING)

    def has_key(self) -> bool:
        """Return True when an eBird API key is stored."""
        return self.get_key() is not None
