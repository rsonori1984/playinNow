"""Diálogo de escolha do modo e painel de controle do modo "somente OBS"."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from providers import Track, display_name, player_labels
from version import __version__
from window import (
    Poller,
    ensure_system_tray,
    idle_text,
    register_window,
    warn_source_unavailable,
)

MODE_OPTIONS = (
    ("window", "Janela principal", "Só a janela flutuante com a música que está tocando."),
    ("obs", "Somente OBS", "Sem janela principal: abre o servidor web para o OBS e um painel pequeno com o link."),
    ("both", "Janela principal e OBS", "A janela flutuante e o servidor web para o OBS."),
)


class ModeDialog(QDialog):
    """Pergunta como o app deve rodar. Pré-seleciona a última escolha."""

    def __init__(self, current: str | None = None) -> None:
        super().__init__()
        self.setWindowTitle(f"playinNow {__version__}")
        layout = QVBoxLayout(self)
        title = QLabel("Como você quer usar o playinNow?")
        title.setStyleSheet("font-size:15px; font-weight:600;")
        layout.addWidget(title)

        self._group = QButtonGroup(self)
        self._buttons: dict[str, QRadioButton] = {}
        for key, label, hint in MODE_OPTIONS:
            radio = QRadioButton(label)
            radio.setStyleSheet("font-weight:600; margin-top:8px;")
            note = QLabel(hint)
            note.setWordWrap(True)
            note.setStyleSheet("color:gray; margin-left:22px;")
            self._group.addButton(radio)
            self._buttons[key] = radio
            layout.addWidget(radio)
            layout.addWidget(note)
        self._buttons[current if current in self._buttons else "both"].setChecked(True)

        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        box.button(QDialogButtonBox.Ok).setText("Iniciar")
        box.button(QDialogButtonBox.Cancel).setText("Sair")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addSpacing(8)
        layout.addWidget(box)
        self.setMinimumWidth(420)

    def mode(self) -> str:
        return next(key for key, radio in self._buttons.items() if radio.isChecked())


class ControlWindow(QWidget):
    """Janela pequena do modo "somente OBS": link, fonte de áudio, estado e sair."""

    def __init__(
        self,
        state,
        url: str,
        selected_player: str | None = None,
        album_lookup: bool = True,
        settings=None,
    ) -> None:
        super().__init__()
        self.state = state
        self._settings = settings
        self._selected_player = selected_player
        self._players: list[str] = []
        self._missing: str | None = None
        self._track: Track | None = None
        self._source_state_seen = False
        self._notice = None
        self.setWindowTitle(f"playinNow {__version__} – OBS")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        head = QLabel("Servidor para o OBS ativo")
        head.setStyleSheet("font-size:15px; font-weight:600;")
        layout.addWidget(head)

        row = QHBoxLayout()
        self.url = QLineEdit(url)
        self.url.setReadOnly(True)
        copy = QPushButton("Copiar")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.url.text()))
        row.addWidget(self.url, 1)
        row.addWidget(copy)
        layout.addLayout(row)

        hint = QLabel("No OBS: Fontes > + > Navegador, cole o link, largura 620 e altura 220.")
        hint.setStyleSheet("color:gray;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addSpacing(6)
        layout.addWidget(QLabel("Fonte de áudio"))
        self.combo = QComboBox()
        self.combo.activated.connect(self._on_activated)
        layout.addWidget(self.combo)
        self._refill_combo()

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addSpacing(6)
        layout.addWidget(self.status)
        self._show_idle()

        self.minimize_to_tray = QCheckBox("Minimizar para a bandeja ao fechar")
        self.minimize_to_tray.setChecked(
            bool(self._settings and self._settings.minimize_to_tray)
        )
        self.minimize_to_tray.toggled.connect(self._set_minimize_to_tray)
        layout.addWidget(self.minimize_to_tray)

        buttons = QHBoxLayout()
        refresh_button = QPushButton("Atualizar capa e cores")
        refresh_button.clicked.connect(self.refresh)
        quit_button = QPushButton("Sair")
        quit_button.clicked.connect(self.close)
        buttons.addWidget(refresh_button)
        buttons.addStretch()
        buttons.addWidget(quit_button)
        layout.addLayout(buttons)

        self.poller = Poller(selected_player, album_lookup)
        self.poller.changed.connect(self.on_track)
        self.poller.error.connect(lambda msg: self.status.setText(f"Erro: {msg}"))
        self.poller.players_changed.connect(self.on_players_changed)
        self.poller.source_state.connect(self.on_source_state)
        self.poller.start()
        register_window(self)

    # ---- dados ----
    def on_track(self, t: Track | None) -> None:
        self._track = t
        if self.state is not None:
            self.state.update(t)
        if t is None:
            self._show_idle()
        else:
            icon = "▶" if t.playing else "⏸"
            self.status.setText(f"{icon}  {t.artist} – {t.title}")

    def _show_idle(self) -> None:
        title, subtitle = idle_text(self._missing)
        self.status.setText(f"{title}. {subtitle}" if self._missing else title)

    def on_players_changed(self, players: list[str]) -> None:
        self._players = players
        self._refill_combo()

    def on_source_state(self, name: str | None, available: bool) -> None:
        first = not self._source_state_seen
        self._source_state_seen = True
        self._missing = name if (name and not available) else None
        if name and available:
            self._selected_player = name
        if self._missing and first:
            self._notice = warn_source_unavailable(self._missing)
        self._refill_combo()
        if self._track is None:
            self._show_idle()

    # ---- fonte de áudio ----
    def _refill_combo(self) -> None:
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Automático", None)
        for label, player in player_labels(self._players):
            self.combo.addItem(label, player)
        selected = self._selected_player
        if selected and self.combo.findData(selected) < 0:  # escolhida, mas fechada
            self.combo.addItem(f"{display_name(selected)} (indisponível)", selected)
        self.combo.setCurrentIndex(max(0, self.combo.findData(selected)))
        self.combo.blockSignals(False)

    def refresh(self) -> None:
        """Releitura forçada da capa (e do overlay do OBS)."""
        self.poller.refresh()
        if self.state is not None:
            self.state.refresh()

    def _on_activated(self, index: int) -> None:
        player = self.combo.itemData(index)
        self._selected_player = player
        self.poller.select_player(player)
        if self._settings is not None:
            self._settings.player = player

    def _set_minimize_to_tray(self, enabled: bool) -> None:
        if self._settings is not None:
            self._settings.minimize_to_tray = enabled

    def closeEvent(self, e) -> None:
        app = QApplication.instance()
        if app is not None and getattr(app, "_playinnow_quitting", False):
            self.poller.requestInterruption()
            self.poller.wait(2000)
            super().closeEvent(e)
            return
        if self._settings is not None and self._settings.minimize_to_tray:
            ensure_system_tray(self)
            self.hide()
            e.ignore()
            return
        if app is not None:
            app.setQuitOnLastWindowClosed(True)
        self.poller.requestInterruption()
        self.poller.wait(2000)
        super().closeEvent(e)
