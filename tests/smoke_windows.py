"""CI smoke run on real Windows: start the app, then load and run the speech model inside a Qt thread."""
import sys
import time

import numpy as np
import sounddevice  # noqa: F401  (PortAudio must load)
from PySide6.QtWidgets import QApplication

sys.path.insert(0, '.')
from mizoclick import app as application  # noqa: E402
from mizoclick.ui import Worker  # noqa: E402

qt = QApplication(sys.argv)
application.check = lambda _model: ('ok', '')
mizo = application.MizoClick(qt)
result = []


def work(_emit):
    model = mizo.ears.load()
    noise = np.random.default_rng(0).normal(0, 0.01, 16000).astype(np.float32)
    segments, _ = model.transcribe(noise, language='ar', vad_filter=False)
    list(segments)
    return mizo.ears.transcribe(noise)


mizo._thread(Worker(work), lambda _r, err: result.append(err))
start = time.time()
while not result and time.time() - start < 600:
    qt.processEvents()
    time.sleep(0.05)
mizo.keys.clear()
if result != ['']:
    sys.exit(f'Speech smoke failed: {result}')
print('App started and the speech model ran.')
