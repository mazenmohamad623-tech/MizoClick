"""Ollama native chat API. Production transport cannot leave IPv4 loopback."""
import base64
import http.client
import json


class OllamaError(RuntimeError):
    pass


class Cancelled(OllamaError):
    pass


def user_message(text, image=None):
    message = {'role': 'user', 'content': text}
    if image is not None:
        if not isinstance(image, bytes) or len(image) > 6_000_000:
            raise ValueError('Image exceeds the local request limit.')
        message['images'] = [base64.b64encode(image).decode('ascii')]
    return message


class Ollama:
    def __init__(self, cfg, *, connection=None):
        self.cfg = cfg
        # Injection is for tests only. No endpoint/model tool can configure this.
        self.connection = connection or (lambda: http.client.HTTPConnection('127.0.0.1', 11434, timeout=90))

    def _request(self, method, path, body=None):
        conn = self.connection()
        try:
            conn.request(method, path, None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8'),
                         {'Content-Type': 'application/json', 'Accept-Encoding': 'identity'})
            res = conn.getresponse()
            if res.status != 200:
                detail = res.read(4096).decode('utf-8', 'replace')
                raise OllamaError(f'Ollama HTTP {res.status}: {detail}')
            return conn, res
        except BaseException:
            conn.close()
            raise

    def _local_model(self):
        conn, res = self._request('GET', '/api/tags')
        try:
            obj = json.loads(res.read(2_000_001))
            tag = self.cfg.model if ':' in self.cfg.model else self.cfg.model + ':latest'
            for row in obj.get('models', []):
                if (row.get('name') or row.get('model')) == tag:
                    if (row.get('remote_model') or row.get('remote_host') or
                            type(row.get('size')) is not int or row['size'] <= 0):
                        raise OllamaError('This tag is not verified as a downloaded model. Use a local model and disable Ollama cloud features.')
                    return
            raise OllamaError(f'Model not installed locally: {tag}. See README for setup.')
        finally:
            conn.close()

    def chat(self, messages, *, tools=None, on_text=lambda _text: None, stop=None):
        try:
            if stop and stop.is_set():
                raise Cancelled('Stopped.')
            self._local_model()
            if stop and stop.is_set():
                raise Cancelled('Stopped.')
            payload = {'model': self.cfg.model, 'messages': messages, 'stream': True,
                       'keep_alive': -1 if self.cfg.keep_alive == '-1' else
                                     0 if self.cfg.keep_alive == '0' else self.cfg.keep_alive,
                       'options': {'num_ctx': self.cfg.num_ctx, 'num_predict': 512}}
            if self.cfg.model.startswith('qwen3.5:'):
                payload['think'] = False
            if tools:
                payload['tools'] = tools
            conn, res = self._request('POST', '/api/chat', payload)
            try:
                content, thinking, calls = [], [], []
                total, done = 0, False
                while True:
                    if stop and stop.is_set():
                        raise Cancelled('Stopped.')
                    line = res.readline(1_000_001)
                    total += len(line)
                    if not line:
                        break
                    if len(line) > 1_000_000 or total > 4_000_000:
                        raise OllamaError('Ollama response exceeded the size limit.')
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if row.get('error'):
                        raise OllamaError(str(row['error'])[:1200])
                    msg = row.get('message', {})
                    part = msg.get('content', '')
                    if part:
                        content.append(part)
                        on_text(part)
                    if msg.get('thinking'):
                        thinking.append(msg['thinking'])
                    if msg.get('tool_calls'):
                        if not isinstance(msg['tool_calls'], list):
                            raise ValueError('Malformed tool_calls')
                        calls.extend(msg['tool_calls'])
                    if row.get('done') is True:
                        done = True
                        break
                if not done:
                    raise OllamaError('Ollama stopped before completing the response.')
                result = {'role': 'assistant', 'content': ''.join(content)}
                if thinking:
                    result['thinking'] = ''.join(thinking)
                if calls:
                    result['tool_calls'] = calls
                return result
            finally:
                conn.close()
        except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException) as exc:
            raise OllamaError(f'Local Ollama error: {str(exc)[:700]}') from exc
