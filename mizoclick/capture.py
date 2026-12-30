"""Region screenshot: full-screen overlay, drag to select; returns PNG bytes."""
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget


def png_bytes(pixmap, max_side=1024):
    if max(pixmap.width(), pixmap.height()) > max_side:
        pixmap = pixmap.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QByteArray(); buf = QBuffer(data); buf.open(QIODevice.WriteOnly); pixmap.save(buf, 'PNG')
    return bytes(data)


class RegionPicker(QWidget):
    picked = Signal(bytes, object); cancelled = Signal()

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.screen = QGuiApplication.primaryScreen(); self.shot = self.screen.grabWindow(0)
        self.setGeometry(self.screen.geometry()); self.a = self.b = None; self.setCursor(Qt.CrossCursor)

    def paintEvent(self, _):
        p = QPainter(self); p.drawPixmap(self.rect(), self.shot); p.fillRect(self.rect(), QColor(0, 0, 0, 110))
        if self.a and self.b:
            r = QRect(self.a, self.b).normalized(); p.drawPixmap(r, self.shot, r)
            p.setPen(QPen(QColor('#4f7cff'), 2)); p.drawRect(r)

    def mousePressEvent(self, e): self.a = self.b = e.position().toPoint(); self.update()
    def mouseMoveEvent(self, e): self.b = e.position().toPoint(); self.update()

    def mouseReleaseEvent(self, e):
        r = QRect(self.a, e.position().toPoint()).normalized(); self.close()
        if r.width() < 12 or r.height() < 12: self.cancelled.emit()
        else: self.picked.emit(png_bytes(self.shot.copy(r)), r)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape: self.close(); self.cancelled.emit()
