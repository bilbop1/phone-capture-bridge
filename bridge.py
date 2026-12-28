import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
NAME = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,150}\.(mp4|mov|jpg|jpeg)", re.I)
STRIP_MODES = ("copy", "reencode", "none")
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_since(value, now=None):
    """Return the oldest modification time to import, or None for a baseline run."""
    if value == "baseline":
        return None
    if match := re.fullmatch(r"([0-9]{1,9})([smhdw])", value):
        return (time.time() if now is None else now) - int(match[1]) * UNITS[match[2]]
    try:
        # A time without an offset means local time on this computer.
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OSError, OverflowError):
        raise argparse.ArgumentTypeError(
            "use an ISO time such as 2026-01-31T09:00, an age such as 24h or 7d, or baseline") from None


def strip_mode(cfg):
    """Read strip_mode, falling back to the original boolean strip setting."""
    if "strip_mode" not in cfg:
        if type(cfg["strip"]) is not bool:
            raise ValueError("Choose a boolean strip setting")
        return "reencode" if cfg["strip"] else "none"
    if cfg["strip_mode"] not in STRIP_MODES:
        raise ValueError("Set strip_mode to copy, reencode or none")
    return cfg["strip_mode"]


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=900,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def clean(src, dst, ffmpeg, mode="reencode"):
    args = ["-map", "0:v:0"]
    if dst.suffix == ".jpg":
        # Always decode photos. EXIF sits inside the JPEG data, so a stream copy would keep it.
        args += ["-frames:v", "1", "-c:v", "mjpeg", "-q:v", "2"]
    elif mode == "copy":
        args += ["-map", "0:a:0?", "-c", "copy"]
    else:
        args += ["-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac"]
    run(ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(src),
        *args, "-threads", "2", "-map_metadata", "-1", "-map_metadata:s", "-1",
        "-map_chapters", "-1", str(dst))


def scan(cfg, previous, base=ROOT, call=run, since=None, baseline=None):
    host, _, port = cfg["endpoint"].rpartition(":")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host) or not re.fullmatch(r"[0-9]{1,5}", port) or not 0 < int(port) < 65536:
        raise ValueError("Set the paired host and connection port")
    folder = cfg["folder"]
    if not re.fullmatch(r"/sdcard/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+", folder):
        raise ValueError("Use a simple camera directory under /sdcard")
    out = (base / cfg["destination"]).resolve()
    if not out.is_relative_to(base.resolve()) or out == base.resolve():
        raise ValueError("Choose a project subfolder")
    mode = strip_mode(cfg)
    # The original two modes keep their boolean, so earlier imports keep their file names.
    name_key = {"reencode": True, "none": False}.get(mode, mode)
    out.mkdir(parents=True, exist_ok=True)
    adb, endpoint = cfg["adb"], cfg["endpoint"]
    call(adb, "connect", endpoint)

    def device(*args):
        return call(adb, "-s", endpoint, *args)

    def info(path):
        fields = device("shell", "stat -c '%s %Y' '" + path + "'").split()
        size, modified = map(int, fields)
        return size, modified

    current = {}
    names = device("shell", "ls -1 '" + folder + "'").splitlines()
    for name in names:
        if not NAME.fullmatch(name):
            continue
        remote = folder + "/" + name
        stamp = info(remote)
        current[name] = stamp
        if stamp[0] <= 0 or previous.get(name) != stamp:
            continue
        if since is not None and stamp[1] < since or baseline and baseline.get(name) == stamp:
            continue
        tag = hashlib.sha256(json.dumps([endpoint, remote, stamp, name_key]).encode()).hexdigest()[:20]
        ext = Path(name).suffix.lower()
        if mode != "none":
            ext = ".jpg" if ext in (".jpg", ".jpeg") else ext if mode == "copy" else ".mp4"
        target = out / ("take-" + tag + ext)
        if target.exists():
            continue
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            src = Path(tmp) / ("input" + Path(name).suffix.lower())
            device("pull", remote, str(src))
            if src.stat().st_size != stamp[0] or info(remote) != stamp:
                current.pop(name)
                continue
            result = src
            if mode != "none":
                result = Path(tmp) / ("clean" + ext)
                clean(src, result, cfg["ffmpeg"], mode)
            if result.stat().st_size == 0:
                raise ValueError("Empty output")
            os.link(result, target)
            print("Saved", target.name, flush=True)
    return current


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["doctor", "once", "follow"])
    parser.add_argument("--since", metavar="WHEN",
                        help="skip older files: an ISO time, an age such as 24h or 7d, or baseline to skip "
                             "everything already on the phone at the first scan (follow only)")
    parser.add_argument("--strip-mode", choices=STRIP_MODES, help="override the strip setting in bridge.json")
    args = parser.parse_args(argv)
    mode = args.mode
    since = None
    if args.since is not None:
        try:
            since = parse_since(args.since)
        except argparse.ArgumentTypeError as error:
            parser.error("--since: " + str(error))
        if since is None and mode == "once":
            parser.error("--since baseline needs follow, because once would skip every file")
    cfg = json.loads((ROOT / "bridge.json").read_text(encoding="utf-8-sig"))
    if args.strip_mode:
        cfg["strip_mode"] = args.strip_mode
    strip_mode(cfg)
    for name in ("adb", "ffmpeg"):
        if not shutil.which(cfg[name]):
            raise SystemExit("Missing executable: " + name)
    if mode == "doctor":
        print("Tools located. No device calls.")
        return
    interval = cfg["interval"]
    if type(interval) is not int or not 2 <= interval <= 3600:
        raise ValueError("Set interval to 2 through 3600 seconds")
    previous = {}
    baseline = None
    failures = 0
    while True:
        try:
            previous = scan(cfg, previous, since=since, baseline=baseline)
            if args.since == "baseline" and baseline is None:
                baseline = dict(previous)
                print("Baseline:", len(baseline), "existing files will be skipped", flush=True)
            failures = 0
        except (OSError, subprocess.SubprocessError) as error:
            if mode == "once" or failures >= 4:
                raise
            failures += 1
            print("Retrying after", type(error).__name__, flush=True)
            time.sleep(min(60, interval * failures))
            previous = {}
            continue
        time.sleep(interval)
        if mode == "once":
            scan(cfg, previous, since=since)
            return


if __name__ == "__main__":
    main()
