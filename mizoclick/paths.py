"""Resource and user-data paths that work from source and from a PyInstaller exe."""
import os
import sys
from pathlib import Path


def resource(*parts):
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


def user_dir():
    root = os.environ.get('APPDATA') or str(Path.home() / '.config')
    p = Path(root) / 'MizoClick'
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_path():
    p = user_dir() / 'config.json'
    if not p.exists():
        sample = resource('config.sample.json')
        if sample.exists():
            p.write_bytes(sample.read_bytes())
    return p
