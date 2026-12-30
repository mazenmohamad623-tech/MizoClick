"""Typed proposals, conservative file boundaries, and host-owned approvals."""
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Callable
from urllib.parse import urlsplit, urlencode, quote


class PolicyError(ValueError):
    pass


@dataclass(frozen=True)
class Field:
    kind: str
    help: str


S = lambda h: Field('string', h)
SPECS = {
    'organize_desktop': ('Sort loose Desktop files by type after review.', {}),
    'open_folder': ('Open a permitted local directory in Explorer.', {'path': S('Exact path or Desktop/Documents/Downloads alias with optional child path')}),
    'open_app': ('Open an allowlisted app only: vscode, notepad, calculator.', {'name': S('vscode, notepad or calculator')}),
    'open_url': ('Open an HTTP(S) URL in the browser after review.', {'url': S('Full http:// or https:// URL')}),
    'search_files': ('Search file names only within a permitted local directory.', {'query': S('Literal substring, not a glob'), 'directory': S('Exact path or Desktop/Documents/Downloads alias')}),
    'create_folder': ('Create one folder whose parent already exists.', {'path': S('New folder path')}),
    'move_file': ('Move one file to a new, complete file path on the same drive.', {'src': S('Existing file path'), 'dst': S('Full destination file path; no overwrite')}),
    'rename_file': ('Rename one file in the same folder.', {'src': S('Existing file path'), 'new_name': S('New basename only')}),
    'delete_file': ('Move one existing file to the Windows Recycle Bin.', {'path': S('Exact file path')}),
    'draft_email_or_message': ('Open an email draft; never send.', {'target': S('One exact email address'), 'content': S('Exact draft body')}),
    'set_volume': ('Set the default output volume as an integer from 0 to 100.', {'percent': Field('integer', 'Percent from 0 to 100')}),
    'set_mute': ('Mute or unmute the default audio output.', {'muted': Field('boolean', 'True to mute; false to unmute')}),
    'capture_screen': ('Ask the user to select a screenshot region; do not send it to the model.', {}),
}


def schemas():
    return [{'type': 'function', 'function': {'name': name, 'description': desc,
            'parameters': {'type': 'object', 'properties': {
                key: {'type': field.kind, 'description': field.help} for key, field in fields.items()},
                'required': list(fields), 'additionalProperties': False}}}
            for name, (desc, fields) in SPECS.items()]


# Reject ASCII control codes and bidirectional marks that can disguise paths or URLs.
BAD_DISPLAY = re.compile(r'[\x00-\x1f\x7f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]')
DEVICE = re.compile(r'^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])$', re.I)
EMAIL = re.compile(r'[A-Za-z0-9.!#$%&*+/=?^_`{|}~\-]+@[A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}')


def valid_component(part):
    if (not part or part in ('.', '..') or part[-1] in '. ' or len(part) > 240 or
            re.search(r'[<>:"/\\|?*]', part) or BAD_DISPLAY.search(part) or
            DEVICE.fullmatch(part.split('.')[0].rstrip())):
        raise PolicyError('Unsafe Windows path component.')
    return part


def no_link(path):
    st = path.lstat()
    if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
        raise PolicyError(f'Symbolic links and Windows reparse points are blocked: {path}')
    return st


def fingerprint(path):
    st = no_link(path)
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def identity(path):
    st = no_link(path)
    return st.st_dev, st.st_ino


