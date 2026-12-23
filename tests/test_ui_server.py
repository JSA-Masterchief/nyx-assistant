import json

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from nyx.ui.server import Bus, create_app

TOKEN, PORT = "s3cret-token", 8765
ORIGIN = {"origin": f"http://127.0.0.1:{PORT}"}


@pytest.fixture
def client():
    got = []
    app = create_app(Bus(), got.append, TOKEN, PORT, hello=lambda: {"state": "idle", "voice": True})
    c = TestClient(app)
    c.received = got
    return c


def test_page_needs_the_token(client):
    assert client.get("/").status_code == 403
    assert client.get("/?t=wrong").status_code == 403
    r = client.get(f"/?t={TOKEN}")
    assert r.status_code == 200 and "avatar.js" in r.text
    assert client.get("/hologram.js").status_code == 200        # the fallback
    assert client.get("/avatar.js").headers["cache-control"] == "no-cache"   # never a stale figure
    assert client.get("/vendor/three.module.min.js").status_code == 200


def test_socket_accepts_its_own_page(client):
    with client.websocket_connect(f"/ws?t={TOKEN}", headers=ORIGIN) as ws:
        hello = json.loads(ws.receive_text())
        assert hello["type"] == "hello" and hello["state"] == "idle"
        ws.send_text(json.dumps({"type": "text", "text": "hi"}))
        ws.send_text("not json")
    assert {"type": "text", "text": "hi"} in client.received


@pytest.mark.parametrize("path,headers", [
    (f"/ws?t={TOKEN}", {"origin": "https://evil.example"}),        # another website
    (f"/ws?t={TOKEN}", {}),                                        # no origin at all
    ("/ws?t=guess", ORIGIN),                                       # right page, wrong token
])
def test_socket_rejects_strangers(client, path, headers):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path, headers=headers) as ws:
            ws.receive_text()
    assert client.received == []


def test_avatar_is_served_only_once_cached(tmp_path):
    glb = tmp_path / "avatar.glb"
    c = TestClient(create_app(Bus(), lambda m: None, TOKEN, PORT, avatar=glb))
    assert c.get("/avatar.glb").status_code == 404
    glb.write_bytes(b"glTF" + b"\0" * 100)
    r = c.get("/avatar.glb")
    assert r.status_code == 200 and r.content.startswith(b"glTF")
