"""PySide6 widgets: radial menu, result card, confirmation dialog, command bar."""
import math
from PySide6.QtCore import Qt, QPoint, QRectF, Signal, QThread, QObject
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QGuiApplication
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

ITEMS = [('rewrite', 'Rewrite\nإعادة صياغة'), ('translate', 'Translate\nترجمة'), ('explain', 'Explain\nشرح'),
         ('fix', 'Fix\nتصحيح'), ('vision', 'Vision\nصورة'), ('copy', 'Copy\nنسخ')]
STYLE = 'background:#15181f;color:#eef1f6;font-size:14px;'
BTN = 'QPushButton{background:#2b3140;border:0;border-radius:8px;padding:7px 14px;color:#eef1f6}QPushButton:hover{background:#3b4358}'


class Radial(QWidget):
    chosen = Signal(str)
    R = 120

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(self.R*2+20, self.R*2+20)
        self.hover = None
        self.setMouseTracking(True)

    def show_at(self, pos):
        p = pos - QPoint(self.width()//2, self.height()//2)
        g = (QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()).availableGeometry()
        self.move(max(g.x(), min(p.x(), g.right()-self.width()+1)),
                  max(g.y(), min(p.y(), g.bottom()-self.height()+1)))
        self.show(); self.activateWindow(); self.setFocus()

    def _slot(self, p):
        dx, dy = p.x()-self.width()/2, p.y()-self.height()/2
        d = math.hypot(dx, dy)
        if d < 34 or d > self.R:
            return None
        a = (math.degrees(math.atan2(dy, dx)) + 90) % 360
        return int(a // (360/len(ITEMS)))

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c = self.rect().center(); n = len(ITEMS); step = 360/n
        for i, (_k, label) in enumerate(ITEMS):
            rect = QRectF(c.x()-self.R, c.y()-self.R, self.R*2, self.R*2)
            p.setPen(QPen(QColor('#0d0f14'), 3))
            p.setBrush(QColor('#4f7cff' if i == self.hover else '#1f2430'))
            p.drawPie(rect, int((90 - (i+1)*step)*16 + 0), int(step*16))
            mid = math.radians(i*step + step/2 - 90)
            tx, ty = c.x()+math.cos(mid)*self.R*0.67, c.y()+math.sin(mid)*self.R*0.67
            p.setPen(QColor('#ffffff')); p.setFont(QFont('Segoe UI', 8, QFont.DemiBold))
            p.drawText(QRectF(tx-42, ty-20, 84, 40), Qt.AlignCenter, label)
        p.setBrush(QColor('#0d0f14')); p.setPen(Qt.NoPen); p.drawEllipse(c, 30, 30)
        p.setPen(QColor('#8fa3ff')); p.setFont(QFont('Segoe UI', 8)); p.drawText(QRectF(c.x()-30, c.y()-12, 60, 24), Qt.AlignCenter, 'Esc')

    def mouseMoveEvent(self, e):
        s = self._slot(e.position().toPoint())
        if s != self.hover:
            self.hover = s; self.update()

    def mouseReleaseEvent(self, e):
        s = self._slot(e.position().toPoint())
        if s is not None:
            self.hide(); self.chosen.emit(ITEMS[s][0])

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()


class Card(QWidget):
    copy_clicked = Signal(); replace_clicked = Signal(); stop_clicked = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE); self.setFixedWidth(420)
        lay = QVBoxLayout(self); lay.setContentsMargins(14, 12, 14, 12)
        self.title = QLabel(''); self.title.setTextFormat(Qt.PlainText); self.title.setStyleSheet('color:#8fa3ff;font-weight:600')
        self.body = QPlainTextEdit(); self.body.setReadOnly(True); self.body.setMinimumHeight(150)
        self.body.setStyleSheet('background:#0d0f14;border:0;border-radius:8px;padding:8px')
        self.status = QLabel(''); self.status.setTextFormat(Qt.PlainText); self.status.setStyleSheet('color:#9aa3b5;font-size:12px')
        row = QHBoxLayout()
        self.b_copy, self.b_rep, self.b_stop = QPushButton('Copy نسخ'), QPushButton('Replace استبدال'), QPushButton('Stop')
        for b in (self.b_copy, self.b_rep, self.b_stop):
            b.setStyleSheet(BTN); row.addWidget(b)
        self.b_rep.setEnabled(False)
        self.b_copy.clicked.connect(self.copy_clicked); self.b_rep.clicked.connect(self.replace_clicked)
        self.b_stop.clicked.connect(self.stop_clicked)
        for w in (self.title, self.body, self.status): lay.addWidget(w)
        lay.addLayout(row)

    def start(self, title, pos=None, can_replace=False):
        self.title.setText(title); self.body.clear(); self.status.setText('Local model… / نموذج محلي')
        self.b_rep.setEnabled(False); self._can = can_replace
        if pos: self.move(pos)
        self.show()

    def append(self, s):
        self.body.moveCursor(self.body.textCursor().MoveOperation.End); self.body.insertPlainText(s)

    def finish(self, note='', success=True):
        self.status.setText(note); self.b_rep.setEnabled(bool(success and self._can and self.body.toPlainText().strip()))

    def text(self): return self.body.toPlainText()
    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape: self.hide()


class Confirm(QDialog):
    """Host-owned approval. Only a real click on Approve returns True."""
    def __init__(self, title, details, parent=None):
        super().__init__(parent, Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowTitle('Confirm / تأكيد'); self.setStyleSheet(STYLE); self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        h = QLabel(f'<b>{title}</b>'); h.setTextFormat(Qt.PlainText); h.setText(title)
        h.setStyleSheet('font-size:16px;font-weight:700;color:#ffb86b')
        box = QPlainTextEdit(details); box.setReadOnly(True); box.setMinimumHeight(180)
        box.setStyleSheet('background:#0d0f14;border:0;border-radius:8px;padding:8px;font-family:Consolas')
        row = QHBoxLayout(); no = QPushButton('Cancel إلغاء'); yes = QPushButton('Approve موافقة')
        no.setStyleSheet(BTN); yes.setStyleSheet(BTN.replace('#2b3140', '#2f7d4f').replace('#3b4358', '#3a9a62'))
        yes.setAutoDefault(False); no.setDefault(True); no.clicked.connect(self.reject); yes.clicked.connect(self.accept)
        row.addStretch(); row.addWidget(no); row.addWidget(yes)
        for w in (h, box): lay.addWidget(w)
        lay.addLayout(row)


class CommandBar(QWidget):
    submitted = Signal(str)

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE); self.setFixedWidth(560)
        lay = QVBoxLayout(self); lay.setContentsMargins(14, 12, 14, 12)
        self.edit = QLineEdit(); self.edit.setPlaceholderText('اكتب أمراً… / Type a command…')
        self.edit.setStyleSheet('background:#0d0f14;border:1px solid #2b3140;border-radius:8px;padding:10px;font-size:16px')
        self.note = QLabel('Enter to run · Esc to close'); self.note.setStyleSheet('color:#9aa3b5;font-size:12px')
        lay.addWidget(self.edit); lay.addWidget(self.note)
        self.edit.returnPressed.connect(lambda: self.submitted.emit(self.edit.text()))

    def popup(self):
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.center().x()-self.width()//2, g.top()+int(g.height()*0.22))
        self.edit.clear(); self.show(); self.activateWindow(); self.edit.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape: self.hide()


class Worker(QObject):
    text = Signal(str); done = Signal(object, str)

    def __init__(self, fn):
        super().__init__(); self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.text.emit), '')
        except Exception as exc:  # shown to the user; never executed
            self.done.emit(None, str(exc))
