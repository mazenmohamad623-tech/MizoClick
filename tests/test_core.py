import json, threading, http.server, http.client, os, pytest
from mizoclick.config import Config
from mizoclick.ollama import Ollama, OllamaError, user_message
from mizoclick.actions import Actions, Scope, PolicyError, schemas
from mizoclick import direct, setup_check
from mizoclick.agent import Agent


class FakeOllama(http.server.BaseHTTPRequestHandler):
    seen = []
    def log_message(self, *a): pass
    def do_GET(self):
        body = json.dumps({'models': [{'name': 'qwen3.5:2b', 'size': 2700000000}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        FakeOllama.seen.append(req)
        self.send_response(200); self.end_headers()
        if req.get('tools'):
            rows = [{'message': {'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'open_app', 'arguments': {'name': 'notepad'}}}]}, 'done': False}]
        else:
            rows = [{'message': {'content': 'مر'}, 'done': False}, {'message': {'content': 'حبا'}, 'done': False}]
        rows.append({'done': True})
        for r in rows: self.wfile.write((json.dumps(r) + '\n').encode())


@pytest.fixture
def server():
    s = http.server.HTTPServer(('127.0.0.1', 0), FakeOllama)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield lambda: http.client.HTTPConnection('127.0.0.1', s.server_port, timeout=5)
    s.shutdown()


def test_config_defaults_and_validation():
    assert Config().model == 'qwen3.5:2b'
    for bad in ('x;rm', 'llama3:cloud', 'a'*200):
        with pytest.raises(ValueError): Config(model=bad)
    with pytest.raises(ValueError): Config(radial_hotkey='A')


def test_streaming_vision_and_keepalive(server):
    got = []
    c = Ollama(Config(), connection=server)
    out = c.chat([user_message('hi', b'\x89PNG')], on_text=got.append)
    assert out['content'] == 'مرحبا' and got == ['مر', 'حبا']
    req = FakeOllama.seen[-1]
    assert req['keep_alive'] == '20m' and req['stream'] is True and req['messages'][0]['images']


def test_tool_call_is_only_a_proposal(server, tmp_path):
    class P:
        def app_path(self, n): p = tmp_path/'n.exe'; p.write_bytes(b'x'); return p
        def launch(self, e): raise AssertionError('must not launch before approval')
    a = Actions(Scope({'Desktop': tmp_path}), P())
    plan, note = Agent(Ollama(Config(), connection=server), a).propose('some free text')
    assert note == 'model' and plan.name == 'open_app' and plan.needs_confirmation


def test_unknown_model_missing_model(server):
    c = Ollama(Config(model='gemma3:4b'), connection=server)
    with pytest.raises(OllamaError): c.chat([{'role': 'user', 'content': 'x'}])
    assert setup_check.check('gemma3:4b', server)[0] == 'no_model'
    assert setup_check.check('qwen3.5:2b', server)[0] == 'ok'


def test_direct_lane():
    assert direct.parse('اكتم الصوت') == ('set_mute', {'muted': True})
    assert direct.parse('delete my files') is None


class Plat:
    def __init__(self): self.log = []
    def move(self, a, b): os.rename(a, b); self.log.append('move')
    def trash(self, p): self.log.append(('trash', p))
    def open_link(self, l): self.log.append(l)
    def open_folder(self, p): self.log.append(p)


def mk(tmp_path):
    d = tmp_path/'Desktop'; d.mkdir(); pl = Plat()
    return d, pl, Actions(Scope({'Desktop': d, 'Documents': tmp_path/'Documents'}), pl)


def test_organize_requires_approval_and_moves(tmp_path):
    d, pl, a = mk(tmp_path)
    (d/'a.png').write_bytes(b'1'); (d/'b.pdf').write_bytes(b'2'); (d/'c.xyz').write_bytes(b'3')
    plan = a.propose('organize_desktop', {})
    assert (d/'a.png').exists() and not pl.log           # preview changed nothing
    k = a.ticket(plan); assert 'Canceled' in a.resolve(k, False) and (d/'a.png').exists()
    k = a.ticket(plan); a.resolve(k, True)
    assert (d/'Images'/'a.png').exists() and (d/'PDF'/'b.pdf').exists() and (d/'c.xyz').exists()
    with pytest.raises(PolicyError): a.resolve(k, True)  # single-use


def test_rejects_traversal_unknown_args_and_stale_changes(tmp_path):
    d, pl, a = mk(tmp_path)
    for p in ('Desktop/../secret', '..', 'C:/Windows', '//server/share/x'):
        with pytest.raises(PolicyError): a.propose('delete_file', {'path': p})
    with pytest.raises(PolicyError): a.propose('delete_file', {'path': 'x', 'force': True})
    with pytest.raises(PolicyError): a.propose('run_shell', {'cmd': 'dir'})
    f = d/'x.txt'; f.write_text('1'); plan = a.propose('delete_file', {'path': 'Desktop/x.txt'})
    f.write_text('changed!')
    with pytest.raises(PolicyError): plan.apply()
    assert not pl.log


def test_no_overwrite_and_symlink_block(tmp_path):
    d, pl, a = mk(tmp_path)
    (d/'a.txt').write_text('a'); (d/'b.txt').write_text('b')
    with pytest.raises(PolicyError): a.propose('rename_file', {'src': 'Desktop/a.txt', 'new_name': 'b.txt'})
    (d/'ln').symlink_to(tmp_path)
    with pytest.raises(PolicyError): a.propose('open_folder', {'path': 'Desktop/ln'})


def test_url_and_email_rules(tmp_path):
    d, pl, a = mk(tmp_path)
    for u in ('file:///etc/passwd', 'javascript:alert(1)', 'https://user:p@evil.com', 'https://a b.com'):
        with pytest.raises(PolicyError): a.propose('open_url', {'url': u})
    with pytest.raises(PolicyError): a.propose('draft_email_or_message', {'target': 'a@b.com,c@d.com', 'content': 'x'})
    plan = a.propose('draft_email_or_message', {'target': 'a@b.com', 'content': 'hello'})
    assert 'Do not send' in plan.details and not pl.log


def test_schema_has_no_shell_or_run_tool():
    names = {s['function']['name'] for s in schemas()}
    assert not names & {'run_code', 'shell', 'exec', 'send_email'}


def test_model_proposals_always_need_confirmation(server, tmp_path):
    class P:
        def app_path(self, n): raise AssertionError
    from mizoclick.actions import Plan
    class A(Actions):
        def propose(self, name, data):
            return Plan(name, 'x', lambda: 'ok', False)
    plan, note = Agent(Ollama(Config(), connection=server), A(Scope({'Desktop': tmp_path}), P())).propose('free text')
    assert note == 'model' and plan.needs_confirmation
