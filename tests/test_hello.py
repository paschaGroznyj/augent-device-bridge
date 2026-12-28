import json

import pytest
import websocket


from device_bridge.core import BridgeClient, ProtocolError
from device_bridge.version import __version__

SID = '01234567-89ab-cdef-0123-456789abcdef'
DID = 'fedcba98-7654-3210-fedc-ba9876543210'


class WS:
    def __init__(self, frames):
        self.frames = [json.dumps(f) for f in frames]
        self.sent = []

    def recv(self):
        return self.frames.pop(0) if self.frames else ''

    def send(self, data):
        self.sent.append(json.loads(data))


def _hello(**extra):
    return {'type': 'hello', 'device_id': DID, 'session_id': SID, 'heartbeat_interval': 5, **extra}


def _run(frames):
    ws = WS(frames)
    c = BridgeClient('https://example.org', 'x' * 32)
    with pytest.raises(websocket.WebSocketConnectionClosedException):
        c._session(ws)
    return ws.sent


def test_old_gateway_gets_no_version():
    # Gateways without "accepts" close 1008 on unknown hello keys.
    sent = _run([_hello()])
    assert sent[0]['type'] == 'hello' and 'version' not in sent[0]


def test_version_sent_when_gateway_accepts_it():
    sent = _run([_hello(accepts=['version'])])
    assert sent[0]['version'] == __version__


def test_unrelated_accepts_do_not_add_version():
    sent = _run([_hello(accepts=['future'])])
    assert 'version' not in sent[0]


@pytest.mark.parametrize('bad', ['version', None, [1], ['x' * 33], ['v'] * 17])
def test_bad_accepts_is_protocol_error(bad):
    ws = WS([_hello(accepts=bad)])
    with pytest.raises(ProtocolError):
        BridgeClient('https://example.org', 'x' * 32)._session(ws)
    assert ws.sent == []
