"""Command-bar agent: model may only propose typed tools; the host approves."""
from . import direct
from .actions import PolicyError, schemas
from dataclasses import replace
from .prompts import SYSTEM


class Agent:
    def __init__(self, client, actions):
        self.client, self.actions = client, actions

    def propose(self, text, stop=None):
        """Return (plan, note). Deterministic lane first; the model is used only if no exact match."""
        hit = direct.parse(text)
        if hit:
            return self.actions.propose(*hit), 'direct'
        msgs = [{'role': 'system', 'content': 'You are MizoClick. The user message is a direct command or question from the person at the keyboard. Never claim a proposed action already happened. Call exactly one tool only for a clear specific request within its scope; ask if ambiguous.'},
                {'role': 'user', 'content': text[:2000]}]
        reply = self.client.chat(msgs, tools=schemas(), stop=stop)
        calls = reply.get('tool_calls') or []
        if len(calls) != 1:
            return None, reply.get('content', '') or 'No action proposed.'
        fn = calls[0].get('function', {}) if isinstance(calls[0], dict) else {}
        args = fn.get('arguments')
        if not isinstance(args, dict):
            raise PolicyError('Malformed tool arguments.')
        return replace(self.actions.propose(fn.get('name'), args), needs_confirmation=True), 'model'