class Scope:
    def __init__(self, values, drive_fixed=lambda _p: True, excluded=()):
        self.roots = {name.casefold(): Path(p).absolute() for name, p in values.items() if p}
        self.excluded = tuple(Path(p).absolute() for p in excluded if p)
        self.drive_fixed = drive_fixed

    def root(self, name):
        if name not in self.roots:
            raise PolicyError(f'{name} is unavailable.')
        return self.checked(self.roots[name], 'dir')

    def parse(self, text, expected='any'):
        if type(text) is not str or not text or len(text) > 1000 or BAD_DISPLAY.search(text):
            raise PolicyError('Invalid local path.')
        if text.startswith(('/', '\\')) and (os.name == 'nt' or text.startswith(('//', '\\\\'))):
            raise PolicyError('UNC, device, and rooted relative paths are blocked.')
        raw = text.replace('\\', '/')
        bits = raw.split('/')
        if bits[0].casefold() in self.roots:
            p = self.roots[bits[0].casefold()].joinpath(*(valid_component(x) for x in bits[1:]))
        elif Path(raw).is_absolute():
            for part in Path(raw).parts[1:]:
                valid_component(part)
            if '..' in bits or '.' in bits:
                raise PolicyError('Use an exact path without traversal.')
            p = Path(raw)
        else:
            raise PolicyError('Use Desktop, Documents, Downloads, or an absolute path inside them.')
        return self.checked(p, expected)

    def checked(self, path, expected='any'):
        if not self.drive_fixed(path):
            raise PolicyError('Only local fixed drives are supported.')
        if not any(path == root or root in path.parents for root in self.roots.values()):
            raise PolicyError('Outside permitted folders: Desktop, Documents, Downloads.')
        if any(path == root or root in path.parents for root in self.excluded):
            raise PolicyError('Known OneDrive locations are blocked; use a non-synced local folder.')
        for part in path.parts[1:]:
            valid_component(part)
        for base in reversed(path.parents):
            if not stat.S_ISDIR(no_link(base).st_mode):
                raise PolicyError(f'Not a directory: {base}')
        try:
            mode = no_link(path).st_mode
        except FileNotFoundError:
            if expected in ('new', 'any'):
                # Some Windows volumes allow short-name aliases; lstat above fails closed on matches.
                return path
            raise PolicyError(f'Does not exist: {path}') from None
        if expected == 'new':
            raise PolicyError(f'Already exists; nothing will be overwritten: {path}')
        if expected == 'file' and not stat.S_ISREG(mode):
            raise PolicyError(f'Not a regular file: {path}')
        if expected == 'dir' and not stat.S_ISDIR(mode):
            raise PolicyError(f'Not a directory: {path}')
        return path


@dataclass(frozen=True)
class Plan:
    name: str
    details: str
    apply: Callable[[], str]
    needs_confirmation: bool = True


