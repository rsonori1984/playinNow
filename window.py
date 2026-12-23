"""Janela flutuante (PySide6). Iniciada por main.py."""
from __future__ import annotations

import sys
import time
from threading import Lock

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from album_lookup import AlbumLookup
from providers import Track, display_name, make_provider, player_labels
from version import __version__

COVER = 168
RADIUS = 22
WINDOWS_MESSAGE_FILTER_CANCELLED = -2147418110

def register_window(window: QWidget) -> None:
    app = QApplication.instance()
    if app is None:
        return
    windows = getattr(app, "_playinnow_windows", None)
    if windows is None:
        windows = []
        app._playinnow_windows = windows
        app.aboutToQuit.connect(stop_playinnow_workers)
    if window not in windows:
        windows.append(window)


def stop_playinnow_workers() -> None:
    app = QApplication.instance()
    if app is None:
        return
    for window in getattr(app, "_playinnow_windows", []):
        poller = getattr(window, "poller", None)
        if poller is not None and poller.isRunning():
            poller.requestInterruption()
            poller.wait(3000)


def quit_application() -> None:
    app = QApplication.instance()
    if app is not None:
        app._playinnow_quitting = True
    stop_playinnow_workers()
    if app is not None:
        app.quit()


def ensure_system_tray(window: QWidget) -> QSystemTrayIcon:
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    tray = getattr(app, "_playinnow_tray", None)
    if isinstance(tray, QSystemTrayIcon):
        return tray

    tray = QSystemTrayIcon(app)
    tray.setIcon(app.windowIcon())
    tray.setToolTip("playinNow")
    menu = QMenu()
    restore = menu.addAction("Abrir playinNow")
    restore.triggered.connect(lambda: _restore_window(window))
    minimize = menu.addAction("Minimizar para a bandeja ao fechar")
    minimize.setCheckable(True)
    settings = getattr(window, "_settings", None)
    minimize.setChecked(bool(settings and settings.minimize_to_tray))
    minimize.toggled.connect(
        lambda enabled: setattr(settings, "minimize_to_tray", enabled)
        if settings is not None
        else None
    )
    menu.addSeparator()
    quit_action = menu.addAction("Encerrar aplicativo")
    quit_action.triggered.connect(quit_application)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: _restore_window(window)
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick)
        else None
    )
    tray.show()
    app._playinnow_tray = tray
    return tray


def _restore_window(window: QWidget) -> None:
    window.show()
    window.raise_()
    window.activateWindow()


def fmt_time(s: float) -> str:
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


def rounded_cover(pix: QPixmap, size: int, radius: int) -> QPixmap:
    pix = pix.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    x = (pix.width() - size) // 2
    y = (pix.height() - size) // 2
    pix = pix.copy(x, y, size, size)
    out = QPixmap(size, size)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pix)
    p.end()
    return out


def accent_from(pix: QPixmap) -> QColor:
    c = pix.toImage().scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
    h, s, l, _ = c.getHsl()
    c.setHsl(max(h, 0), min(255, s + 40), max(l, 150))
    return c


def idle_text(missing: str | None) -> tuple[str, str]:
    """Título e subtítulo quando não há faixa (ou quando a fonte escolhida não está aberta)."""
    if missing:
        return "Fonte indisponível", f"{display_name(missing)} não está aberto. Escolha outra fonte no menu."
    return "Nada tocando", "Toque algo no Spotify, YouTube, VLC…"


def warn_source_unavailable(name: str) -> QMessageBox:
    """Aviso não bloqueante: a leitura continua e volta sozinha quando o app abrir."""
    box = QMessageBox(
        QMessageBox.Warning,
        "Fonte indisponível",
        f"A última fonte de áudio usada ({display_name(name)}) não está disponível agora.\n\n"
        "Abra o app e a leitura volta sozinha, ou escolha outra fonte de áudio.",
        QMessageBox.Ok,
    )
    box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    box.setAttribute(Qt.WA_DeleteOnClose)
    box.show()
    return box


