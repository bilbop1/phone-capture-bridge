import argparse
import hashlib
import json
from datetime import datetime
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


def fake_phone(files, pulls):
    """Serve {name: (size, modified)} and record every pull."""
    def call(*args):
        if args[1] == "connect":
            return ""
        if args[3] == "pull":
            name = args[4].rsplit("/", 1)[1]
            pulls.append(name)
            Path(args[5]).write_bytes(b"a" * files[name][0])
            return ""
        if args[4].startswith("ls "):
            return "\n".join(files)
        return "%d %d" % files[args[4].rsplit("/", 1)[1].rstrip("'")]
    return call


def test_parse_since():
    assert bridge.parse_since("24h", now=100_000) == 100_000 - 86_400
    assert bridge.parse_since("2w", now=2_000_000) == 2_000_000 - 1_209_600
    assert bridge.parse_since("1970-01-02T00:00:00+00:00") == 86_400
    assert bridge.parse_since("1970-01-02T02:00:00+02:00") == 86_400
    assert bridge.parse_since("2026-01-31T09:00") == datetime(2026, 1, 31, 9).timestamp()
    assert bridge.parse_since("baseline") is None
    for bad in ("", "yesterday", "-1h", "1.5h", "24", "24H", "2026-13-01"):
        with pytest.raises(argparse.ArgumentTypeError):
            bridge.parse_since(bad)


def test_since_skips_older_files(tmp_path):
    cfg = dict(config(), endpoint="camera.invalid:1234", strip=False)
    files = {"old.mp4": (3, 99), "edge.mp4": (4, 100), "new.mp4": (5, 101)}
    for since, expected in ((None, ["old.mp4", "edge.mp4", "new.mp4"]), (100, ["edge.mp4", "new.mp4"])):
        pulls = []
        base = tmp_path / str(since)
        call = fake_phone(files, pulls)
        state = bridge.scan(cfg, {}, base, call, since=since)
        bridge.scan(cfg, state, base, call, since=since)
        assert pulls == expected
        assert len(list((base / "captures").iterdir())) == len(expected)


@pytest.fixture
def follow(tmp_path, monkeypatch):
    """Run follow against a fake phone, applying one step before each later scan."""
    base = dict(config(), endpoint="camera.invalid:1234", strip=False)
    real = bridge.scan

    def start(files, steps, *options, settings=None):
        cfg = base | (settings or {})
        (tmp_path / "bridge.json").write_text(json.dumps(cfg))
        pulls = []
        phone = fake_phone(files, pulls)
        modes = []
        queue = iter(steps)
        broken = []

        def call(*args):
            if broken:
                broken.pop()
                raise OSError("connection lost")
            return phone(*args)

        def scan(cfg, previous, **kwargs):
            modes.append(bridge.strip_mode(cfg))
            return real(cfg, previous, tmp_path, call, **kwargs)

        def sleep(seconds):
            step = next(queue, None)
            if step is None:
                raise KeyboardInterrupt
            if step == "drop":
                broken.append(True)
            else:
                files.update(step)

        monkeypatch.setattr(bridge, "ROOT", tmp_path)
        monkeypatch.setattr(bridge, "scan", scan)
        monkeypatch.setattr(bridge.time, "sleep", sleep)
        monkeypatch.setattr(bridge.shutil, "which", lambda name: name)
        with pytest.raises(KeyboardInterrupt):
            bridge.main(["follow", *options])
        return pulls, modes
    return start


def test_baseline_imports_only_what_changes_later(follow):
    # recording.mp4 is still growing at the baseline. late.mp4 arrives just before a lost connection.
    files = {"old.mp4": (3, 10), "recording.mp4": (4, 20)}
    steps = [{}, {"recording.mp4": (9, 30), "new.mp4": (5, 40)}, {}, {"late.mp4": (6, 50)}, "drop", {}, {}, {}]
    pulls, _ = follow(files, steps, "--since", "baseline")
    assert sorted(pulls) == ["late.mp4", "new.mp4", "recording.mp4"]


def test_follow_without_since_still_imports_everything(follow):
    pulls, modes = follow({"old.mp4": (3, 10)}, [{}, {}])
    assert pulls == ["old.mp4"]
    assert set(modes) == {"none"}


