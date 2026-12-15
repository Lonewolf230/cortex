'''
    Shared test setup: the tests must not call OpenAI, so they also run in CI with a made-up key.
'''
from types import SimpleNamespace

import pytest

from cortex import guardrails


@pytest.fixture(autouse=True)
def no_moderation_call(monkeypatch):
    '''
        check_input asks OpenAI's moderation endpoint and refuses the message when it cannot (fail closed). Here it always answers "not flagged".
    '''
    verdict = SimpleNamespace(results=[SimpleNamespace(flagged=False)])
    monkeypatch.setattr(guardrails.client, "moderations", SimpleNamespace(create=lambda **kwargs: verdict))