class Poller(QThread):
    changed = Signal(object)  # Track | None
    error = Signal(str)
    players_changed = Signal(object)
    source_state = Signal(object, bool)  # (fonte escolhida | None, disponível?)

    def __init__(self, selected_player: str | None = None, album_lookup: bool = True) -> None:
        super().__init__()
        self._selection_lock = Lock()
        self._selected_player = selected_player
        self._lookup = AlbumLookup() if album_lookup else None
        self._last_source_state = None
        self._last_identity = None
        self._refresh_requested = False

    def select_player(self, player: str | None) -> None:
        with self._selection_lock:
            self._selected_player = player

    def refresh(self) -> None:
        """Pede ao loop de leitura para descartar capa e álbum guardados."""
        self._refresh_requested = True

    def run(self) -> None:
        try:
            provider = make_provider()
        except Exception as e:  # noqa: BLE001
            self.error.emit(str(e))
            return
        known_players: list[str] = []
        while not self.isInterruptionRequested():
            try:
                if self._refresh_requested:
                    self._refresh_requested = False
                    provider.refresh()
                    if self._lookup is not None:
                        self._lookup.clear()
                players = provider.list_players()
                if players != known_players:
                    known_players = players
                    self.players_changed.emit(players)
                with self._selection_lock:
                    selected_player = self._selected_player
                    available = True
                    if selected_player:
                        resolved = provider.resolve_player(selected_player, players)
                        available = resolved is not None
                        if resolved and resolved != selected_player:
                            selected_player = self._selected_player = resolved
                if (selected_player, available) != self._last_source_state:
                    self._last_source_state = (selected_player, available)
                    self.source_state.emit(selected_player, available)
                track = provider.get(selected_player, players)
                identity = (track.title, track.artist) if track else None
                if identity != self._last_identity:
                    # faixa trocou/terminou: descarta capa e álbum guardados, nada velho passa adiante
                    self._last_identity = identity
                    provider.refresh()
                    if self._lookup is not None:
                        self._lookup.clear()
                if self._lookup is not None:
                    track = self._lookup.enrich(track)  # álbum, se o player não informa
                self.changed.emit(track)
            except Exception as e:  # noqa: BLE001
                if getattr(e, "winerror", None) != WINDOWS_MESSAGE_FILTER_CANCELLED:
                    self.error.emit(str(e))
            self.msleep(1000)


class Progress(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(6)
        self.ratio = 0.0
        self.color = QColor("#1db954")

    def set(self, ratio: float, color: QColor) -> None:
        self.ratio, self.color = max(0.0, min(1.0, ratio)), color
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 50))
        radius = r.height() / 2
        p.drawRoundedRect(r, radius, radius)
        p.setBrush(self.color)
        p.drawRoundedRect(
            QRectF(0, 0, r.width() * self.ratio, r.height()), radius, radius
        )


class MarqueeLabel(QLabel):
    def __init__(self) -> None:
        super().__init__()
        self._text_width = 0
        self._offset = 0.0
        self._gap = 48
        self._hold_ticks = 20
        self._overflow = False
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance)

    def setText(self, text: str) -> None:
        if text == self.text():
            return
        super().setText(text)
        self._measure(reset=True)

    def set_marquee_scale(self, scale: float) -> None:
        self._gap = round(48 * scale)
        self._measure(reset=True)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._measure()

    def _measure(self, reset: bool = False) -> None:
        self._text_width = self.fontMetrics().horizontalAdvance(self.text())
        self._overflow = self._text_width > self.contentsRect().width()
        if not self._overflow:
            self._offset = 0.0
            self._timer.stop()
        else:
            if reset:
                self._offset = 0.0
                self._hold_ticks = 20
            if not self._timer.isActive():
                self._timer.start()
        self.update()

    def _advance(self) -> None:
        if self._hold_ticks:
            self._hold_ticks -= 1
        else:
            self._offset += 1
            if self._offset >= self._text_width + self._gap:
                self._offset = 0.0
                self._hold_ticks = 20
        self.update()

    def paintEvent(self, e) -> None:
        if not self._overflow:
            super().paintEvent(e)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.setFont(self.font())
        p.setPen(QColor("white"))
        rect = self.contentsRect()
        metrics = self.fontMetrics()
        baseline = rect.top() + (rect.height() - metrics.height()) // 2 + metrics.ascent()
        x = rect.left() - self._offset
        p.setClipRect(rect)
        p.drawText(QPointF(x, baseline), self.text())
        p.drawText(QPointF(x + self._text_width + self._gap, baseline), self.text())


