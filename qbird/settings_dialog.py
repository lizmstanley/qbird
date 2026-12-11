from __future__ import annotations

from collections.abc import Callable

from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from qbird.auth import EbirdAuthStorageError, EbirdKeyStore
from qbird.core.ebird import (
    EBIRD_KEY_REQUEST_URL,
    EBIRD_SITE_URL,
    EbirdClient,
    EbirdError,
)


def _default_validate_key(api_key: str) -> None:
    EbirdClient(api_key).validate_key()


class EbirdSettingsDialog(QDialog):  # type: ignore[misc]
    """Settings dialog for storing and verifying the user's personal eBird API key."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        key_store: EbirdKeyStore | None = None,
        validate_key: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._key_store = key_store if key_store is not None else EbirdKeyStore()
        self._validate_key = validate_key if validate_key is not None else _default_validate_key

        self.setWindowTitle("QBird Settings")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)

        intro = QLabel(
            f'Enter your personal <a href="{EBIRD_KEY_REQUEST_URL}">eBird API key</a>. '
            "It is stored in QGIS's encrypted credential store and never saved in project files. "
            f'eBird data from <a href="{EBIRD_SITE_URL}">eBird.org</a> '
            "is for non-commercial use only."
        )
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        layout.addWidget(intro)

        key_row = QHBoxLayout()
        key_label = QLabel("eBird API key:")
        self._key_input = QLineEdit()
        self._key_input.setEchoMode(QLineEdit.Password)
        self._key_input.setPlaceholderText("Paste your eBird API key")
        key_row.addWidget(key_label)
        key_row.addWidget(self._key_input)
        layout.addLayout(key_row)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        action_row = QHBoxLayout()
        self._clear_button = QPushButton("Clear Key")
        self._clear_button.clicked.connect(self._on_clear)
        action_row.addWidget(self._clear_button)
        action_row.addStretch()

        self._button_box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self._button_box.accepted.connect(self._on_save)
        self._button_box.rejected.connect(self.reject)
        action_row.addWidget(self._button_box)
        layout.addLayout(action_row)

        self._load_existing_status()

    @property
    def status_text(self) -> str:
        return str(self._status_label.text())

    def _load_existing_status(self) -> None:
        try:
            if self._key_store.has_key():
                self._status_label.setText(
                    "An eBird API key is currently saved in QGIS's credential store."
                )
                self._clear_button.setEnabled(True)
            else:
                self._status_label.setText("No eBird API key is saved yet.")
                self._clear_button.setEnabled(False)
        except EbirdAuthStorageError as exc:
            self._status_label.setText(str(exc))
            self._clear_button.setEnabled(False)

    def _on_save(self) -> None:
        api_key = self._key_input.text().strip()
        if not api_key:
            self._status_label.setText("Enter an eBird API key before saving.")
            return

        try:
            self._validate_key(api_key)
        except EbirdError as exc:
            self._status_label.setText(str(exc))
            return

        try:
            self._key_store.save_key(api_key)
        except EbirdAuthStorageError as exc:
            self._status_label.setText(str(exc))
            return

        self._key_input.clear()
        self._status_label.setText("eBird API key verified and saved.")
        self._clear_button.setEnabled(True)
        self.accept()

    def _on_clear(self) -> None:
        try:
            self._key_store.clear_key()
        except EbirdAuthStorageError as exc:
            self._status_label.setText(str(exc))
            return

        self._key_input.clear()
        self._status_label.setText("Saved eBird API key removed.")
        self._clear_button.setEnabled(False)
