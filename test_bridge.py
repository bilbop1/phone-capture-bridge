import json
from pathlib import Path

import pytest

import bridge


def config():
    return json.loads((bridge.ROOT / "bridge.example.json").read_text())


def test_blank_endpoint(tmp_path):
    with pytest.raises(ValueError):
        bridge.scan(config(), {}, tmp_path, lambda *a: pytest.fail("unexpected call"))


@pytest.mark.parametrize("partial", [True, False])
def test_follow(tmp_path, partial):
    cfg = dict(config(), endpoint="camera.invalid:1234", strip=False)
    pulls = []
    def fake(*args):
        if args[1] == "connect":
            return ""
        assert args[1:3] == ("-s", cfg["endpoint"])
        if args[3] == "pull":
            pulls.append(args[4])
            Path(args[5]).write_bytes(b"a" if partial else b"abc")
        elif args[4].startswith("ls "):
            return "clip one.mp4\nnotes.txt\n"
        else:
            assert args[4].startswith("stat ")
            return "3 20"
    state = bridge.scan(cfg, {}, tmp_path, fake)
    assert not pulls
    state = bridge.scan(cfg, state, tmp_path, fake)
    bridge.scan(cfg, state, tmp_path, fake)
    assert len(pulls) == 1
    files = list((tmp_path / "captures").iterdir())
    assert [p.read_bytes() for p in files] == ([] if partial else [b"abc"])


def test_strip(tmp_path):
    raw = tmp_path / "raw.mp4"
    out = tmp_path / "out.mp4"
    bridge.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1",
               "-threads", "1", "-metadata", "location=+00.0000+000.0000/", str(raw))
    def tags(path):
        return bridge.run("ffprobe", "-v", "error", "-show_format", "-show_streams", str(path))
    assert "location=" in tags(raw)
    bridge.clean(raw, out, "ffmpeg")
    assert "TAG:location" not in tags(out)
    photo = tmp_path / "photo.jpg"
    bridge.clean(raw, photo, "ffmpeg")
    assert photo.read_bytes().startswith(b"\xff\xd8")
    # Insert a synthetic EXIF application segment.
    data = photo.read_bytes()
    photo.write_bytes(data[:2] + b"\xff\xe1\x00\x10Exif\x00\x00II*\x00\x08\x00\x00\x00" + data[2:])
    result = tmp_path / "result.jpg"
    bridge.clean(photo, result, "ffmpeg")
    assert b"Exif" not in result.read_bytes()


def test_launcher():
    root = bridge.ROOT / "launcher"
    assert json.loads((root / "app.webmanifest").read_text())["start_url"] == "./"
    assert json.loads((root / "links.example.json").read_text())[0]["url"].startswith("https://")
    assert "links.js" in (root / "index.html").read_text()

def test_launcher_http(tmp_path):
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    import shutil
    import threading
    from http.client import HTTPConnection

    site = tmp_path / "site"
    shutil.copytree(bridge.ROOT / "launcher", site)
    shutil.copyfile(site / "links.example.json", site / "links.json")
    handler = partial(SimpleHTTPRequestHandler, directory=str(site))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
        thread = threading.Thread(target=http.serve_forever)
        thread.start()
        try:
            for path in ("/", "/links.js", "/links.json", "/app.webmanifest"):
                conn = HTTPConnection(*http.server_address, timeout=5)
                conn.request("GET", path)
                response = conn.getresponse()
                assert response.status == 200
                body = response.read()
                assert body
                if path.endswith(("json", "webmanifest")):
                    assert json.loads(body)
                conn.close()
        finally:
            http.shutdown()
            thread.join()