def test_strip_mode_option_overrides_settings(follow):
    assert set(follow({}, [{}], "--strip-mode", "copy")[1]) == {"copy"}
    assert set(follow({}, [{}], settings={"strip_mode": "reencode"})[1]) == {"reencode"}


def test_bad_options_stop_before_any_device_call(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, "ROOT", tmp_path)
    monkeypatch.setattr(bridge, "scan", lambda *a, **k: pytest.fail("unexpected scan"))
    for options in (["once", "--since", "baseline"], ["follow", "--since", "soon"], ["once", "--strip-mode", "fast"]):
        with pytest.raises(SystemExit) as error:
            bridge.main(options)
        assert error.value.code == 2


def test_strip_mode_defaults_and_names(tmp_path):
    assert bridge.strip_mode({"strip": True}) == "reencode"
    assert bridge.strip_mode({"strip": False}) == "none"
    assert bridge.strip_mode({"strip": True, "strip_mode": "copy"}) == "copy"
    for bad in ({"strip": "yes"}, {"strip": True, "strip_mode": "fast"}, {"strip": True, "strip_mode": True}):
        with pytest.raises(ValueError):
            bridge.strip_mode(bad)
    # The name used before strip_mode existed, so an upgrade does not import a take twice.
    cfg = dict(config(), endpoint="camera.invalid:1234", strip=False)
    call = fake_phone({"clip.mp4": (3, 20)}, [])
    bridge.scan(cfg, bridge.scan(cfg, {}, tmp_path, call), tmp_path, call)
    key = json.dumps(["camera.invalid:1234", "/sdcard/DCIM/Camera/clip.mp4", [3, 20], False])
    expected = "take-" + hashlib.sha256(key.encode()).hexdigest()[:20] + ".mp4"
    assert [p.name for p in (tmp_path / "captures").iterdir()] == [expected]


@pytest.mark.parametrize("ext", ["mp4", "mov"])
def test_copy_keeps_streams_and_drops_metadata(tmp_path, ext):
    raw = tmp_path / ("raw." + ext)
    bridge.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:d=1:r=10",
               "-f", "lavfi", "-i", "sine=d=1", "-f", "lavfi", "-i", "sine=d=1:f=880",
               "-map", "0", "-map", "1", "-map", "2", "-threads", "1", "-c:v", "libx264",
               "-preset", "ultrafast", "-c:a", "aac", "-metadata", "location=+00.0000+000.0000/", "-metadata", "creation_time=2026-01-31T09:00:00Z",
               "-metadata:s:v:0", "handler_name=PrivateHandler", str(raw))

    def probe(path):
        return bridge.run("ffprobe", "-v", "error", "-show_format", "-show_streams", str(path))

    def packets(path):
        return bridge.run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0",
                          "-c", "copy", "-f", "streamhash", "-")

    private = ("TAG:location", "TAG:creation_time", "PrivateHandler")
    before = probe(raw)
    assert all(term in before for term in private)
    copied = tmp_path / ("copy." + ext)
    bridge.clean(raw, copied, "ffmpeg", "copy")
    after = probe(copied)
    assert not any(term in after for term in private)
    assert after.count("[STREAM]") == 2
    original = packets(raw)
    assert packets(copied) == original
    # Known difference: re-encoding must not match, or the comparison proves nothing.
    encoded = tmp_path / "encoded.mp4"
    bridge.clean(raw, encoded, "ffmpeg")
    assert packets(encoded) != original


def test_copy_mode_still_removes_photo_exif(tmp_path):
    photo = tmp_path / "photo.jpg"
    bridge.run("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=64x64", "-frames:v", "1", str(photo))
    data = photo.read_bytes()
    photo.write_bytes(data[:2] + b"\xff\xe1\x00\x10Exif\x00\x00II*\x00\x08\x00\x00\x00" + data[2:])
    result = tmp_path / "result.jpg"
    bridge.clean(photo, result, "ffmpeg", "copy")
    assert result.read_bytes().startswith(b"\xff\xd8")
    assert b"Exif" not in result.read_bytes()