class Actions:
    def __init__(self, scope, platform):
        self.scope = scope
        self.platform = platform
        self._pending: dict[object, Plan] = {}

    def propose(self, name, data):
        if type(name) is not str or name not in SPECS or type(data) is not dict:
            raise PolicyError('Unknown or malformed tool call.')
        fields = SPECS[name][1]
        if data.keys() != fields.keys():
            raise PolicyError('Missing or unexpected tool arguments.')
        types = {'string': str, 'integer': int, 'boolean': bool}
        for key, field in fields.items():
            v = data[key]
            if type(v) is not types[field.kind] or (isinstance(v, str) and (not v or len(v) > 2000 or '\0' in v)):
                raise PolicyError(f'Invalid value for {key}.')
        registry = {
            'organize_desktop': self._organize, 'open_folder': self._folder,
            'open_app': self._app, 'open_url': self._url, 'search_files': self._search,
            'create_folder': self._make, 'move_file': self._move, 'rename_file': self._rename,
            'delete_file': self._trash, 'draft_email_or_message': self._draft,
            'set_volume': self._volume, 'set_mute': self._mute, 'capture_screen': self._capture,
        }
        return registry[name](**data)

    def ticket(self, plan):
        # Tickets are ephemeral objects, not strings accepted from the model. One use.
        key = object()
        self._pending[key] = plan
        return key

    def resolve(self, key, accepted):
        plan = self._pending.pop(key, None)
        if plan is None:
            raise PolicyError('Approval is missing or expired.')
        if accepted is not True:
            return 'Canceled by user. No action was taken.'
        return plan.apply()

    def _folder(self, path):
        p = self.scope.parse(path, 'dir')
        pid = identity(p)
        def apply():
            if identity(self.scope.checked(p, 'dir')) != pid:
                raise PolicyError('Folder changed after preview.')
            self.platform.open_folder(p)
            return f'Opened folder: {p}'
        return Plan('open_folder', f'Open this local folder:\n{p}', apply)

    def _app(self, name):
        aliases = {'vs code': 'vscode', 'visual studio code': 'vscode', 'vscode': 'vscode',
                   'notepad': 'notepad', 'calculator': 'calculator'}
        key = aliases.get(name.strip().casefold())
        if key is None:
            raise PolicyError('Allowed apps: VS Code, Notepad and Calculator.')
        exe = self.platform.app_path(key)
        ident = fingerprint(exe)
        def apply():
            if self.platform.app_path(key) != exe or fingerprint(exe) != ident:
                raise PolicyError('App executable changed after preview.')
            self.platform.launch(exe)
            return f'Opened {key}.'
        return Plan('open_app', f'Launch {key}:\n{exe}\nNo command arguments.', apply)

    def _url(self, url):
        if len(url) > 1200 or BAD_DISPLAY.search(url) or any(c.isspace() for c in url) or '\\' in url:
            raise PolicyError('Ambiguous URL.')
        u = urlsplit(url)
        if u.scheme not in ('http', 'https') or not u.hostname or u.username is not None or '%' in u.netloc:
            raise PolicyError('Only full HTTP(S) URLs without embedded credentials are allowed.')
        try:
            u.port
            host = u.hostname.encode('idna').decode('ascii')
        except (UnicodeError, ValueError) as exc:
            raise PolicyError('Invalid URL host or port.') from exc
        def apply():
            self.platform.open_link(url)
            return 'Opened the browser. No message was sent by MizoClick.'
        return Plan('open_url', f'Open this URL in your browser. It may go online.\nHost: {host}\n\n{url}', apply)

    def _search(self, query, directory):
        if len(query) > 150 or BAD_DISPLAY.search(query):
            raise PolicyError('Use a short name or name fragment.')
        base = self.scope.parse(directory, 'dir')
        bid = identity(base)
        def apply():
            if identity(self.scope.checked(base, 'dir')) != bid:
                raise PolicyError('Search folder changed after preview.')
            results, pending, visited = [], [base], 0
            limited = False
            while pending and not limited:
                cur = pending.pop()
                try:
                    self.scope.checked(cur, 'dir')
                    with os.scandir(cur) as entries:
                        for item in entries:
                            visited += 1
                            if visited > 3500 or len(results) >= 20:
                                limited = True
                                break
                            try:
                                p = self.scope.checked(Path(item.path), 'any')
                                mode = no_link(p).st_mode
                                if stat.S_ISDIR(mode):
                                    pending.append(p)
                                elif stat.S_ISREG(mode) and query.casefold() in item.name.casefold():
                                    results.append(str(p))
                            except (OSError, PolicyError):
                                continue
                except (OSError, PolicyError):
                    continue
            return ('\n'.join(results) or 'No matching filenames found.') + (
                '\nSearch capped at 20 matches or 3500 inspected entries.' if limited else '')
        return Plan('search_files', f'Find filenames containing {query!r} in:\n{base}\nOnly names and paths, never file contents. If using the AI lane, results go to local Ollama.', apply)

    def _make(self, path):
        p = self.scope.parse(path, 'new')
        parent = identity(p.parent)
        def apply():
            self.scope.checked(p, 'new')
            if identity(p.parent) != parent:
                raise PolicyError('Parent changed after preview.')
            p.mkdir()
            return f'Created folder: {p}'
        return Plan('create_folder', f'Create this folder:\n{p}', apply)

    def _movement(self, a, b, name):
        fp, pid = fingerprint(a), identity(b.parent)
        if no_link(a).st_dev != no_link(b.parent).st_dev:
            raise PolicyError('Moves across drives are not supported.')
        def apply():
            self.scope.checked(a, 'file')
            self.scope.checked(b, 'new')
            if fingerprint(a) != fp or identity(b.parent) != pid:
                raise PolicyError('Source or destination changed after preview.')
            self.platform.move(a, b)
            return f'Moved {a} to {b}'
        return Plan(name, f'From:\n{a}\n\nTo:\n{b}\n\nNo overwrite.', apply)

    def _move(self, src, dst):
        return self._movement(self.scope.parse(src, 'file'), self.scope.parse(dst, 'new'), 'move_file')

    def _rename(self, src, new_name):
        a = self.scope.parse(src, 'file')
        b = self.scope.checked(a.with_name(valid_component(new_name)), 'new')
        return self._movement(a, b, 'rename_file')

    def _trash(self, path):
        p = self.scope.parse(path, 'file')
        fp = fingerprint(p)
        def apply():
            if fingerprint(self.scope.checked(p, 'file')) != fp:
                raise PolicyError('File changed after preview.')
            self.platform.trash(p)
            return f'Moved to the Recycle Bin: {p}'
        return Plan('delete_file', f'Move this file to the Recycle Bin only:\n{p}\nNo permanent-delete fallback.', apply)

    def _organize(self):
        base = self.scope.root('desktop')
        base_id = identity(base)
        types = {k: group for group, extensions in {
            'Images': '.png .gif .jpg .jpeg .webp .bmp .heic .svg', 'PDF': '.pdf',
            'Documents': '.doc .docx .odt .txt .rtf .ppt .pptx .xlsx .csv .md',
            'Archives': '.zip .7z .rar .gz .tar', 'Audio': '.mp3 .m4a .wav .ogg .flac',
            'Video': '.mp4 .mov .webm .mkv'}.items() for k in extensions.split()}
        planned, folders, skipped = [], {}, 0
        with os.scandir(base) as entries:
            for i, item in enumerate(entries):
                if i >= 1500:
                    raise PolicyError('Desktop scan limit: 1500 entries. Nothing changed.')
                a = Path(item.path)
                group = types.get(a.suffix.lower())
                if not group:
                    continue
                try:
                    self.scope.checked(a, 'file')
                    st = no_link(a)
                    if a.name.startswith('.') or getattr(st, 'st_file_attributes', 0) & 0x6:
                        skipped += 1
                        continue
                    dest = self.scope.checked(base / group)
                    did = None
                    if dest.exists():
                        self.scope.checked(dest, 'dir')
                        did = identity(dest)
                    b = dest / a.name
                    if os.path.lexists(b):
                        skipped += 1
                        continue
                    if len(planned) >= 75:
                        raise PolicyError('Desktop batch limit: 75 files. No action was taken.')
                    folders[dest] = did
                    planned.append((a, b, fingerprint(a)))
                except OSError:
                    skipped += 1
                except PolicyError as exc:
                    if 'batch limit' in str(exc):
                        raise
                    skipped += 1
        planned.sort(key=lambda pair: str(pair[0]).casefold())
        if not planned:
            return Plan('organize_desktop', 'No eligible loose files to organize.', lambda: 'No eligible Desktop files.', False)
        def apply():
            def verify_all():
                if identity(self.scope.root('desktop')) != base_id:
                    raise PolicyError('Desktop changed after preview.')
                for folder, old in folders.items():
                    self.scope.checked(folder, 'new' if old is None else 'dir')
                    if old is not None and identity(folder) != old:
                        raise PolicyError('A category folder changed after preview.')
                for a, b, fp in planned:
                    if fingerprint(self.scope.checked(a, 'file')) != fp or os.path.lexists(b):
                        raise PolicyError('Desktop file or its destination changed after preview.')
            verify_all()
            made, moved = [], []
            ids = dict(folders)
            try:
                for folder, old in folders.items():
                    if old is None:
                        self.scope.checked(folder, 'new').mkdir()
                        made.append(str(folder))
                        ids[folder] = identity(folder)
                for a, b, fp in planned:
                    self.scope.checked(b, 'new')
                    if identity(b.parent) != ids[b.parent] or fingerprint(self.scope.checked(a, 'file')) != fp:
                        raise PolicyError('File or folder changed during the batch.')
                    self.platform.move(a, b)
                    moved.append(f'{a.name} → {b.parent.name}')
            except Exception as exc:
                return f'Stopped after moving {len(moved)} of {len(planned)}; made {len(made)} folders. {exc}\n' + '\n'.join(moved)
            return f'Moved {len(moved)} files; made {len(made)} folders; skipped {skipped} unavailable or conflicting candidates.\n' + '\n'.join(moved)
        rows = '\n'.join(f'{a.name} → {b.parent.name}\\{b.name}' for a, b, _ in planned)
        return Plan('organize_desktop', f'Desktop: {base}\nMove {len(planned)} files; create {sum(x is None for x in folders.values())} category folders. No overwrite.\n\n{rows}', apply)

    def _draft(self, target, content):
        if len(target) > 254 or not EMAIL.fullmatch(target) or BAD_DISPLAY.search(target):
            raise PolicyError('Provide one valid email address; no CC/BCC or custom protocol.')
        if BAD_DISPLAY.search(content.replace('\n', '').replace('\r', '').replace('\t', '')):
            raise PolicyError('Draft contains unsupported control characters.')
        link = 'mailto:' + quote(target, safe='@.-_+') + '?' + urlencode({'body': content}, quote_via=quote)
        if len(link) > 7500:
            raise PolicyError('Draft is too long for a mailto link.')
        def apply():
            self.platform.open_link(link)
            return 'Opened a prefilled email draft. Nothing was sent by MizoClick.'
        return Plan('draft_email_or_message', f'Open an email draft in your default mail app. Do not send it.\nTo: {target}\n\n{content}', apply)

    def _volume(self, percent):
        if not 0 <= percent <= 100:
            raise PolicyError('Volume must be 0–100.')
        return Plan('set_volume', f'Set local output volume to {percent}%.', lambda: self.platform.volume(percent), False)

    def _mute(self, muted):
        return Plan('set_mute', 'Mute local output.' if muted else 'Unmute local output.',
                    lambda: self.platform.mute(muted), False)

    def _capture(self):
        return Plan('capture_screen', 'Select a region to capture. The image stays in the preview.', self.platform.request_capture)
