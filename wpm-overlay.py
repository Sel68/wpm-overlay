import sys, time, threading
from collections import deque
from pynput import keyboard

from PySide6.QtCore import Qt, QTimer, QPoint, QSettings
from PySide6.QtGui import (
    QPainter, QFont, QLinearGradient, QColor, QPen, QGuiApplication, QIcon, QAction
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QSizeGrip,
    QGraphicsDropShadowEffect, QSystemTrayIcon, QMenu
)

# ------------ typing tracker (space-delimited words) ------------
class TypingTracker:
    def __init__(self, window_secs=10.0):   # 10 second window
        self.window = window_secs
        self.lock = threading.Lock()
        self.listener = keyboard.Listener(on_press=self._on_press)
        self.curr_word = ""    # current word being typed
        self.words = deque()   # timestamps when words are finished

    def start(self):
        self.listener.daemon = True
        self.listener.start()

    def stop(self):
        try:
            self.listener.stop()
        except Exception:
            pass

    def _on_press(self, key):
        ts = time.time()
        if isinstance(key, keyboard.Key):
            if key in (keyboard.Key.space, keyboard.Key.enter):
                if self.curr_word:
                    with self.lock:
                        self.words.append(ts)
                        self._trim_locked()
                self.curr_word = ""
            elif key == keyboard.Key.backspace:
                self.curr_word = self.curr_word[:-1]
        else:
            try:
                ch = key.char
                if ch and ch.isprintable():
                    self.curr_word += ch
            except Exception:
                pass

    def _trim_locked(self):
        cutoff = time.time() - self.window
        while self.words and self.words[0] < cutoff:
            self.words.popleft()

    def wpm(self):
        with self.lock:
            self._trim_locked()
            nwords = len(self.words)
        return nwords * (60.0 / self.window)


# ------------ glass overlay UI ------------
class WPMOverlay(QWidget):
    def __init__(self, tracker: TypingTracker):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.tracker = tracker

        self.scale = 1.0
        self.border_radius = 18
        self.padding = 14

        self.wpm_label = QLabel("0", self)
        self.wpm_label.setAlignment(Qt.AlignCenter)
        self.wpm_label.setStyleSheet("color: rgba(20,20,25, 235); font-weight: 700;")

        self.sub = QLabel("WPM (last 10s)", self)
        self.sub.setAlignment(Qt.AlignCenter)
        self.sub.setStyleSheet("color: rgba(30,30,40, 200);")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.padding, self.padding, self.padding, self.padding)
        lay.addWidget(self.wpm_label)
        lay.addWidget(self.sub)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(40)
        shadow.setXOffset(0)
        shadow.setYOffset(10)
        shadow.setColor(QColor(0, 0, 0, 100))
        self.setGraphicsEffect(shadow)

        self.grip = QSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        self.dragging = False
        self.drag_off = QPoint()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_metrics)
        self.timer.start(150)

        self._apply_scale()
        self.resize(220, 120)
        self._restore_geometry()

        self._make_tray()

    def _make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        tray.setIcon(QIcon.fromTheme("input-keyboard"))
        menu = QMenu()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        tray.setContextMenu(menu)
        tray.show()
        self.tray = tray

    def _quit(self):
        self._save_geometry()
        self.tracker.stop()
        QApplication.instance().quit()

    def _save_geometry(self):
        st = QSettings("saad-tools", "wpm-overlay")
        st.setValue("geometry", self.saveGeometry())
        st.setValue("scale", self.scale)

    def _restore_geometry(self):
        st = QSettings("saad-tools", "wpm-overlay")
        geo = st.value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        sc = st.value("scale")
        if sc is not None:
            try:
                self.scale = float(sc)
                self._apply_scale()
            except Exception:
                pass

    def _apply_scale(self):
        base_wpm = int(48 * self.scale)
        base_sub = int(12 * self.scale + 1)
        f1 = QFont()
        f1.setPointSize(base_wpm)
        f1.setFamily("Inter")
        self.wpm_label.setFont(f1)

        f2 = QFont()
        f2.setPointSize(base_sub)
        f2.setFamily("Inter")
        self.sub.setFont(f2)

        self.border_radius = int(18 * self.scale)
        self.padding = int(14 * self.scale)
        self.layout().setContentsMargins(self.padding, self.padding, self.padding, self.padding)
        self.grip.resize(int(16 * self.scale), int(16 * self.scale))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect()
        r = self.border_radius

        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, QColor(255, 255, 255, 165))
        grad.setColorAt(1.0, QColor(255, 255, 255, 115))

        p.setBrush(grad)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), r, r)

        pen = QPen(QColor(255, 255, 255, 220))
        pen.setWidth(2)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(1, 1, -2, -2), r-1, r-1)

        pen2 = QPen(QColor(120, 120, 160, 60))
        pen2.setWidth(1)
        p.setPen(pen2)
        p.drawRoundedRect(rect.adjusted(2, 2, -3, -3), r-2, r-2)

        self.grip.move(self.width() - self.grip.width() - 6, self.height() - self.grip.height() - 6)

    def update_metrics(self):
        wpm = self.tracker.wpm()
        self.wpm_label.setText(f"{wpm:0.1f}")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.dragging = True
            self.drag_off = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
            ev.accept()

    def mouseMoveEvent(self, ev):
        if self.dragging:
            self.move(ev.globalPosition().toPoint() - self.drag_off)
            ev.accept()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.dragging = False
            self._save_geometry()
            ev.accept()

    def wheelEvent(self, ev):
        delta = ev.angleDelta().y()
        step = 0.05
        self.scale = min(2.0, max(0.6, self.scale + (step if delta > 0 else -step)))
        self._apply_scale()
        self._save_geometry()

    def mouseDoubleClickEvent(self, ev):
        op = self.windowOpacity()
        self.setWindowOpacity(0.65 if op > 0.9 else 1.0)

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("WPM Overlay")
    app.setOrganizationName("saad-tools")

    tracker = TypingTracker(window_secs=10.0)
    tracker.start()

    w = WPMOverlay(tracker)
    screen_geo = QGuiApplication.primaryScreen().availableGeometry()
    w.resize(240, 130)
    w.move(screen_geo.right() - w.width() - 24, screen_geo.top() + 24)
    w.show()

    def _cleanup(*_):
        tracker.stop()
    app.aboutToQuit.connect(_cleanup)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
