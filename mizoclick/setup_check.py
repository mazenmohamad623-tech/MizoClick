"""First-run helper: detect Ollama and the model, and say what to do. Loopback only."""
import http.client
import json

OLLAMA_DOWNLOAD = 'https://ollama.com/download/windows'


def check(model, connection=None):
    """Return (state, message). state: ok | no_ollama | no_model | cloud_tag."""
    conn = (connection or (lambda: http.client.HTTPConnection('127.0.0.1', 11434, timeout=3)))()
    try:
        conn.request('GET', '/api/tags'); res = conn.getresponse()
        if res.status != 200:
            return 'no_ollama', 'Ollama answered with an error. Start the Ollama app and retry.'
        rows = json.loads(res.read(2_000_001)).get('models', [])
    except (OSError, ValueError, http.client.HTTPException):
        return 'no_ollama', (f'Ollama is not running at 127.0.0.1:11434.\n1. Install it once from {OLLAMA_DOWNLOAD}\n'
                             '2. Start Ollama, then reopen MizoClick.')
    finally:
        conn.close()
    tag = model if ':' in model else model + ':latest'
    if not any((r.get('name') or r.get('model')) == tag for r in rows):
        return 'no_model', f'Model not downloaded. Open Command Prompt and run (one-time download):\n    ollama pull {model}'
    return 'ok', f'Ollama is ready with {model}.'
