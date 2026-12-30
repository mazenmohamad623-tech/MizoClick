"""Configuration values edited only by the local user."""
from dataclasses import dataclass, asdict
from pathlib import Path
import json
import re


def validate_model(name):
    if (type(name) is not str or len(name) > 100 or
            not re.fullmatch(r'[a-zA-Z0-9][\w.-]*(?::[a-zA-Z0-9][\w.-]*)?', name, re.ASCII) or
            'cloud' in name.casefold()):
        raise ValueError('Use a local Ollama tag such as qwen3.5:2b or gemma3:4b.')
    return name


def hotkey(spec):
    if type(spec) is not str:
        raise ValueError('Hotkey must be text.')
    atoms = [part.strip().upper() for part in spec.split('+')]
    mods = {'ALT': 1, 'CTRL': 2, 'SHIFT': 4, 'WIN': 8}
    keys = {'SPACE': 0x20, **{f'F{i}': 0x6f+i for i in range(1, 13)},
            **{c: ord(c) for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'}}
    if (len(atoms) < 2 or atoms[-1] not in keys or len(set(atoms)) != len(atoms) or
            any(m not in mods for m in atoms[:-1])):
        raise ValueError('Hotkey needs Ctrl, Alt, Shift or Win plus A–Z, 0–9, F1–F12 or Space.')
    return 0x4000 | sum(mods[m] for m in atoms[:-1]), keys[atoms[-1]]


@dataclass(frozen=True)
class Config:
    model: str = 'qwen3.5:2b'
    keep_alive: str = '20m'
    num_ctx: int = 2048
    language: str = 'ar'
    radial_hotkey: str = 'Ctrl+Alt+Space'
    command_hotkey: str = 'Ctrl+Alt+K'
    mouse_button: str = 'XButton2'
    hold_ms: int = 400
    voice_hotkey: str = 'Ctrl+Alt+V'
    speech_model: str = 'small'

    def __post_init__(self):
        validate_model(self.model)
        if type(self.keep_alive) is not str or not re.fullmatch(r'(?:0|-1|[1-9][0-9]{0,3}[smh])', self.keep_alive):
            raise ValueError('keep_alive: choose a duration like 20m, 0, or -1.')
        if type(self.num_ctx) is not int or self.num_ctx not in (1024, 2048, 4096, 8192):
            raise ValueError('num_ctx must be 1024, 2048, 4096 or 8192.')
        if self.language not in ('ar', 'en'):
            raise ValueError('language must be ar or en.')
        if self.speech_model not in ('base', 'small', 'medium'):
            raise ValueError('speech_model must be base, small or medium.')
        if len({hotkey(self.radial_hotkey), hotkey(self.command_hotkey), hotkey(self.voice_hotkey)}) != 3:
            raise ValueError('Choose different hotkeys.')
        if self.mouse_button not in ('Off', 'XButton1', 'XButton2'):
            raise ValueError('mouse_button must be Off, XButton1 or XButton2.')
        if type(self.hold_ms) is not int or not 200 <= self.hold_ms <= 1500:
            raise ValueError('hold_ms must be between 200 and 1500.')

    @classmethod
    def load(cls, path):
        p = Path(path)
        return cls(**json.loads(p.read_text(encoding='utf-8-sig'))) if p.exists() else cls()

    def save(self, path):
        p = Path(path)
        tmp = p.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        tmp.replace(p)
