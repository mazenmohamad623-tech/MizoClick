import threading

import numpy as np
import pytest

from mizoclick import direct, voice
from mizoclick.config import Config

NOTEPAD = ('open_app', {'name': 'notepad'})


@pytest.mark.parametrize('said,expected', [
    ('افتح المفكرة.', NOTEPAD), ('يا ميزو، افتحلي المفكره', NOTEPAD), ('شغّل النوت باد لو سمحت', NOTEPAD),
    ('افتح الآلة الحاسبة', ('open_app', {'name': 'calculator'})),
    ('افتح للتنزيلات.', ('open_folder', {'path': 'Downloads'})),
    ('فتحلي التنزيلات', ('open_folder', {'path': 'Downloads'})),
    ('افتح مجلد المستندات', ('open_folder', {'path': 'Documents'})),
    ('Open the Downloads folder.', ('open_folder', {'path': 'Downloads'})),
    ('اكتم الصوت!', ('set_mute', {'muted': True})), ('رجّع الصوت', ('set_mute', {'muted': False})),
    ('خلي الصوت على ٣٠', ('set_volume', {'percent': 30})), ('حط الصوت خمسين', ('set_volume', {'percent': 50})),
    ('Set volume to 20%.', ('set_volume', {'percent': 20})),
    ('رتبلي سطح المكتب', ('organize_desktop', {})), ('صوّر الشاشة', ('capture_screen', {})),
    ('افتح folder downloads/my.stuff', ('open_folder', {'path': 'Downloads/my.stuff'})),
])
def test_spoken_commands(said, expected):
    assert direct.parse(said) == expected


@pytest.mark.parametrize('said', ['احذف كل ملفاتي', 'لا تفتح المفكرة', 'افتح المفكرة واحذف الملفات',
                                  'علي الصوت', 'delete my files', ''])
def test_not_direct(said):
    assert direct.parse(said) is None


class Mic:
    def __init__(self, levels):
        self.levels = levels

    def __call__(self, callback):
        self.callback = callback
        return self

    def __enter__(self):
        for level in self.levels:
            self.callback(np.full((voice.BLOCK, 1), level, dtype=np.float32), voice.BLOCK, None, None)

    def __exit__(self, *a):
        return False


def test_recording_stops_after_silence():
    audio = voice.record(threading.Event(), threading.Event(), Mic([0.001] * 5 + [0.2] * 10 + [0.001] * 20))
    assert len(audio) == voice.BLOCK * (5 + 10 + 12) or len(audio) == voice.BLOCK * (5 + 10 + 13)


def test_recording_silence_and_cancel():
    with pytest.raises(voice.VoiceError, match='No speech'):
        voice.record(threading.Event(), threading.Event(), Mic([0.001] * 100))
    stop = threading.Event(); stop.set()
    with pytest.raises(voice.VoiceError, match='Canceled'):
        voice.record(stop, threading.Event(), Mic([0.2] * 3))


def test_transcriber_prefers_offline_then_downloads():
    calls = []

    class Model:
        def transcribe(self, audio, **kw):
            seg = type('S', (), {'text': ' افتح المفكرة ', 'no_speech_prob': 0.1, 'avg_logprob': -0.2})
            noise = type('S', (), {'text': 'x', 'no_speech_prob': 0.9, 'avg_logprob': -2.0})
            return [seg, noise], None

    def factory(size, local_only):
        calls.append(local_only)
        if local_only:
            raise OSError('not downloaded')
        return Model()

    assert voice.Transcriber('small', 'ar', factory).transcribe(np.zeros(10)) == 'افتح المفكرة'
    assert calls == [True, False]


def test_voice_config():
    with pytest.raises(ValueError):
        Config(voice_hotkey='Ctrl+Alt+K')
    with pytest.raises(ValueError):
        Config(speech_model='huge')
