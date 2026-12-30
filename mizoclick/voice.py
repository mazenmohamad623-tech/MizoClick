"""Push-to-talk speech input. Audio stays in memory on this PC and is never saved or uploaded."""
import os
import queue
import time

import numpy as np

# Progress bars crash windowed (no console) builds.
if os.environ.get('MIZOCLICK_SHOW_PROGRESS') != '1':
    os.environ.setdefault('HF_HUB_DISABLE_PROGRESS_BARS', '1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')

RATE = 16000
BLOCK = 1600  # 100 ms
# Words the recogniser should expect; helps with short Arabic commands.
HINTS = {'ar': 'افتح المفكرة، الحاسبة، سطح المكتب، التنزيلات، المستندات. اكتم الصوت. رتب سطح المكتب.',
         'en': 'Open Notepad, Calculator, Downloads, Documents. Mute. Organize desktop.'}


class VoiceError(RuntimeError):
    pass


class Endpointer:
    """Decides when the speaker has started and finished, from loudness alone."""
    def __init__(self, silence=1.2, wait=8.0, limit=20.0):
        self.silence, self.wait, self.limit = silence, wait, limit
        self.floor, self.quiet, self.total, self.loud, self.started = None, 0.0, 0.0, 0, False

    def feed(self, block):
        """Return 'listen', 'done' (speech ended) or 'nothing' (nobody spoke)."""
        seconds = len(block) / RATE
        self.total += seconds
        rms = float(np.sqrt(np.mean(np.square(block)))) if len(block) else 0.0
        self.floor = rms if self.floor is None else min(self.floor, rms)
        if rms > min(max(self.floor * 3, 0.006), 0.05):
            self.loud += 1
            self.quiet = 0.0
            self.started = self.started or self.loud >= 2
        else:
            self.quiet += seconds
            if not self.started:
                self.loud = 0
        if self.started and (self.quiet >= self.silence or self.total >= self.limit):
            return 'done'
        if not self.started and self.total >= self.wait:
            return 'nothing'
        return 'listen'


def _microphone(callback):
    try:
        import sounddevice
        return sounddevice.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype='float32',
                                       callback=callback)
    except Exception as exc:
        raise VoiceError(f'ما قدرت افتح الميكروفون / Cannot open the microphone: {exc}') from exc


def record(stop, finish, stream_factory=_microphone):
    """Record one utterance. `finish` ends it early and keeps it; `stop` cancels."""
    blocks = queue.Queue()
    ears, chunks = Endpointer(), []
    try:
        stream = stream_factory(lambda data, _frames, _time, _status: blocks.put(data[:, 0].copy()))
        with stream:
            last = time.monotonic()
            while True:
                if stop.is_set():
                    raise VoiceError('انلغى / Canceled.')
                if finish.is_set():
                    break
                try:
                    block = blocks.get(timeout=0.1)
                except queue.Empty:
                    if time.monotonic() - last > 3:
                        raise VoiceError('الميكروفون ما عم يبعت صوت / The microphone sends no audio.')
                    continue
                last = time.monotonic()
                chunks.append(block)
                state = ears.feed(block)
                if state == 'done':
                    break
                if state == 'nothing':
                    raise VoiceError('ما سمعت شي. تأكد من الميكروفون / No speech heard. Check the microphone.')
    except VoiceError:
        raise
    except Exception as exc:
        raise VoiceError(f'مشكلة بالميكروفون / Microphone error: {exc}') from exc
    if not chunks:
        raise VoiceError('ما سمعت شي / No speech heard.')
    return np.concatenate(chunks).astype(np.float32)


def _whisper(size, local_only):
    from faster_whisper import WhisperModel
    return WhisperModel(size, device='cpu', compute_type='int8', local_files_only=local_only)


class Transcriber:
    def __init__(self, size='small', language='ar', factory=_whisper):
        self.size, self.language, self.factory, self.model = size, language, factory, None

    def load(self):
        if self.model is None:
            try:
                try:
                    self.model = self.factory(self.size, True)   # already downloaded: stay offline
                except Exception:
                    self.model = self.factory(self.size, False)  # first run: download once
            except Exception as exc:
                raise VoiceError('ما قدرت حمّل نموذج الصوت (بدو إنترنت أول مرة) / '
                                 f'Could not load the speech model: {str(exc)[:400]}') from exc
        return self.model

    def transcribe(self, audio):
        try:
            segments, _info = self.load().transcribe(
                audio, language=self.language, beam_size=5, vad_filter=True,
                condition_on_previous_text=False, initial_prompt=HINTS.get(self.language))
            parts = [s.text.strip() for s in segments
                     if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        except VoiceError:
            raise
        except Exception as exc:
            raise VoiceError(f'فشل فهم الصوت / Speech recognition failed: {str(exc)[:400]}') from exc
        return ' '.join(p for p in parts if p).strip()


def main():
    """`python -m mizoclick.voice` downloads the speech model ahead of first use."""
    from .config import Config
    from .paths import config_path
    try:
        cfg = Config.load(config_path())
    except (ValueError, TypeError, OSError):
        cfg = Config()
    print(f'Preparing speech model "{cfg.speech_model}" (one-time download)...', flush=True)
    try:
        Transcriber(cfg.speech_model, cfg.language).load()
    except VoiceError as exc:
        print(f'Could not prepare the speech model: {exc}'.encode('ascii', 'replace').decode())
        return 1
    print('Speech model ready.')
    return 0


if __name__ == '__main__':
    os.environ['HF_HUB_DISABLE_PROGRESS_BARS'] = '0'
    raise SystemExit(main())