class NowPlaying(QWidget):
    def __init__(
        self,
        state=None,
        selected_player: str | None = None,
        album_lookup: bool = True,
        settings=None,
        obs_url: str | None = None,
    ) -> None:
        super().__init__()
        self.state = state  # server.State opcional (integração OBS)
        self._settings = settings  # settings.Settings opcional (lembra a fonte)
        self._obs_url = obs_url
        self._selected_player = selected_player
        self._missing: str | None = None  # fonte escolhida que não está disponível
        self._source_state_seen = False
        self._notice = None
        self._players: list[str] = []
        self.setWindowTitle("Playin' Now ")
        flags = Qt.FramelessWindowHint
        if settings is not None and settings.always_on_top:  # lembrado entre aberturas
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 180)
        self.resize(560, COVER + 48)
        self._drag: QPoint | None = None
        self._resize_edges: tuple[bool, bool, bool, bool] | None = None
        self._resize_origin: QPoint | None = None
        self._resize_geometry: QRect | None = None
        self._content_scale = 1.0
        self._bg: QPixmap | None = None
        self._accent = QColor("#1db954")
        self._track: Track | None = None
        self._fetched_at = time.monotonic()

        self.cover = QLabel()
        self.cover.setMinimumSize(80, 80)
        self.cover.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.cover.setScaledContents(True)
        self.title = MarqueeLabel()
        self.title.setText("Nada tocando")
        self.title.setFont(QFont("Sans Serif", 19, QFont.Bold))
        self.artist = QLabel("Toque algo no Spotify, YouTube, VLC…")
        self.artist.setFont(QFont("Sans Serif", 13))
        self.album = QLabel("")
        self.album.setFont(QFont("Sans Serif", 10))
        for w in (self.title, self.artist, self.album):
            w.setWordWrap(False)
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title.setStyleSheet("color:white;")
        self.artist.setStyleSheet("color:rgba(255,255,255,0.85);")
        self.album.setStyleSheet("color:rgba(255,255,255,0.6);")

        self.bar = Progress()
        self.t_cur = QLabel("0:00")
        self.t_tot = QLabel("0:00")
        for t in (self.t_cur, self.t_tot):
            t.setStyleSheet("color:rgba(255,255,255,0.6);")
            t.setFont(QFont("Sans Serif", 9))
        times = QHBoxLayout()
        times.addWidget(self.t_cur)
        times.addStretch()
        times.addWidget(self.t_tot)

        self.info_layout = QVBoxLayout()
        self.info_layout.setSpacing(2)
        self.info_layout.addWidget(self.title)
        self.info_layout.addWidget(self.artist)
        self.info_layout.addWidget(self.album)
        self.info_layout.addStretch()
        self.info_layout.addWidget(self.bar)
        self.info_layout.addLayout(times)

        self.root_layout = QHBoxLayout(self)
        self.root_layout.setContentsMargins(24, 24, 24, 24)
        self.root_layout.setSpacing(20)
        self.root_layout.addWidget(self.cover)
        self.root_layout.addLayout(self.info_layout, 1)
        self._apply_content_scale()

        self.ticker = QTimer(self)
        self.ticker.timeout.connect(self._tick)
        self.ticker.start(250)

        self.poller = Poller(selected_player, album_lookup)
        self.poller.changed.connect(self.on_track)
        self.poller.error.connect(self.on_error)
        self.poller.players_changed.connect(self.on_players_changed)
        self.poller.source_state.connect(self.on_source_state)
        self.poller.start()
        register_window(self)

    # ---- dados ----
    def on_error(self, msg: str) -> None:
        self.title.setText("Erro")
        self.artist.setText(msg)

    def on_players_changed(self, players: list[str]) -> None:
        self._players = players

    def on_source_state(self, name: str | None, available: bool) -> None:
        first = not self._source_state_seen
        self._source_state_seen = True
        self._missing = name if (name and not available) else None
        if name and available:
            self._selected_player = name  # id atual (a instância pode ter mudado)
        if self._missing and first:  # aviso só na abertura; depois, apenas o texto na janela
            self._notice = warn_source_unavailable(self._missing)
        if self._track is None:
            self._show_idle()

    def _show_idle(self) -> None:
        title, subtitle = idle_text(self._missing)
        self.title.setText(title)
        self.artist.setText(subtitle)
        self.album.setText("")

    def on_track(self, t: Track | None) -> None:
        prev = self._track
        self._track = t
        if self.state is not None:
            self.state.update(t)
        self._fetched_at = time.monotonic()
        if t is None:
            self._show_idle()
            self.cover.clear()
            self._bg = None
            self.update()
            return

        self.title.setText(t.title)
        self.artist.setText(t.artist)
        self.album.setText(t.album)

        # Reaplica capa e cores quando a faixa muda OU quando a capa chega/troca depois do título.
        # Os providers devolvem o mesmo objeto de bytes enquanto a capa não muda.
        if prev is None or (prev.title, prev.artist) != (t.title, t.artist) or prev.art is not t.art:
            self._set_art(t.art)

    def _set_art(self, data: bytes | None) -> None:
        pix = QPixmap()
        if data and pix.loadFromData(data):
            self.cover.setPixmap(rounded_cover(pix, COVER, 14))
            self._bg = pix.scaled(32, 32, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._accent = accent_from(pix)
        else:
            self.cover.clear()
            self._bg = None
            self._accent = QColor("#1db954")
        self.update()

    def _tick(self) -> None:
        t = self._track
        if not t:
            self.bar.set(0, self._accent)
            return
        pos = t.position + ((time.monotonic() - self._fetched_at) if t.playing else 0)
        if t.duration:
            pos = min(pos, t.duration)
        self.t_cur.setText(fmt_time(pos))
        self.t_tot.setText(fmt_time(t.duration))
        self.bar.set(pos / t.duration if t.duration else 0, self._accent)

    # ---- pintura / interação ----
    def resizeEvent(self, e) -> None:
        if hasattr(self, "root_layout"):
            self._apply_content_scale()
        super().resizeEvent(e)

    def _apply_content_scale(self) -> None:
        scale = min(self.width() / 560, self.height() / (COVER + 48))
        scale = max(0.65, min(2.0, scale))
        self._content_scale = scale

        margin = round(24 * scale)
        self.root_layout.setContentsMargins(margin, margin, margin, margin)
        self.root_layout.setSpacing(round(20 * scale))
        self.info_layout.setSpacing(round(2 * scale))

        cover_size = max(80, min(round(COVER * scale), self.height() - 2 * margin))
        self.cover.setFixedSize(cover_size, cover_size)
        self.title.setFont(QFont("Sans Serif", max(12, round(19 * scale)), QFont.Bold))
        self.title.set_marquee_scale(scale)
        self.artist.setFont(QFont("Sans Serif", max(9, round(13 * scale))))
        self.album.setFont(QFont("Sans Serif", max(8, round(10 * scale))))
        time_font = QFont("Sans Serif", max(7, round(9 * scale)))
        self.t_cur.setFont(time_font)
        self.t_tot.setFont(time_font)
        self.bar.setFixedHeight(max(4, round(6 * scale)))

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        radius = RADIUS * self._content_scale
        path.addRoundedRect(QRectF(self.rect()), radius, radius)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor(24, 24, 28))
        if self._bg:  # capa minúscula esticada = blur barato
            p.drawPixmap(self.rect(), self._bg)
        p.fillRect(self.rect(), QColor(0, 0, 0, 140))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            edges = self._edges_at(e.position().toPoint())
            if any(edges):
                self._resize_edges = edges
                self._resize_origin = e.globalPosition().toPoint()
                self._resize_geometry = self.geometry()
                self._drag = None
            else:
                self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if (
            self._resize_edges is not None
            and self._resize_origin is not None
            and self._resize_geometry is not None
            and e.buttons() & Qt.LeftButton
        ):
            dx = e.globalPosition().toPoint().x() - self._resize_origin.x()
            dy = e.globalPosition().toPoint().y() - self._resize_origin.y()
            top_edge, bottom_edge, left_edge, right_edge = self._resize_edges
            geometry = self._resize_geometry
            left, top = geometry.x(), geometry.y()
            right, bottom = left + geometry.width(), top + geometry.height()
            if left_edge:
                left = min(left + dx, right - self.minimumWidth())
            elif right_edge:
                right = max(right + dx, left + self.minimumWidth())
            if top_edge:
                top = min(top + dy, bottom - self.minimumHeight())
            elif bottom_edge:
                bottom = max(bottom + dy, top + self.minimumHeight())
            self.setGeometry(left, top, right - left, bottom - top)
            return
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)
            return
        self._set_resize_cursor(self._edges_at(e.position().toPoint()))

    def mouseReleaseEvent(self, _) -> None:
        self._drag = None
        self._resize_edges = None
        self._resize_origin = None
        self._resize_geometry = None
        self.unsetCursor()

    def _edges_at(self, pos: QPoint) -> tuple[bool, bool, bool, bool]:
        margin = 8
        return (
            pos.y() < margin,
            pos.y() >= self.height() - margin,
            pos.x() < margin,
            pos.x() >= self.width() - margin,
        )

    def _set_resize_cursor(self, edges: tuple[bool, bool, bool, bool]) -> None:
        top, bottom, left, right = edges
        if (top and left) or (bottom and right):
            cursor = Qt.SizeFDiagCursor
        elif (top and right) or (bottom and left):
            cursor = Qt.SizeBDiagCursor
        elif left or right:
            cursor = Qt.SizeHorCursor
        elif top or bottom:
            cursor = Qt.SizeVerCursor
        else:
            self.unsetCursor()
            return
        self.setCursor(cursor)

    def contextMenuEvent(self, e) -> None:
        m = QMenu(self)
        sources = m.addMenu("Fonte de áudio")
        automatic = QAction("Automático", sources, checkable=True)
        automatic.setChecked(self._selected_player is None)
        automatic.triggered.connect(lambda checked=False: self._select_player(None))
        sources.addAction(automatic)
        if self._players:
            sources.addSeparator()
        for label, player in player_labels(self._players):
            action = QAction(label, sources, checkable=True)
            action.setChecked(self._selected_player == player)
            action.triggered.connect(
                lambda checked=False, selected=player: self._select_player(selected)
            )
            sources.addAction(action)
        m.addSeparator()
        m.addAction("Atualizar capa e cores", self.refresh)
        if self._obs_url:
            m.addAction("Copiar URL do OBS", lambda: QApplication.clipboard().setText(self._obs_url))
        minimize = QAction("Minimizar para a bandeja ao fechar", m, checkable=True)
        minimize.setChecked(bool(self._settings and self._settings.minimize_to_tray))
        minimize.toggled.connect(self._set_minimize_to_tray)
        m.addAction(minimize)
        top = QAction("Sempre no topo", m, checkable=True)
        top.setChecked(bool(self.windowFlags() & Qt.WindowStaysOnTopHint))
        top.toggled.connect(self._set_top)
        m.addAction(top)
        m.addSeparator()
        about = m.addAction(f"playinNow v{__version__}")
        about.setEnabled(False)
        m.addAction("Sair", self.close)
        m.exec(e.globalPos())

    def refresh(self) -> None:
        """Releitura forçada da capa e do tema (e do overlay, se o servidor estiver ligado)."""
        self.poller.refresh()
        if self.state is not None:
            self.state.refresh()

    def _select_player(self, player: str | None) -> None:
        self._selected_player = player
        self.poller.select_player(player)
        if self._settings is not None:
            self._settings.player = player  # lembra para a próxima abertura

    def _set_top(self, on: bool) -> None:
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on)
        self.show()
        if self._settings is not None:
            self._settings.always_on_top = on

    def _set_minimize_to_tray(self, on: bool) -> None:
        if self._settings is not None:
            self._settings.minimize_to_tray = on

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
