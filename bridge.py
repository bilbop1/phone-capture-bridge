import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent
NAME = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_. -]{0,150}\.(mp4|mov|jpg|jpeg)", re.I)


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=900,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


def clean(src, dst, ffmpeg):
    args = ["-map", "0:v:0"]
    if dst.suffix == ".jpg":
        args += ["-frames:v", "1", "-c:v", "mjpeg", "-q:v", "2"]
    else:
        args += ["-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac"]
    run(ffmpeg, "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(src),
        *args, "-threads", "2", "-map_metadata", "-1", "-map_metadata:s", "-1",
        "-map_chapters", "-1", str(dst))


def scan(cfg, previous, base=ROOT, call=run):
    host, _, port = cfg["endpoint"].rpartition(":")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", host) or not re.fullmatch(r"[0-9]{1,5}", port) or not 0 < int(port) < 65536:
        raise ValueError("Set the paired host and connection port")
    folder = cfg["folder"]
    if not re.fullmatch(r"/sdcard/(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+", folder):
        raise ValueError("Use a simple camera directory under /sdcard")
    out = (base / cfg["destination"]).resolve()
    if not out.is_relative_to(base.resolve()) or out == base.resolve() or type(cfg["strip"]) is not bool:
        raise ValueError("Choose a project subfolder and a boolean strip setting")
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
        tag = hashlib.sha256(json.dumps([endpoint, remote, stamp, cfg["strip"]]).encode()).hexdigest()[:20]
        ext = Path(name).suffix.lower()
        if cfg["strip"]:
            ext = ".jpg" if ext in (".jpg", ".jpeg") else ".mp4"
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
            if cfg["strip"]:
                result = Path(tmp) / ("clean" + ext)
                clean(src, result, cfg["ffmpeg"])
            if result.stat().st_size == 0:
                raise ValueError("Empty output")
            os.link(result, target)
            print("Saved", target.name, flush=True)
    return current


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["doctor", "once", "follow"])
    mode = parser.parse_args().mode
    cfg = json.loads((ROOT / "bridge.json").read_text(encoding="utf-8-sig"))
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
    failures = 0
    while True:
        try:
            previous = scan(cfg, previous)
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
            scan(cfg, previous)
            return


if __name__ == "__main__":
    main()
