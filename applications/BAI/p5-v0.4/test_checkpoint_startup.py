"""Exercise unified fixture startup without the owner's stores or port."""
from http.client import HTTPConnection
from secrets import token_urlsafe
import sys
from threading import Thread

import modules542
import server543
from access import admin_token


def test_fixture_startup(tmp_path, monkeypatch):
    private = tmp_path / "k1-private"
    private.mkdir(mode=0o700)
    admin_token(private / "champion.sqlite")
    monkeypatch.setattr(server543, "STORAGE", tmp_path)
    monkeypatch.setattr(server543, "load_password", lambda path: token_urlsafe())
    monkeypatch.delenv("BAI_SEEKER_MEDIA_ROOT", raising=False)
    monkeypatch.setattr(sys, "argv", ["server54.py", "--fixture"])
    longitudinal = modules542.LongitudinalApp
    monkeypatch.setattr(modules542, "LongitudinalApp",
                        lambda live, source, checkpoint: longitudinal(live, None, checkpoint))
    bind = server543.server_for

    def local_server(app, port):
        server = bind(app, 0)
        serve = server.serve_forever

        def smoke():
            assert not app.pilot_enabled
            thread = Thread(target=serve)
            thread.start()
            try:
                for path in ("/", "/seeker/ask"):
                    client = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    try:
                        client.request("GET", path)
                        assert client.getresponse().status == 200
                    finally:
                        client.close()
            finally:
                server.shutdown()
                thread.join()

        server.serve_forever = smoke
        return server

    monkeypatch.setattr(server543, "server_for", local_server)
    server543.main()
