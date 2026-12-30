"""Render widget previews offscreen (QT_QPA_PLATFORM=offscreen). Not real Windows screenshots."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from PySide6.QtWidgets import QApplication
from mizoclick.ui import Radial, Card, Confirm, CommandBar
app = QApplication([]); out = pathlib.Path(__file__).parent
r = Radial(); r.hover = 1; r.show(); r.grab().save(str(out/'radial.png'))
c = Card(); c._can = True; c.start('Translate'); c.append('Hello, how are you today?\nمرحباً، كيف حالك اليوم؟'); c.finish('Done · local'); c.show(); c.grab().save(str(out/'card.png'))
d = Confirm('organize_desktop', 'Desktop: C:\\Users\\you\\Desktop\nMove 3 files; create 2 category folders. No overwrite.\n\nphoto.png → Images\\photo.png\nnotes.pdf → PDF\\notes.pdf\nreport.docx → Documents\\report.docx'); d.show(); d.grab().save(str(out/'confirm.png'))
b = CommandBar(); b.edit.setText('رتبي لي سطح المكتب'); b.show(); b.grab().save(str(out/'commandbar.png'))
