"""Demo stand-in for the band's server collector, used only by the decision-screen recording.

The real scripts/band_server_collect.py reads this machine's GPUs, memory, disks and sessions. For the public demo
GIF none of that may appear, so demo-decision-setup.sh puts this file at $HOME/.claude/scripts/band_server_collect.py of
a throwaway home. It writes the same cache files (server.json and server.attempt) from made-up numbers that match
demo-band-mock.py: four 24 GB GPUs, 96 of 128 GB memory free, an SSD and an HDD, four sessions and three training runs.
No hardware, process or session file is read.
"""
import json
import os
import pathlib
import time

GIB = 1 << 30
MIB = 1 << 20
CACHE_DIR = pathlib.Path(os.environ.get("BAND_CACHE_DIR", os.path.expanduser("~/.claude/_cache/band")))

GPU_UTIL_AND_USED_GIB = [(82, 18), (61, 12), (90, 22), (0, 0)]
GPU_TOTAL_GIB = 24


def collect(now):
    drift = int(now) // 15 % 5 - 2
    gpus = [
        {"i": i, "util": max(0, min(99, u + drift)) if u else 0, "used": used * 1024, "total": GPU_TOTAL_GIB * 1024}
        for i, (u, used) in enumerate(GPU_UTIL_AND_USED_GIB)
    ]
    runs = [
        {"gpu": 0, "name": "demo-train-a", "max_epochs": 50, "done": 12, "metric": "val_score",
         "ckpts": [{"epoch": e, "value": round(0.61 + 0.01 * e, 3)} for e in (4, 8, 12)], "last": True, "watcher": True},
        {"gpu": 1, "name": "demo-train-b", "max_epochs": 30, "done": 7, "metric": "val_score",
         "ckpts": [{"epoch": e, "value": round(0.55 + 0.01 * e, 3)} for e in (3, 6)], "last": True, "watcher": True},
        {"gpu": 2, "name": "demo-train-c", "max_epochs": 40, "done": 21, "metric": "val_score",
         "ckpts": [{"epoch": e, "value": round(0.58 + 0.005 * e, 3)} for e in (7, 14, 21)], "last": True, "watcher": True},
    ]
    sessions = [
        {"sid": "demo0001", "name": "demo-api", "status": "busy", "job": None, "job_state": None, "job_detail": None},
        {"sid": "demo0002", "name": "demo-web", "status": "busy", "job": None, "job_state": None, "job_detail": None},
        {"sid": "demo0003", "name": "demo-docs", "status": "waiting", "job": None, "job_state": None, "job_detail": None},
        {"sid": "demo0004", "name": "demo-worker", "status": "idle", "job": None, "job_state": None, "job_detail": None},
    ]
    return {
        "ts": now, "gpus": gpus, "gpus_ts": now, "train": runs, "train_ts": now,
        "mem": {"total": 128 * GIB, "avail": 96 * GIB},
        "disk": {"total": 2000 * GIB, "avail": 1400 * GIB},
        "disks": [
            {"dev": "nvme0n1", "kind": "SSD", "mount": "/data", "total": 2000 * GIB, "avail": 1400 * GIB},
            {"dev": "sdb", "kind": "HDD", "mount": "/archive", "total": 8000 * GIB, "avail": 1100 * GIB},
        ],
        "sessions": sessions, "manager": None,
    }


def write_atomic(path, obj):
    tmp = path.with_name(path.name + f".{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    os.replace(tmp, path)


def main():
    CACHE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = time.time()
    write_atomic(CACHE_DIR / "server.attempt", {"ts": now})
    write_atomic(CACHE_DIR / "server.json", collect(now))


if __name__ == "__main__":
    main()
