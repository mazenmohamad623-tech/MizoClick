"""Tray application wiring. All approvals happen here, never in model output."""
import sys
import threading
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, QThread, Qt, Slot, QTimer
from PySide6.QtGui import QAction, QColor, QCursor, QGuiApplication, QIcon, QPainter, QPixmap, QImage
from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon, QMenu, QInputDialog, QLineEdit

from . import windows as win
from .actions import Actions, PolicyError
from .agent import Agent
from .capture import RegionPicker
from .config import Config
from .ollama import Ollama, OllamaError, user_message
from .paths import config_path
from .prompts import wrap
from .setup_check import check
from .ui import Card, CommandBar, Confirm, Radial, Worker
from .voice import Transcriber, record

# Spoken exact commands that run at once. Everything else keeps its confirmation dialog.
VOICE_AUTO = ('open_app', 'open_folder')


def icon():
    pm = QPixmap(64, 64); pm.fill(Qt.transparent); p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor('#4f7cff')); p.setPen(Qt.NoPen); p.drawEllipse(4, 4, 56, 56)
    p.setBrush(QColor('#15181f')); p.drawEllipse(22, 22, 20, 20); p.end()
    return QIcon(pm)


class MizoClick(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.cfg_path = config_path()
        try:
            self.cfg = Config.load(self.cfg_path)
        except (ValueError, TypeError, OSError) as exc:
            QMessageBox.warning(None, 'MizoClick', f'Config problem, using defaults: {exc}'); self.cfg = Config()
        self.client = Ollama(self.cfg)
        paths = {n: QStandardPaths.writableLocation(k) for n, k in (
            ('Desktop', QStandardPaths.DesktopLocation), ('Documents', QStandardPaths.DocumentsLocation),
            ('Downloads', QStandardPaths.DownloadLocation))}
        self.platform = win.WindowsPlatform(self.capture_region)
        self.actions = Actions(win.make_scope(paths), self.platform)
        self.agent = Agent(self.client, self.actions)
        self.radial, self.card, self.bar = Radial(), Card(), CommandBar()
        self.sel = win.Selection(); self.stop = threading.Event(); self.job = None
        self.target = None; self.picker = None; self.closing = False
        self.ears = Transcriber(self.cfg.speech_model, self.cfg.language)
        self.finish_talking = threading.Event(); self.listening = False
        self.radial.chosen.connect(self.pick)
        self.card.copy_clicked.connect(lambda: QGuiApplication.clipboard().setText(self.card.text()))
        self.card.replace_clicked.connect(self.replace)
        self.card.stop_clicked.connect(self.stop.set)
        self.bar.submitted.connect(self.command)
        self.keys = win.GlobalKeys(app)
        self.keys.voice.connect(self.talk, Qt.QueuedConnection)
        self.keys.radial.connect(self.open_radial, Qt.QueuedConnection); self.keys.command.connect(self.bar.popup, Qt.QueuedConnection)
        self.tray = QSystemTrayIcon(icon(), app); menu = QMenu()
        for label, fn in (('Voice command / أمر صوتي', self.talk),
                          ('Radial menu', self.open_radial), ('Command bar', self.bar.popup),
                          ('Check Ollama setup', self.setup), ('Quit', self.quit)):
            a = QAction(label, menu); a.triggered.connect(fn); menu.addAction(a)
        self.tray.setContextMenu(menu); self.tray.setToolTip('MizoClick'); self.tray.show()
        for e in self.keys.configure(self.cfg):
            self.tray.showMessage('MizoClick', e)
        QTimer.singleShot(0, lambda: self.setup(quiet=True))

    def setup(self, quiet=False):
        state, msg = check(self.cfg.model)
        if state != 'ok' or not quiet:
            QMessageBox.information(None, 'MizoClick setup', msg)

    def open_radial(self):
        self.sel = win.selection(win.foreground())
        self.radial.show_at(QCursor.pos())

    def pick(self, mode):
        if self.job or self.picker:
            return
        if mode == 'vision':
            self.capture_region(for_vision=True)
            return
        text, target = self.sel.text, self.sel.editable
        if not text:
            text, ok = QInputDialog.getMultiLineText(None, 'MizoClick', 'Selection unavailable. Paste text manually:')
            if not ok or not text.strip():
                return
        if mode == 'copy':
            QGuiApplication.clipboard().setText(text)
            return
        self.run(mode, wrap(mode, text[:4500]), target if mode in ('rewrite', 'translate') else None)

    def capture_region(self, for_vision=False):
        if self.job or self.picker:
            raise PolicyError('Finish the current request before selecting a region.')
        self.radial.hide(); self.card.hide(); self.bar.hide()
        QTimer.singleShot(170, lambda: self._show_picker(for_vision))

    def _show_picker(self, for_vision):
        if self.job or self.picker or self.closing:
            return
        self.picker = RegionPicker()
        self.picker.picked.connect(lambda png, rect: self.preview_region(png, for_vision))
        self.picker.cancelled.connect(self._close_picker)
        self.picker.show(); self.picker.activateWindow(); self.picker.setFocus()

    def _close_picker(self):
        old, self.picker = self.picker, None
        if old:
            old.deleteLater()

    def preview_region(self, png, for_vision):
        self._close_picker()
        box = QMessageBox()
        pix = QPixmap.fromImage(QImage.fromData(png)).scaled(430, 250, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        box.setIconPixmap(pix)
        box.setText('Selected region / المنطقة المحددة')
        if not for_vision:
            box.setInformativeText('Preview only. Nothing was saved or sent to Ollama.')
            box.setStandardButtons(QMessageBox.Close); box.exec(); return
        box.setInformativeText('Analyze this region with local Ollama?')
        analyze = box.addButton('Ask local model', QMessageBox.AcceptRole)
        cancel = box.addButton(QMessageBox.Cancel); box.setDefaultButton(cancel)
        box.exec()
        if box.clickedButton() is not analyze:
            return
        q, ok = QInputDialog.getText(None, 'Vision', 'Question (blank for a description):', QLineEdit.Normal, '')
        if not ok:
            return
        msgs = wrap('vision', '', q[:600] or 'Describe what is visible and read any text.')
        msgs[-1] = user_message(msgs[-1]['content'], png)
        self.run('vision', msgs, None)

    def run(self, mode, messages, target):
        if self.job:
            return
        self.target = target
        self.card.start(mode.title(), QCursor.pos() + QPoint(20, 20), can_replace=target is not None)
        w = Worker(lambda emit: self.client.chat(messages, on_text=emit, stop=self.stop)['content'])
        self._thread(w, lambda _r, err: self.card.finish(err or 'Done · local', success=not err), live=True)

    def _thread(self, w, done, live=False):
        if self.job:
            return
        self.stop.clear()
        t = QThread(self); w.moveToThread(t); t.started.connect(w.run)
        if live:
            w.text.connect(self.card.append, Qt.QueuedConnection)
        w.done.connect(self._done, Qt.QueuedConnection)
        t.finished.connect(w.deleteLater)
        t.finished.connect(t.deleteLater)
        self.job = (t, w, done)
        t.start()

    @Slot(object, str)
    def _done(self, result, error):
        if not self.job:
            return
        t, _w, done = self.job
        t.quit(); t.wait(); self.job = None
        if self.closing:
            self.app.quit(); return
        if self.stop.is_set():
            error = 'Canceled. No action was taken.'
        done(result, error)

    def quit(self):
        self.closing = True
        self.keys.clear()
        if self.job:
            self.stop.set()
            self.card.status.setText('Stopping local request…')
        else:
            self.app.quit()

    def replace(self):
        if Confirm('Replace selected text', self.card.text()).exec():
            try:
                win.replace(self.target, self.card.text()); self.target = None
                self.card.finish('Replaced.', success=False)
            except (PolicyError, OSError) as exc:
                self.card.finish(str(exc), success=False)

    def talk(self):
        """Voice hotkey: start listening, or press again to say 'I am done'."""
        if self.listening:
            self.finish_talking.set()
            return
        if self.job or self.picker:
            return
        self.radial.hide(); self.bar.hide()
        self.finish_talking.clear(); self.listening = True
        self.card.start('Voice / صوت', QCursor.pos() + QPoint(20, 20))
        self.card.status.setText('تكلّم… / Speak now')

        def work(emit):
            emit('🎙 عم اسمعك… / Listening…\n')
            audio = record(self.stop, self.finish_talking)
            emit('⏳ عم أفهم… (أول مرة بتطوّل) / Transcribing…\n')
            return self.ears.transcribe(audio)
        self._thread(Worker(work), self.heard, live=True)

    def heard(self, text, err):
        self.listening = False
        if err or not text:
            self.card.finish(err or 'ما فهمت شي، جرّب مرة تانية / I did not catch that.', success=False)
            return
        self.card.body.setPlainText(f'سمعت / Heard:\n{text}')
        self.card.finish('', success=False)
        self.command(text, spoken=True)

    def command(self, text, spoken=False):
        if self.job or self.picker or not text.strip():
            return
        self.bar.hide()
        w = Worker(lambda _emit: self.agent.propose(text, self.stop))
        self._thread(w, lambda result, err: self.review(result, err, text if spoken else None))

    def review(self, result, err, spoken=None):
        def say(msg):
            if spoken is None:
                self.notice(msg)
            else:
                self.card.body.setPlainText(f'سمعت / Heard:\n{spoken}\n\n{msg}')
                self.card.finish('', success=False); self.card.show()
        if err:
            say(err); return
        plan, note = result
        if plan is None:
            say(note); return
        t = self.actions.ticket(plan)
        approved = True
        automatic = spoken is not None and note == 'direct' and plan.name in VOICE_AUTO
        if plan.needs_confirmation and not automatic:
            details = plan.details if spoken is None else f'سمعت / Heard: {spoken}\n\n{plan.details}'
            approved = Confirm(plan.name, details).exec() == Confirm.Accepted
        try:
            msg = self.actions.resolve(t, approved)
            if plan.name != 'capture_screen' or not approved:
                say(msg)
        except Exception as exc:
            say(str(exc))

    @staticmethod
    def notice(msg):
        box = QMessageBox(); box.setWindowTitle('MizoClick'); box.setTextFormat(Qt.PlainText)
        box.setText(msg); box.exec()


def main():
    app = QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    keep = MizoClick(app)
    return app.exec()
