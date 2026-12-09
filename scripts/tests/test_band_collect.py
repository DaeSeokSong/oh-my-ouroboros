# scripts/tests/test_band_collect.py
"""band_server_collect·band_work_collect 의 파싱·판정 시험. 실행: uv run -q --with pytest python -m pytest scripts/tests/test_band_collect.py -q -p no:cacheprovider

REF: knowledge/harness/code-history/scripts__tests__test_band_collect.py.md
"""
import json
import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import band_server_collect as srv

NVSMI = "0, 0, 14, 46080\n3, 96, 26419, 81920\n"
FREE = ("               total        used        free      shared  buff/cache   available\n"
        "Mem:    269484695552 41851256832 1000 0 2 227633438720\n"
        "Swap:            0           0           0\n")
DF = ("Filesystem 1-blocks Used Available Capacity Mounted on\n"
      "/dev/nvme0n1p2 1000000000000 813882097664 129922662400 87% /\n")

def test_parse_gpus():
    assert srv.parse_gpus(NVSMI) == [
        {"i": 0, "util": 0, "used": 14, "total": 46080},
        {"i": 3, "util": 96, "used": 26419, "total": 81920}]

def test_parse_gpus_garbage_is_none():
    assert srv.parse_gpus("NVIDIA-SMI has failed") is None

# WHY: DGX Spark GB10(통합 메모리, 2026-10-16 실측): memory.used·total 이 [N/A] 라 시스템 메모리로 대신 채운다.
NVSMI_UNIFIED = "0, 0, [N/A], [N/A]\n"
MEMINFO = ("MemTotal:       125513944 kB\n"
           "MemFree:        72910848 kB\n"
           "MemAvailable:   104733472 kB\n")

def test_parse_gpus_unified_uses_system_memory():
    mem = srv.parse_meminfo(MEMINFO)
    assert srv.parse_gpus(NVSMI_UNIFIED, mem) == [
        {"i": 0, "util": 0, "used": (mem["total"] - mem["avail"]) // (1 << 20), "total": mem["total"] // (1 << 20), "unified": True}]
    assert srv.parse_gpus(NVSMI, mem) == srv.parse_gpus(NVSMI)

def test_parse_gpus_unified_without_mem_is_none():
    assert srv.parse_gpus(NVSMI_UNIFIED) is None
    assert srv.parse_gpus("0, 0, [N/A], 46080\n", {"total": 1, "avail": 0}) is None

def test_parse_meminfo():
    assert srv.parse_meminfo(MEMINFO) == {"total": 125513944 * 1024, "avail": 104733472 * 1024}
    assert srv.parse_meminfo("MemTotal:       125513944 kB\n") is None
    assert srv.parse_meminfo("") is None

def test_parse_mem_and_disk():
    assert srv.parse_mem(FREE) == {"total": 269484695552, "avail": 227633438720}
    assert srv.parse_disk(DF) == {"total": 1000000000000, "avail": 129922662400}

def test_parse_mem_korean_locale_is_none():
    # WHY: ko_KR 로케일의 free 는 첫 열이 «메모리:» 라 Mem: 파싱이 비므로 read_mem 은 /proc/meminfo 를 먼저 쓴다.
    assert srv.parse_mem("               총계         사용        여분      공유    버퍼/캐시    가용\n"
                         "메모리:    128526278656 21287047168 74641092608 835584 34661683200 107239231488\n") is None

def test_read_sessions_whitelist_and_clean(tmp_path):
    (tmp_path / "111.json").write_text(json.dumps(
        {"pid": 111, "sessionId": "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d",
         "name": "[exp] Manager\x1b]0;x\x07", "status": "busy", "messagingSocketPath": "/run/x.sock"}))
    (tmp_path / "111.abc.key").write_text("SECRET")
    (tmp_path / "notes.json").write_text("{}")
    got = srv.read_sessions(tmp_path, alive=lambda pid: True)
    assert got == [{"sid": "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d", "name": "[exp] Manager]0;x", "status": "busy",
                    "job": None, "job_state": None, "job_detail": None}]

def test_read_sessions_job_id_only_8_hex(tmp_path):
    # WHY: 개정 20: 띠의 «제거» 버튼이 `claude rm <잡 id>` 에 쓰므로 8자리 16진만 싣는다.
    for i, job in enumerate(("0c7530cd", "0c7530cd;rm", "0C7530CD", "0c7530cd\n", 12345678)):
        (tmp_path / f"{100 + i}.json").write_text(json.dumps(
            {"pid": 100 + i, "sessionId": f"0c7530cd-4cc9-47a1-9df0-ab9103f6e7{i:02d}", "name": "n", "status": "idle", "jobId": job}))
    got = srv.read_sessions(tmp_path, alive=lambda pid: True, jobs_dir=tmp_path / "nojobs")
    assert [s["job"] for s in got] == ["0c7530cd", None, None, None, None]

def test_read_sessions_skips_dead(tmp_path):
    (tmp_path / "222.json").write_text(json.dumps({"pid": 222, "sessionId": "a" * 8 + "-0000-0000-0000-" + "0" * 12, "name": "x", "status": "idle"}))
    assert srv.read_sessions(tmp_path, alive=lambda pid: False) == []

def test_read_sessions_hides_spare_true_keeps_missing_or_false(tmp_path):
    # WHY: 2026-11-06: spare=true(데몬 예비 세션, 입력 전)는 claude agents 화면처럼 숨기고, 키 없음·False 는 포함한다.
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    (tmp_path / "301.json").write_text(json.dumps({"pid": 301, "sessionId": sid, "name": "0c7530cd", "status": "idle", "spare": True}))
    (tmp_path / "302.json").write_text(json.dumps({"pid": 302, "sessionId": sid, "name": "used", "status": "idle"}))
    (tmp_path / "303.json").write_text(json.dumps({"pid": 303, "sessionId": sid, "name": "f", "status": "idle", "spare": False}))
    got = srv.read_sessions(tmp_path, alive=lambda pid: True, jobs_dir=tmp_path / "nojobs")
    assert [s["name"] for s in got] == ["used", "f"]

import band_work_collect as wrk

PS = ("  100     1 /usr/bin/claude\n"
      "  200   100 bash -c tools/grok-exchange/grok-ask.sh -m fake\n"
      "  210   200 /home/u/.grok/downloads/grok-1.0.46-linux-x86_64 --prompt-file /tmp/p -m grok-4.7 --reasoning-effort high --sandbox strict\n"
      "  300   100 node /x/codex-companion.mjs task\n"
      "  310   300 /usr/lib/node_modules/@openai/codex/bin/codex app-server\n"
      "  400     1 /home/u/.grok/downloads/grok-1.0.46-linux-x86_64 -m other-session --reasoning-effort low\n")

def test_descendants_only_own_tree():
    table = wrk.parse_ps(PS)
    assert sorted(wrk.descendants(table, 100)) == [200, 210, 300, 310]

def test_grok_from_argv_only_grok_binary():
    table = wrk.parse_ps(PS)
    got = wrk.find_grok(table, wrk.descendants(table, 100))
    assert got == [{"model": "grok-4.7", "effort": "high"}]

def test_bad_values_rejected():
    assert wrk.safe("grok-4.7") == "grok-4.7"
    assert wrk.safe("x;rm -rf") is None

def test_codex_from_rollout(tmp_path):
    r = tmp_path / "rollout-2026-10-14T17-29-32-x.jsonl"
    r.write_text('{"type":"session_meta"}\n{"type":"turn_context","payload":{"model":"gpt-6.1-sol","effort":"xhigh"}}\n')
    assert wrk.codex_from_rollout(r) == {"model": "gpt-6.1-sol", "effort": "xhigh"}

def test_train_states(tmp_path):
    d = tmp_path / ".scratch" / "job1" / "launch"; d.mkdir(parents=True)
    (d / "launch-state-a.json").write_text(json.dumps({"name": "a", "train_pid": 1, "train_start": "5", "boot_id": "B"}))
    (d / "launch-state-b.json").write_text(json.dumps({"name": "b", "train_pid": 2, "train_start": "9", "boot_id": "B"}))
    st = wrk.train_states(tmp_path, boot_id="B", start_of=lambda pid: {1: "5", 2: "7"}.get(pid), now=None)
    assert st == {"running": ["a"], "ended": ["b"]}


import stat as _stat
import time


def test_clean_strips_bidi_and_line_separators():
    bad = "".join(chr(c) for c in (0x202E, 0x2066, 0x2029, 0x2028, 0x202A, 0x2069, 0x1B, 0x07, 0x85))
    assert srv.clean("a" + bad + "bc") == "abc"

def test_read_sessions_skips_non_dict_symlink_and_oversize(tmp_path):
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    (tmp_path / "1.json").write_text("[1,2]")
    (tmp_path / "2.json").write_text(json.dumps({"pid": 2, "sessionId": sid, "name": "x" * 2_000_000}))
    real = tmp_path / "real.txt"; real.write_text(json.dumps({"pid": 3, "sessionId": sid, "name": "link", "status": "busy"}))
    os.symlink(real, tmp_path / "3.json")
    assert srv.read_sessions(tmp_path, alive=lambda pid: True) == []

def _gpu_env(monkeypatch, tmp_path, elapsed, prev_age=None):
    calls = []
    def fake(argv, timeout=3):
        calls.append(argv[0])
        return NVSMI if argv[0] == "nvidia-smi" else None
    monkeypatch.setattr(srv, "run", fake)
    monkeypatch.setattr(srv, "nvidia_smi_pids", lambda: [123])
    monkeypatch.setattr(srv, "_elapsed", lambda pid: elapsed)
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    if prev_age is not None:
        (tmp_path / "server.json").write_text(json.dumps({"ts": time.time() - prev_age, "gpus": [{"i": 9}]}))
    return calls

def test_collect_queries_gpu_when_nvidia_smi_is_short(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 2.0)
    out = srv.collect()
    assert "nvidia-smi" in calls and out["gpus"][0]["i"] == 0

def test_collect_skips_stuck_nvidia_smi_and_carries_recent_gpus(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 15.0, prev_age=30)
    out = srv.collect()
    assert "nvidia-smi" not in calls and out["gpus"] == [{"i": 9}]

def test_collect_drops_gpus_older_than_60s(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 15.0, prev_age=90)
    out = srv.collect()
    assert "nvidia-smi" not in calls and out["gpus"] is None

def test_main_perms_and_attempt_first(tmp_path, monkeypatch):
    d = tmp_path / "band"; d.mkdir(mode=0o755)
    monkeypatch.setattr(srv, "CACHE_DIR", d)
    seen = {}
    def fake_collect():
        seen["attempt_before_collect"] = (d / "server.attempt").exists()
        return {"ts": 1}
    monkeypatch.setattr(srv, "collect", fake_collect)
    srv.main()
    assert seen["attempt_before_collect"]
    assert _stat.S_IMODE(os.stat(d).st_mode) == 0o700
    for n in ("server.json", "server.attempt"):
        assert _stat.S_IMODE(os.stat(d / n).st_mode) == 0o600
    assert sorted(p.name for p in d.iterdir()) == ["server.attempt", "server.json", "server.lock"]

def test_codex_wrapper_counted_once():
    ps = ("  100     1 /usr/bin/claude\n"
          "  300   100 node /usr/lib/node_modules/@openai/codex/bin/codex app-server\n"
          "  310   300 /usr/lib/node_modules/@openai/codex/vendor/codex-x86_64-unknown-linux-musl/codex/codex-x86_64-unknown-linux-musl app-server\n"
          "  320   100 rg codex src\n")
    table = wrk.parse_ps(ps)
    assert len(wrk.find_codex(table, wrk.descendants(table, 100))) == 1

def test_rollout_path_confined_to_sessions_root(tmp_path):
    root = tmp_path / "sessions"; (root / "d").mkdir(parents=True)
    ok = root / "d" / "rollout-1.jsonl"; ok.write_text("{}")
    other = tmp_path / "rollout-2.jsonl"; other.write_text("{}")
    link = root / "d" / "rollout-3.jsonl"; os.symlink(other, link)
    r = str(root.resolve())
    assert wrk.rollout_path(str(ok), r) == str(ok.resolve())
    assert wrk.rollout_path(str(other), r) is None
    assert wrk.rollout_path(str(link), r) is None

def test_codex_from_rollout_rejects_symlink_and_fifo(tmp_path):
    real = tmp_path / "real.jsonl"; real.write_text('{"type":"turn_context","payload":{"model":"m","effort":"low"}}\n')
    os.symlink(real, tmp_path / "rollout-l.jsonl")
    assert wrk.codex_from_rollout(tmp_path / "rollout-l.jsonl") is None
    os.mkfifo(tmp_path / "rollout-f.jsonl")
    assert wrk.codex_from_rollout(tmp_path / "rollout-f.jsonl") is None

def test_ended_time_from_log_mtime_not_state_mtime(tmp_path):
    d = tmp_path / ".scratch" / "j" / "launch"; d.mkdir(parents=True)
    log = d / "watcher.log"; log.write_text("x")
    state = d / "launch-state-a.json"
    state.write_text(json.dumps({"name": "a", "train_pid": 1, "train_start": "9", "boot_id": "B", "watcher_log": str(log)}))
    now = time.time()
    os.utime(state, (now - 3 * 86400,) * 2)
    os.utime(log, (now - 3600,) * 2)
    assert wrk.train_states(tmp_path, "B", start_of=lambda pid: None, now=now) == {"running": [], "ended": ["a"]}
    os.utime(log, (now - 3 * 86400,) * 2)
    assert wrk.train_states(tmp_path, "B", start_of=lambda pid: None, now=now) == {"running": [], "ended": []}

def test_ended_time_ignores_symlink_log_and_falls_back(tmp_path):
    d = tmp_path / ".scratch" / "j" / "launch"; d.mkdir(parents=True)
    fresh = d / "fresh.log"; fresh.write_text("x")
    link = d / "link.log"; os.symlink(fresh, link)
    state = d / "launch-state-a.json"
    state.write_text(json.dumps({"name": "a", "watcher_log": str(link), "train_log": str(d / "none.log")}))
    now = time.time()
    os.utime(state, (now - 3 * 86400,) * 2)
    assert wrk.train_states(tmp_path, "B", start_of=lambda pid: None, now=now)["ended"] == []

def test_train_name_fallback_and_non_dict(tmp_path):
    d = tmp_path / ".scratch" / "j" / "launch"; d.mkdir(parents=True)
    (d / "launch-state-bad name;x.json").write_text(json.dumps({"name": "bad;name"}))
    (d / "launch-state-list.json").write_text("[1]")
    st = wrk.train_states(tmp_path, "B", start_of=lambda pid: None)
    assert st == {"running": [], "ended": ["?"]}

def test_git_root_walks_up_without_git_binary(tmp_path):
    (tmp_path / ".git").mkdir()
    deep = tmp_path / "a" / "b"; deep.mkdir(parents=True)
    assert wrk.git_root(str(deep)) == str(tmp_path)


def test_codex_from_rollout_skips_non_dict_lines(tmp_path):
    r = tmp_path / "rollout-a.jsonl"
    r.write_text('{"type":"turn_context","payload":{"model":"gpt-6.1-sol","effort":"low"}}\n'
                 '{"type":"turn_context","payload":"text"}\n'
                 '[]\n'
                 '{"type":"turn_context","payload":[1]}\n')
    assert wrk.codex_from_rollout(r) == {"model": "gpt-6.1-sol", "effort": "low"}
    only_bad = tmp_path / "rollout-b.jsonl"
    only_bad.write_text('"turn_context"\n[]\n{"type":"turn_context","payload":"s"}\n')
    assert wrk.codex_from_rollout(only_bad) is None

def test_codex_exe_regex_is_strict():
    ps = ("  100     1 /usr/bin/claude\n"
          "  110   100 /usr/bin/codexx app-server\n"
          "  120   100 /usr/bin/codex2 app-server\n"
          "  130   100 node /x/codex-companion task\n"
          "  140   100 /x/codex-companion task\n")
    table = wrk.parse_ps(ps)
    assert wrk.find_codex(table, wrk.descendants(table, 100)) == []
    ok = wrk.parse_ps("  100     1 claude\n  200   100 /v/codex-aarch64-unknown-linux-musl exec\n  210   100 codex exec\n")
    assert len(wrk.find_codex(ok, wrk.descendants(ok, 100))) == 2

def test_train_name_from_filename_when_state_has_no_name(tmp_path):
    d = tmp_path / ".scratch" / "j" / "launch"; d.mkdir(parents=True)
    (d / "launch-state-exp-a1.json").write_text(json.dumps({"train_pid": 1, "train_start": "5", "boot_id": "B"}))
    st = wrk.train_states(tmp_path, "B", start_of=lambda pid: "5")
    assert st == {"running": ["exp-a1"], "ended": []}


def test_parse_compute_apps_and_uuids():
    assert srv.parse_compute_apps("2731686, GPU-aaaa-1111\n713717, GPU-bbbb-2222\n") == [(2731686, "GPU-aaaa-1111"), (713717, "GPU-bbbb-2222")]
    assert srv.parse_compute_apps("") == [] and srv.parse_compute_apps(None) == []
    assert srv.parse_compute_apps("No devices were found\nx, y\n12, bad uuid!\n1,2,3\n") == []
    assert srv.parse_gpu_uuids("3, GPU-aaaa-1111\n4, GPU-bbbb-2222\n") == {"GPU-aaaa-1111": 3, "GPU-bbbb-2222": 4}
    assert srv.parse_gpu_uuids("garbage\n\n") == {}

def test_run_name_from_cgroup():
    cg = "0::/user.slice/user-1000.slice/memguard-exp-demo-1a-x72-1t-2731642.scope\n"
    assert srv.run_name_from_cgroup(cg) == "exp-demo-1a-x72-1t"
    assert srv.run_name_from_cgroup("0::/user.slice/session-3.scope\n") is None
    assert srv.run_name_from_cgroup("0::/memguard-bad name;x-12.scope") is None
    assert srv.run_name_from_cgroup("0::/memguard-" + "a" * 70 + "-12.scope") is None

def test_cmdline_helpers():
    args = ["python", "-m", "x", "++model.epoch.max_epochs=30", "train.py", "++model.epoch.max_epochs=60"]
    assert srv.max_epochs_from_cmdline(args) == 60
    assert srv.max_epochs_from_cmdline(["python", "a.py"]) is None
    assert srv.max_epochs_from_cmdline(["max_epochs=abc"]) is None
    assert srv.script_name_from_cmdline(["python", "/x/y/train_demo.py", "--a"]) == "train_demo.py"
    assert srv.script_name_from_cmdline(["python", "/x/bad name.py"]) is None
    assert srv.script_name_from_cmdline(["bash", "-c"]) is None

def test_parse_ckpt_names_real_examples():
    names = ["best-epoch=0005-val_score=-0.3136.ckpt", "best-epoch=0010-val_score=-0.2688.ckpt",
             "best-epoch=0015-val_score=-0.2571.ckpt", "last.ckpt", "notes.txt"]
    metric, ckpts, last = srv.parse_ckpt_names(names)
    assert metric == "val_score" and last is True
    assert ckpts == [{"epoch": 5, "value": -0.3136}, {"epoch": 10, "value": -0.2688}, {"epoch": 15, "value": -0.2571}]

def test_parse_ckpt_names_edge_cases():
    assert srv.parse_ckpt_names([]) == (None, [], False)
    assert srv.parse_ckpt_names(["last.ckpt"]) == (None, [], True)
    m, c, _ = srv.parse_ckpt_names(["epoch=7.ckpt"])
    assert m is None and c == [{"epoch": 7, "value": None}]
    m, c, _ = srv.parse_ckpt_names(["epoch=0001-a=0.5.ckpt", "epoch=0002-a=0.6.ckpt", "epoch=0003-b=9.0.ckpt"])
    assert m == "a" and c == [{"epoch": 1, "value": 0.5}, {"epoch": 2, "value": 0.6}, {"epoch": 3, "value": None}]
    m, c, _ = srv.parse_ckpt_names(["epoch=0001-a=nan.ckpt", "epoch=0002-a=inf.ckpt", "epoch=0003-a=1.5-v1.ckpt"])
    assert m == "a" and c == [{"epoch": 1, "value": None}, {"epoch": 2, "value": None}, {"epoch": 3, "value": 1.5}]
    m, c, _ = srv.parse_ckpt_names([f"epoch={i:04d}-a={i}.0.ckpt" for i in range(30)])
    assert len(c) == 20 and c[0]["epoch"] == 10 and c[-1]["epoch"] == 29

def test_ckpt_names_from_fd_folder(tmp_path, monkeypatch):
    run = tmp_path / "run"; (run / "checkpoints").mkdir(parents=True)
    (run / "checkpoints" / "last.ckpt").write_text("x")
    (run / "checkpoints" / "best-epoch=0003-v=1.0.ckpt").write_text("x")
    log = run / "train.log"; log.write_text("x")
    fdd = tmp_path / "fd"; fdd.mkdir()
    os.symlink(log, fdd / "5")
    os.symlink("/dev/null", fdd / "6")
    os.symlink("socket:[123]", fdd / "7")
    real_listdir, real_readlink, real_stat = os.listdir, os.readlink, os.stat
    monkeypatch.setattr(srv.os, "listdir", lambda p: real_listdir(fdd) if str(p).endswith("/fd") else real_listdir(p))
    monkeypatch.setattr(srv.os, "readlink", lambda p: real_readlink(fdd / pathlib.Path(p).name))
    monkeypatch.setattr(srv.os, "stat", lambda p: real_stat(fdd / pathlib.Path(p).name))
    folder, names = srv._ckpt_folder(1, [("/", "ext4")])
    assert folder == str(run / "checkpoints") and sorted(names) == ["best-epoch=0003-v=1.0.ckpt", "last.ckpt"]
    def boom(*a, **k): raise AssertionError("touched a remote path")
    monkeypatch.setattr(srv.os, "stat", boom)
    monkeypatch.setattr(srv.os, "scandir", boom)
    assert srv._ckpt_folder(1, [(str(tmp_path), "nfs4"), ("/", "ext4")]) == (None, [])
    assert srv._ckpt_folder(1, None) == (None, [])

def test_mounts_remote_detection():
    text = ("/dev/sda1 / ext4 rw 0 0\nserver:/x /data nfs4 rw 0 0\nsrv:/y /data/local\\040dir ext4 rw 0 0\n"
            "sshfs#u@h: /mnt/s fuse.sshfs rw 0 0\nnone /mnt/ok tmpfs rw 0 0\n//h/s /mnt/w cifs rw 0 0\n")
    m = srv.parse_mounts(text)
    assert srv.is_local_path("/home/u/run/a.log", m)
    assert not srv.is_local_path("/data/run/a.log", m) and not srv.is_local_path("/data", m)
    assert srv.is_local_path("/data/local dir/x", m)
    assert srv.is_local_path("/database/x", m)
    assert not srv.is_local_path("/mnt/s/x", m) and not srv.is_local_path("/mnt/w/x", m)
    assert srv.is_local_path("/mnt/ok/x", m)
    assert not srv.is_local_path("/x", None)

def test_validation_regexes_reject_trailing_newline():
    assert srv.script_name_from_cmdline(["a.py\n"]) is None
    assert srv.max_epochs_from_cmdline(["max_epochs=5\n"]) is None
    assert srv.parse_ckpt_names(["epoch=1-a=1.0.ckpt\n"]) == (None, [], False)

def test_ckpt_metric_skips_step_and_epoch_pairs():
    m, c, _ = srv.parse_ckpt_names(["epoch=0014-step=123-val_x=-0.1.ckpt"])
    assert m == "val_x" and c == [{"epoch": 14, "value": -0.1}]
    m, c, _ = srv.parse_ckpt_names(["epoch=0002-step=9.ckpt"])
    assert m is None and c == [{"epoch": 2, "value": None}]

def test_last_ckpt_variants():
    assert srv.parse_ckpt_names(["last-v1.ckpt"])[2] is True
    assert srv.parse_ckpt_names(["last-v12.ckpt"])[2] is True
    assert srv.parse_ckpt_names(["last-x.ckpt", "mylast.ckpt", "last.ckpt.bak"])[2] is False

def test_collect_train_merges_ddp_and_sorts(monkeypatch):
    out = {"--query-compute-apps=pid,gpu_uuid": "11, U3\n12, U3\n13, U4\n99, UX\n", "--query-gpu=index,uuid": "3, U3\n4, U4\n"}
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: out[argv[1]])
    runs = {11: {"name": "exp-a", "max_epochs": None, "done": None, "metric": None, "ckpts": [], "last": False},
            12: {"name": "exp-a", "max_epochs": 60, "done": 17, "metric": "m", "ckpts": [{"epoch": 1, "value": 0.5}], "last": True},
            13: {"name": "b", "max_epochs": 5, "done": None, "metric": None, "ckpts": [], "last": False}}
    reads = []
    monkeypatch.setattr(srv, "read_mounts", list)
    monkeypatch.setattr(srv, "read_watcher_pids", lambda: set())
    monkeypatch.setattr(srv, "read_run", lambda pid, mounts: reads.append(pid) or dict(runs[pid]))
    got = srv.collect_train()
    assert got == [{"gpu": 3, "name": "exp-a", "max_epochs": 60, "done": 17, "metric": "m", "ckpts": [{"epoch": 1, "value": 0.5}], "last": True, "watcher": None},
                   {"gpu": 4, "name": "b", "max_epochs": 5, "done": None, "metric": None, "ckpts": [], "last": False, "watcher": None}]
    assert sorted(reads) == [11, 12, 13]
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: None)
    assert srv.collect_train() is None

import pickle
import zipfile


def _ckpt_zip(path, obj=None, member="archive/data.pkl", raw=None, compression=zipfile.ZIP_STORED):
    data = raw if raw is not None else pickle.dumps(obj, protocol=2)
    with zipfile.ZipFile(path, "w", compression) as z:
        z.writestr(member, data)
        z.writestr("archive/version", "3\n")
    return path

def test_done_epochs_from_ckpt(tmp_path):
    state = {"state_dict": {"a": 1}, "epoch": 16, "global_step": 4777}
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "a.ckpt", state)) == 17
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "b.ckpt", state, compression=zipfile.ZIP_DEFLATED)) == 17
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "c.ckpt", state, member="data.pkl")) == 17
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "d.ckpt", {"epoch": 0})) == 1
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "e.ckpt", {"epoch": 300})) == 301

def test_done_epochs_from_ckpt_rejects_bad_input(tmp_path):
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "n.ckpt", {"global_step": 5})) is None
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "s.ckpt", {"epoch": "x"})) is None
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "r.ckpt", {"epoch": 100000})) is None
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "g.ckpt", raw=b"not a pickle at all")) is None
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "m.ckpt", {"epoch": 1}, member="archive/other.pkl")) is None
    (tmp_path / "plain.ckpt").write_bytes(b"x" * 100)
    assert srv.done_epochs_from_ckpt(tmp_path / "plain.ckpt") is None
    assert srv.done_epochs_from_ckpt(tmp_path / "missing.ckpt") is None
    big = pickle.dumps({"blob": b"0" * (srv.MAX_PKL_BYTES + 10), "epoch": 3}, protocol=2)
    assert srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "big.ckpt", raw=big)) is None
    odd = _ckpt_zip(tmp_path / "bz.ckpt", {"epoch": 3}, compression=zipfile.ZIP_BZIP2)
    assert srv.done_epochs_from_ckpt(odd) is None

def test_done_epochs_never_executes_pickle(tmp_path):
    class Boom:
        def __reduce__(self):
            return (os.system, ("touch " + str(tmp_path / "pwned"),))
    raw = pickle.dumps({"x": Boom(), "epoch": 4}, protocol=2)
    srv.done_epochs_from_ckpt(_ckpt_zip(tmp_path / "evil.ckpt", raw=raw))
    assert not (tmp_path / "pwned").exists()

def test_pick_last_ckpt(tmp_path):
    for n, m in (("last-v1.ckpt", 100), ("last-v2.ckpt", 200), ("last-v10.ckpt", 150), ("last-x.ckpt", 999), ("best-epoch=1.ckpt", 999)):
        (tmp_path / n).write_text("x"); os.utime(tmp_path / n, (m, m))
    names = os.listdir(tmp_path)
    assert srv.pick_last_ckpt(str(tmp_path), names) == str(tmp_path / "last-v2.ckpt")
    (tmp_path / "last.ckpt").write_text("x"); os.utime(tmp_path / "last.ckpt", (1, 1))
    assert srv.pick_last_ckpt(str(tmp_path), os.listdir(tmp_path)) == str(tmp_path / "last.ckpt")
    assert srv.pick_last_ckpt(str(tmp_path), ["best-epoch=1.ckpt"]) is None
    assert srv.pick_last_ckpt(None, ["last.ckpt"]) is None

def test_read_run_reads_done_from_last_ckpt(tmp_path, monkeypatch):
    ck = tmp_path / "checkpoints"; ck.mkdir()
    _ckpt_zip(ck / "last.ckpt", {"epoch": 16, "global_step": 4777})
    (ck / "best-epoch=0014-v=-0.2.ckpt").write_text("x")
    monkeypatch.setattr(srv, "_ckpt_folder", lambda pid, mounts: (str(ck), os.listdir(ck)))
    monkeypatch.setattr(srv, "_fd_dirs", lambda pid, mounts: [])
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: "")
    r = srv.read_run(1, [])
    assert r["done"] == 17 and r["metric"] == "v" and r["last"] is True

LOCAL = [("/", "ext4")]

def test_read_progress_valid_and_checkpoints_subfolder(tmp_path):
    (tmp_path / "band_progress.json").write_text(json.dumps({"done": 9, "max": 13}))
    assert srv.read_progress([str(tmp_path)], LOCAL) == (9, 13, None)
    sub = tmp_path / "b"; (sub / "checkpoints").mkdir(parents=True)
    (sub / "checkpoints" / "band_progress.json").write_text('{"done": 0, "max": 60}')
    assert srv.read_progress([str(sub)], LOCAL) == (0, 60, None)

def test_read_progress_rejects_bad_files(tmp_path):
    cases = {
        "a": '{"done": 14, "max": 13}',
        "b": '{"done": true, "max": 13}',
        "c": '{"done": 1.5, "max": 13}',
        "d": '{"done": 1, "max": 0}',
        "e": '{"done": 1, "max": 100001}',
        "f": '[1, 2]',
        "g": 'not json',
        "h": json.dumps({"done": 1, "max": 2, "pad": "x" * 5000}),
        "i": "[" * 2000 + "]" * 2000,
        "j": '{"a":' + "[" * 2000 + "]" * 2000 + "}",
    }
    for k, body in cases.items():
        d = tmp_path / k; d.mkdir(); (d / "band_progress.json").write_text(body)
        assert srv.read_progress([str(d)], LOCAL) is None, k
    real = tmp_path / "real.json"; real.write_text('{"done": 1, "max": 2}')
    ln = tmp_path / "ln"; ln.mkdir(); (ln / "band_progress.json").symlink_to(real)
    assert srv.read_progress([str(ln)], LOCAL) is None
    fifo = tmp_path / "fifo"; fifo.mkdir(); os.mkfifo(fifo / "band_progress.json")
    assert srv.read_progress([str(fifo)], LOCAL) is None
    ok = tmp_path / "ok"; ok.mkdir(); (ok / "band_progress.json").write_text('{"done": 3, "max": 5}')
    assert srv.read_progress([str(ok)], [(str(tmp_path), "nfs4"), ("/", "ext4")]) is None
    assert srv.read_progress([str(ok)], None) is None

def test_read_progress_rejects_other_users_file(tmp_path, monkeypatch):
    (tmp_path / "band_progress.json").write_text('{"done": 3, "max": 5}')
    assert srv.read_progress([str(tmp_path)], LOCAL) == (3, 5, None)
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path).st_uid + 1)
    assert srv.read_progress([str(tmp_path)], LOCAL) is None

def test_arg_dirs_dotdot_cannot_escape_into_remote(tmp_path):
    remote = tmp_path / "mnt" / "nfs" / "run"; remote.mkdir(parents=True)
    (remote / "spec.json").write_text("{}")
    a = str(tmp_path / "home" / "x") + "/../../mnt/nfs/run/spec.json"
    (tmp_path / "home" / "x").mkdir(parents=True)
    assert srv._arg_dirs([a], [(str(tmp_path / "mnt" / "nfs"), "nfs4"), ("/", "ext4")]) == []
    assert srv._arg_dirs([a], LOCAL) == [str(remote)]

def test_progress_never_follows_folder_links_into_remote(tmp_path, monkeypatch):
    remote = tmp_path / "nfsmnt"; remote.mkdir()
    (remote / "band_progress.json").write_text('{"done": 1, "max": 2}')
    run = tmp_path / "run"; run.mkdir()
    (run / "checkpoints").symlink_to(remote)
    spec_dir = tmp_path / "specs"; spec_dir.symlink_to(remote)
    mounts = [(str(remote), "nfs4"), ("/", "ext4")]
    touched = []
    real_lstat, real_open = os.lstat, os.open
    def guard_lstat(p, *a, **k):
        if str(p).startswith(str(remote)):
            touched.append(p)
        return real_lstat(p, *a, **k)
    def guard_open(p, *a, **k):
        if str(p).startswith(str(remote)):
            touched.append(p)
        return real_open(p, *a, **k)
    monkeypatch.setattr(os, "lstat", guard_lstat)
    monkeypatch.setattr(os, "open", guard_open)
    assert srv.read_progress([str(run)], mounts) is None
    assert srv._arg_dirs([str(spec_dir / "band_progress.json")], mounts) == []
    assert touched == []
    local = tmp_path / "local"; local.mkdir(); (local / "band_progress.json").write_text('{"done": 4, "max": 9}')
    run2 = tmp_path / "run2"; run2.mkdir(); (run2 / "checkpoints").symlink_to(local)
    assert srv.read_progress([str(run2)], mounts) == (4, 9, None)

def test_arg_dirs_only_absolute_local_files(tmp_path):
    spec = tmp_path / "run" / "spec.json"; spec.parent.mkdir(); spec.write_text("{}")
    link = tmp_path / "link.json"; link.symlink_to(spec)
    args = ["/usr/bin/python", "train.py", str(spec), str(tmp_path / "missing.json"), str(link), str(tmp_path), "--lr=0.1"]
    got = srv._arg_dirs(args, LOCAL)
    assert str(spec.parent) in got and str(tmp_path) not in got
    assert srv._arg_dirs([str(spec)], [(str(tmp_path), "nfs"), ("/", "ext4")]) == []

def test_read_run_prefers_progress_file_from_arg_folder(tmp_path, monkeypatch):
    run = tmp_path / "run-g5"; run.mkdir()
    (run / "spec.json").write_text("{}")
    (run / "band_progress.json").write_text('{"done": 9, "max": 13}')
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: ("python\0rev6_heads.py\0" + str(run / "spec.json") + "\0max_epochs=60") if name == "cmdline" else "")
    monkeypatch.setattr(srv, "_ckpt_folder", lambda pid, mounts: (None, []))
    monkeypatch.setattr(srv, "_fd_dirs", lambda pid, mounts: [])
    r = srv.read_run(1, LOCAL)
    assert (r["done"], r["max_epochs"]) == (9, 13)
    (run / "band_progress.json").unlink()
    r = srv.read_run(1, LOCAL)
    assert (r["done"], r["max_epochs"]) == (None, 60)

def test_read_progress_last_key(tmp_path):
    for body, want in (('{"done": 1, "max": 2, "last": true}', True), ('{"done": 1, "max": 2, "last": false}', False),
                       ('{"done": 1, "max": 2, "last": "yes"}', None), ('{"done": 1, "max": 2, "last": 1}', None),
                       ('{"done": 1, "max": 2}', None)):
        (tmp_path / "band_progress.json").write_text(body)
        assert srv.read_progress([str(tmp_path)], LOCAL) == (1, 2, want), body

def test_has_last_pth(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    assert srv.has_last_pth([str(run)], LOCAL) is False
    (run / "last.pth").write_bytes(b"x")
    assert srv.has_last_pth([str(run)], LOCAL) is True
    sub = tmp_path / "sub"; (sub / "checkpoints").mkdir(parents=True); (sub / "checkpoints" / "last.pth").write_bytes(b"x")
    assert srv.has_last_pth([str(sub)], LOCAL) is True
    ln = tmp_path / "ln"; ln.mkdir(); (ln / "last.pth").symlink_to(run / "last.pth")
    assert srv.has_last_pth([str(ln)], LOCAL) is False
    dirp = tmp_path / "dirp"; (dirp / "last.pth").mkdir(parents=True)
    assert srv.has_last_pth([str(dirp)], LOCAL) is False
    assert srv.has_last_pth([str(run)], [(str(tmp_path), "nfs4"), ("/", "ext4")]) is False

def test_has_last_pth_rejects_other_users_file(tmp_path, monkeypatch):
    (tmp_path / "last.pth").write_bytes(b"x")
    monkeypatch.setattr(os, "getuid", lambda: os.stat(tmp_path).st_uid + 1)
    assert srv.has_last_pth([str(tmp_path)], LOCAL) is False

def test_collect_train_merge_keeps_last_true(monkeypatch):
    runs = {1: {"name": "r", "max_epochs": 13, "done": 9, "metric": None, "ckpts": [], "last": True, "runner_pid": None},
            2: {"name": "r", "max_epochs": 13, "done": 9, "metric": None, "ckpts": [], "last": False, "runner_pid": None}}
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: "1, U0\n2, U0\n" if "--query-compute-apps=pid,gpu_uuid" in argv else "5, U0\n")
    monkeypatch.setattr(srv, "read_run", lambda pid, mounts: dict(runs[pid]))
    monkeypatch.setattr(srv, "read_mounts", lambda: [("/", "ext4")])
    monkeypatch.setattr(srv, "read_watcher_pids", lambda: set())
    out = srv.collect_train()
    assert len(out) == 1 and out[0]["last"] is True

# WHY: 실제 config 의 판 이름 꼴 파일은 공개본에 없다(2026-12-08 사용자 결정). 시험은 범용 이름 꼴을 담은 임시 파일만 본다.
WF_PATTERN = r"exp-wf-W[123]-[FT]-[a-z]+-s[0-9]+x[0-9]+(?:-e36)?"


@pytest.fixture(autouse=True)
def wf_name_file(tmp_path_factory, monkeypatch):
    path = tmp_path_factory.mktemp("wf-names") / "names.txt"
    path.write_text(f"# test\n{WF_PATTERN}\n")
    monkeypatch.setattr(srv, "WIREFIT_NAME_FILE", path)
    return path


def _run_with(monkeypatch, run, files):
    for name, body in files.items():
        (run / name).write_bytes(body if isinstance(body, bytes) else body.encode())
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: ("python\0head_runner.py\0" + str(run / "spec.json")) if name == "cmdline" else "")
    monkeypatch.setattr(srv, "_ckpt_folder", lambda pid, mounts: (None, []))
    monkeypatch.setattr(srv, "_fd_dirs", lambda pid, mounts: [])
    return srv.read_run(1, LOCAL)

def test_read_run_last_from_pth_and_progress_key(tmp_path, monkeypatch):
    run = tmp_path / "r1"; run.mkdir()
    r = _run_with(monkeypatch, run, {"spec.json": "{}", "last.pth": b"x", "band_progress.json": '{"done": 9, "max": 13}'})
    assert r["last"] is True and (r["done"], r["max_epochs"]) == (9, 13)
    run2 = tmp_path / "r2"; run2.mkdir()
    r = _run_with(monkeypatch, run2, {"spec.json": "{}", "last.pth": b"x", "band_progress.json": '{"done": 9, "max": 13, "last": false}'})
    assert r["last"] is False
    run3 = tmp_path / "r3"; run3.mkdir()
    r = _run_with(monkeypatch, run3, {"spec.json": "{}", "band_progress.json": '{"done": 1, "max": 2, "last": true}'})
    assert r["last"] is True
    run4 = tmp_path / "r4"; run4.mkdir()
    r = _run_with(monkeypatch, run4, {"spec.json": "{}"})
    assert r["last"] is False

def test_read_run_names_direct_wirefit_from_its_spec(tmp_path, monkeypatch):
    name = "exp-wf-W1-F-det-s42x42"
    run = tmp_path / name
    run.mkdir()
    assert _run_with(monkeypatch, run, {"spec.json": "{}"})["name"] == name
    assert srv.read_run(1, [(str(tmp_path), "nfs"), *LOCAL])["name"] == "head_runner.py"


@pytest.mark.parametrize("body", [
    None, b"", b"# only\n\n", b"a\nb\n", b"(\n", b".*\n", b"x" * 513, b"\xff\xfe\n", b"a\x00b\n",
    b"# pad\n" * 700 + b"exp-wf-.*\n",
])
def test_wirefit_name_file_missing_or_bad_turns_only_progress_off(tmp_path, monkeypatch, wf_name_file, body):
    name = "exp-wf-W1-T-det-s42x42"
    run = tmp_path / name
    run.mkdir()
    spec = {"stage1": "wirefit", "wire_loss": "T", "max_iter": 30000, "iters_per_epoch": 7330}
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 7331 task_loss 1.0")
    other = tmp_path / "r1"
    other.mkdir()
    progress = {"band_progress.json": '{"done": 4, "max": 5}', "last.pth": b"x"}
    on = (_run_with(monkeypatch, run, {"spec.json": json.dumps(spec)}), _run_with(monkeypatch, other, {"spec.json": "{}", **progress}))
    assert (on[0]["name"], on[0]["done"], on[0]["max_epochs"]) == (name, 2, 5)
    if body is None:
        wf_name_file.unlink()
    else:
        wf_name_file.write_bytes(body)
    assert srv.load_wirefit_name(wf_name_file) is None
    r = _run_with(monkeypatch, run, {})
    assert (r["name"], r["done"], r["max_epochs"]) == ("head_runner.py", None, None)
    assert _run_with(monkeypatch, other, {}) == on[1]


def test_wirefit_name_file_symlink_dir_and_fifo_are_none(tmp_path, wf_name_file):
    link = tmp_path / "link.txt"
    link.symlink_to(wf_name_file)
    fifo = tmp_path / "fifo.txt"
    os.mkfifo(fifo)
    for path in (link, tmp_path, fifo, tmp_path / "missing.txt"):
        assert srv.load_wirefit_name(path) is None, path.name


def test_wirefit_name_file_comments_crlf_and_fullmatch_only(wf_name_file):
    wf_name_file.write_bytes(b"# c\r\n\r\n  " + WF_PATTERN.encode() + b"  \r\n")
    pattern = srv.load_wirefit_name(wf_name_file)
    assert pattern.fullmatch("exp-wf-W2-T-seg-s1x2-e36")
    assert not pattern.fullmatch("exp-wf-W2-T-seg-s1x2-e36x") and not pattern.fullmatch("xexp-wf-W2-T-seg-s1x2")


@pytest.mark.parametrize(("protocol", "loss", "expected"), [("e36", "F", (2, 5)), ("pilot", "T", (2, 5)), ("pilot", "F", (1, 3))])
def test_wirefit_progress_from_live_stdout(tmp_path, monkeypatch, protocol, loss, expected):
    suffix = "-e36" if protocol == "e36" else ""
    run = tmp_path / f"exp-wf-W1-{loss}-det-s42x42{suffix}"
    run.mkdir()
    log = tmp_path / "train.log"
    log.write_text(f"START {run.name}\nWF_STEP 7331 feature_loss 1.2\nWF_STEP 15000 feature_loss ")
    readlink = os.readlink
    monkeypatch.setattr(os, "readlink", lambda path: str(log) if path == "/proc/1/fd/1" else readlink(path))
    spec = {"stage1": "wirefit", "wire_protocol": protocol, "wire_loss": loss, "max_iter": 30000,
            "iters_per_epoch": 7330, "train_images": 117266, "micro": 8}
    r = _run_with(monkeypatch, run, {"spec.json": json.dumps(spec)})
    assert (r["done"], r["max_epochs"], r["last"]) == (*expected, False)


def test_wirefit_progress_ignores_other_plates_in_shared_log(tmp_path, monkeypatch):
    name = "exp-wf-W2-T-seg-s42x42"
    run = tmp_path / name
    run.mkdir()
    spec = {"stage1": "wirefit", "wire_loss": "T", "max_iter": 30000, "iters_per_epoch": 7330}
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: f"WF_STEP 30000 task_loss 1.0\nSTART {name}".encode())
    r = _run_with(monkeypatch, run, {"spec.json": json.dumps(spec)})
    assert r["done"] is None
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 2 task_loss 1.0")
    settings = ["--max-iter-override", "2"]
    assert srv.read_wirefit_progress(1, settings, run / "spec.json", LOCAL) == (1, 1, None)
    r = _run_with(monkeypatch, run, {"band_progress.json": '{"done": 4, "max": 5}'})
    assert (r["done"], r["max_epochs"]) == (4, 5)


WF_NAME = "exp-wf-W1-T-det-s42x42"
WF_SPEC = {"stage1": "wirefit", "wire_loss": "T", "max_iter": 30000, "iters_per_epoch": 7330}


def _wf_spec(tmp_path, spec=WF_SPEC):
    run = tmp_path / WF_NAME
    run.mkdir(exist_ok=True)
    path = run / "spec.json"
    path.write_text(json.dumps(spec))
    return path


def test_wirefit_spec_fifo_does_not_hang(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 5 task_loss 1.0")
    path = _wf_spec(tmp_path)
    path.unlink()
    os.mkfifo(path)
    assert srv.read_wirefit_progress(1, [], path, LOCAL) is None


def test_wirefit_spec_symlink_oversize_and_garbage_are_none(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 5 task_loss 1.0")
    path = _wf_spec(tmp_path)
    assert srv.read_wirefit_progress(1, [], path, LOCAL) == (1, 5, None)
    real = path.with_name("real.json")
    path.rename(real)
    path.symlink_to(real)
    assert srv.read_wirefit_progress(1, [], path, LOCAL) is None
    path.unlink()
    for body in ("[1]", "{", "x" * (srv.MAX_STATE_BYTES + 1), json.dumps({**WF_SPEC, "pad": "x" * srv.MAX_STATE_BYTES})):
        path.write_text(body)
        assert srv.read_wirefit_progress(1, [], path, LOCAL) is None, body[:20]


@pytest.mark.parametrize(("spec", "step"), [
    ({"max_iter": 10_000_000, "iters_per_epoch": 1}, 5),
    ({"max_iter": 100_001, "iters_per_epoch": 1}, 5),
    ({"max_iter": 30000, "iters_per_epoch": 7330}, 30001),
])
def test_wirefit_epoch_values_are_bounded(tmp_path, monkeypatch, spec, step):
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: f"WF_STEP {step} task_loss 1.0".encode())
    assert srv.read_wirefit_progress(1, [], _wf_spec(tmp_path, {**WF_SPEC, **spec}), LOCAL) is None


def test_wirefit_epoch_upper_bound_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 100000 task_loss 1.0")
    spec = _wf_spec(tmp_path, {**WF_SPEC, "max_iter": 100_000, "iters_per_epoch": 1})
    assert srv.read_wirefit_progress(1, [], spec, LOCAL) == (100000, 100000, None)


@pytest.mark.parametrize(("value", "expected"), [("1000", None), ("0", None), ("999", (1, 1, None))])
def test_wirefit_max_iter_override_bounds(tmp_path, monkeypatch, value, expected):
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 5 task_loss 1.0")
    assert srv.read_wirefit_progress(1, ["--max-iter-override", value], _wf_spec(tmp_path), LOCAL) == expected


def test_non_wirefit_command_line_keeps_name_and_progress(tmp_path, monkeypatch):
    run = tmp_path / "r1"
    run.mkdir()
    (run / "spec.json").write_text(json.dumps(WF_SPEC))
    monkeypatch.setattr(srv, "_wirefit_log_tail", lambda pid, mounts: b"WF_STEP 5 task_loss 1.0")
    monkeypatch.setattr(srv, "_ckpt_folder", lambda pid, mounts: (None, []))
    monkeypatch.setattr(srv, "_fd_dirs", lambda pid, mounts: [])
    for argv in ("python\0train.py\0" + str(run / "spec.json"), "python\0head_runner.py\0" + str(run / "spec.json")):
        monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit, argv=argv: argv if name == "cmdline" else "")
        r = srv.read_run(1, LOCAL)
        assert r["name"] in ("train.py", "head_runner.py") and r["done"] is None and r["max_epochs"] is None


def test_collect_skips_train_queries_when_gpu_query_fails(monkeypatch, tmp_path):
    calls = []
    def fake(argv, timeout=3):
        calls.append(argv[1] if argv[0] == "nvidia-smi" else argv[0])
    monkeypatch.setattr(srv, "run", fake)
    monkeypatch.setattr(srv, "nvidia_smi_stuck", lambda limit=10: False)
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    (tmp_path / "server.json").write_text(json.dumps({"ts": 1, "gpus": [{"i": 1}], "gpus_ts": time.time() - 20,
                                                      "train": [{"gpu": 1}], "train_ts": time.time() - 20}))
    out = srv.collect()
    assert [c for c in calls if c.startswith("--query")] == ["--query-gpu=index,utilization.gpu,memory.used,memory.total"]
    assert out["gpus"] == [{"i": 1}] and out["train"] == [{"gpu": 1}]

def test_collect_carries_recent_train_when_stuck(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 15.0)
    (tmp_path / "server.json").write_text(json.dumps({"ts": time.time() - 30, "gpus": [], "train": [{"gpu": 1}], "train_ts": time.time() - 30}))
    assert srv.collect()["train"] == [{"gpu": 1}] and "nvidia-smi" not in calls
    (tmp_path / "server.json").write_text(json.dumps({"ts": 1, "gpus": [], "train": [{"gpu": 1}], "train_ts": time.time() - 90}))
    assert srv.collect()["train"] is None


def test_runner_pid_from_cgroup():
    assert srv.runner_pid_from_cgroup("0::/user.slice/memguard-exp-demo-1a-x72-1t-2731642.scope\n") == 2731642
    assert srv.runner_pid_from_cgroup("0::/user.slice/session-3.scope\n") is None
    assert srv.runner_pid_from_cgroup("0::/memguard-bad name;x-12.scope") is None
    assert srv.runner_pid_from_cgroup(None) is None

def test_watcher_pids_from_cmdline():
    w = "/home/u/.claude/tools/train-watcher/train-watcher.sh"
    assert srv.watcher_pids_from_cmdline(["bash", w, "--pid", "2731642", "--log", "/x"]) == [2731642]
    assert srv.watcher_pids_from_cmdline(["bash", w, "--pid=2731642"]) == []
    assert srv.watcher_pids_from_cmdline(["bash", w, "--pid", "12a"]) == []
    assert srv.watcher_pids_from_cmdline(["bash", w, "--pid", "-5"]) == []
    assert srv.watcher_pids_from_cmdline(["bash", w, "--pid", "1" * 11]) == []
    assert srv.watcher_pids_from_cmdline(["bash", "other.sh", "--pid", "7"]) == []
    assert srv.watcher_pids_from_cmdline(["zsh", "-c", "x train-watcher.sh --pid 7"]) == []
    assert srv.watcher_pids_from_cmdline(["bash", "--pid", "9", w]) == []
    assert srv.watcher_pids_from_cmdline([]) == []

def test_collect_train_watcher_three_values(monkeypatch):
    out = {"--query-compute-apps=pid,gpu_uuid": "11, U3\n12, U4\n13, U5\n", "--query-gpu=index,uuid": "3, U3\n4, U4\n5, U5\n"}
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: out[argv[1]])
    base = {"max_epochs": None, "done": None, "metric": None, "ckpts": [], "last": False}
    runs = {11: {**base, "name": "a", "runner_pid": 100}, 12: {**base, "name": "b", "runner_pid": 200}, 13: {**base, "name": "c", "runner_pid": None}}
    monkeypatch.setattr(srv, "read_mounts", list)
    monkeypatch.setattr(srv, "read_watcher_pids", lambda: {100})
    monkeypatch.setattr(srv, "read_run", lambda pid, mounts: dict(runs[pid]))
    monkeypatch.setattr(srv, "read_boot_id", lambda: "B")
    monkeypatch.setattr(srv, "project_dirs_of", lambda pid, mounts: ["/root"])
    monkeypatch.setattr(srv, "launch_state_runners", lambda dirs, boot, mounts, start=None: {100, 200})
    got = srv.collect_train()
    assert [(r["name"], r["watcher"]) for r in got] == [("a", True), ("b", False), ("c", None)]
    assert all("runner_pid" not in r for r in got)

@pytest.fixture(autouse=True)
def _isolated_band_cache(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path_factory.mktemp("bandcache"))

def _state(d, name, scope, boot="B"):
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"launch-state-{name}.json"
    f.write_text(json.dumps({"name": name, "boot_id": boot, "train_scope": scope}))
    return f

def _lsr(*dirs, boot="B", start=None):
    return srv.launch_state_runners([str(d) for d in dirs], boot, [], start)

def test_watcher_state_five_cases(tmp_path):
    launched = lambda rp: rp in _lsr(tmp_path)
    assert srv.watcher_state(None, {5}, launched) is None
    assert srv.watcher_state(5, {5}, launched) is True
    f = _state(tmp_path / ".scratch" / "launch", "a", "memguard-a-7.scope")
    assert srv.watcher_state(7, set(), launched) is False
    assert srv.watcher_state(8, set(), launched) is None
    f.write_text("{broken")
    assert srv.watcher_state(7, set(), launched) is None

def test_launch_state_runners_shapes_and_filters(tmp_path):
    assert _lsr(tmp_path / "none") == set()
    s = tmp_path / ".scratch"
    _state(s / "launch", "a", "memguard-a-7.scope")
    _state(s / "j1" / "launch", "b", "memguard-b-9.scope")
    _state(s / "launch-1024", "e", "memguard-e-21.scope")
    _state(s, "f", "memguard-f-23.scope")
    _state(s / "j2" / "launch" / "run1", "h", "memguard-h-27.scope")
    _state(s / "x" / "y" / "z" / "w", "g", "memguard-g-25.scope")
    _state(s / "launch", "c", "memguard-c-11.scope", boot="OLD")
    _state(s / "launch", "d", "not-a-scope")
    (s / "launch" / "launch-state-list.json").write_text("[1]")
    (s / "launch" / "launch-state-big.json").write_text(" " * (srv.MAX_STATE_BYTES + 1))
    assert _lsr(tmp_path) == {7, 9, 21, 23, 27}
    assert _lsr(tmp_path, boot=None) == set()

def test_launch_state_runners_symlinked_scratch_and_nonlocal(tmp_path):
    real = tmp_path / "disk2" / "scratch"; _state(real / "launch-1024", "a", "memguard-a-7.scope")
    repo = tmp_path / "repo"; repo.mkdir(); os.symlink(real, repo / ".scratch")
    assert _lsr(repo) == {7}
    nonlocal_mounts = [(str(tmp_path / "disk2"), "nfs4"), ("/", "ext4")]
    assert srv.launch_state_runners([str(repo)], "B", nonlocal_mounts) == set()

def test_launch_state_runners_newest_first_cap_and_boot_start(tmp_path, monkeypatch):
    d = tmp_path / ".scratch" / "launch"; now = time.time()
    for i in range(6):
        os.utime(_state(d, f"o{i}", f"memguard-o{i}-{100 + i}.scope"), (now - 1000 + i,) * 2)
    os.utime(_state(d, "new", "memguard-new-999.scope"), (now,) * 2)
    monkeypatch.setattr(srv, "MAX_STATE_FILES", 3)
    assert 999 in _lsr(tmp_path) and len(_lsr(tmp_path)) == 3
    assert _lsr(tmp_path, start=now - 10) == {999}

def test_launch_state_runners_survives_deeply_nested_json(tmp_path):
    d = tmp_path / ".scratch" / "launch"; d.mkdir(parents=True)
    (d / "launch-state-deep.json").write_text("[" * 20000 + "]" * 20000)
    _state(d, "ok", "memguard-ok-31.scope")
    assert _lsr(tmp_path) == {31}
    assert srv.read_json_file(d / "launch-state-deep.json") is None

def test_project_dirs_of(tmp_path, monkeypatch):
    (tmp_path / ".git").write_text("gitdir: /x")
    sub = tmp_path / "a" / "b"; sub.mkdir(parents=True)
    monkeypatch.setattr(srv.os, "readlink", lambda p: str(sub))
    assert srv.project_dirs_of(1, []) == [str(sub), str(tmp_path / "a"), str(tmp_path)]
    assert srv.project_dirs_of(1, None) == []
    monkeypatch.setattr(srv.os, "readlink", lambda p: str(tmp_path / "a"))
    assert srv.project_dirs_of(1, [(str(tmp_path / "a"), "nfs")]) == []
    monkeypatch.setattr(srv.os, "readlink", lambda p: (_ for _ in ()).throw(OSError()))
    assert srv.project_dirs_of(1, []) == []

def test_project_dirs_of_without_git_is_cwd_only(tmp_path, monkeypatch):
    sub = tmp_path / "plain"; sub.mkdir()
    monkeypatch.setattr(srv.os, "readlink", lambda p: str(sub))
    monkeypatch.setattr(srv.os.path, "lexists", lambda p: False)
    assert srv.project_dirs_of(1, []) == [str(sub)]

def test_load_save_watched(tmp_path):
    p = tmp_path / "w.json"; me = os.getpid(); st = srv._starttime(me)
    assert st is not None and srv.load_watched(p, "B") == {}
    srv.save_watched(p, "B", {me: st, 2**30: 5})
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    assert srv.load_watched(p, "B") == {me: st}
    assert srv.load_watched(p, "OTHER") == {}
    srv.save_watched(p, "B", {me: st + 1})
    assert srv.load_watched(p, "B") == {}
    p.write_text("{broken"); assert srv.load_watched(p, "B") == {}
    p.write_text("[" * 20000 + "]" * 20000); assert srv.load_watched(p, "B") == {}

def _run_collect_train(monkeypatch, rp, watchers):
    out = {"--query-compute-apps=pid,gpu_uuid": "11, U3\n", "--query-gpu=index,uuid": "3, U3\n"}
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: out[argv[1]])
    monkeypatch.setattr(srv, "read_watcher_pids", lambda: watchers)
    monkeypatch.setattr(srv, "read_run", lambda pid, mounts: {"name": "r", "max_epochs": None, "done": None, "metric": None, "ckpts": [], "last": False, "runner_pid": rp})
    return srv.collect_train()[0]["watcher"]

def test_collect_train_real_state_search_from_cwd(tmp_path, monkeypatch):
    boot = srv.read_boot_id()
    if boot is None:
        pytest.skip("no boot_id")
    repo = tmp_path / "repo"; (repo / ".git").mkdir(parents=True); sub = repo / "sub"; sub.mkdir()
    me = os.getpid(); monkeypatch.chdir(sub)
    assert _run_collect_train(monkeypatch, me, set()) is None
    f = _state(sub / ".scratch" / "j" / "launch", "a", f"memguard-a-{me}.scope", boot=boot)
    assert _run_collect_train(monkeypatch, me, set()) is False
    f.write_text("{broken")
    assert _run_collect_train(monkeypatch, me, set()) is None
    f.write_text("[" * 20000 + "]" * 20000)
    assert _run_collect_train(monkeypatch, me, set()) is None
    _state(repo / ".scratch" / "launch-1024", "b", f"memguard-b-{me}.scope", boot=boot)
    assert _run_collect_train(monkeypatch, me, set()) is False

def test_collect_train_remembers_watched_runner(tmp_path, monkeypatch):
    if srv.read_boot_id() is None:
        pytest.skip("no boot_id")
    me = os.getpid(); monkeypatch.chdir(tmp_path)
    assert _run_collect_train(monkeypatch, me, set()) is None
    assert _run_collect_train(monkeypatch, me, {me}) is True
    assert "pids" in json.loads((srv.CACHE_DIR / srv.WATCHED_FILE).read_text())
    assert _run_collect_train(monkeypatch, me, set()) is False
    (srv.CACHE_DIR / srv.WATCHED_FILE).write_text("{broken")
    assert _run_collect_train(monkeypatch, me, set()) is None

def test_read_watcher_pids_only_own_user_processes(monkeypatch):
    w = "/t/train-watcher.sh"
    procs = {"10": ("--pid\0" + "77", os.getuid()), "11": ("--pid\0" + "88", os.getuid() + 1), "x": ("", 0)}
    monkeypatch.setattr(srv.os, "listdir", lambda p: list(procs))
    monkeypatch.setattr(srv.os, "stat", lambda p: type("S", (), {"st_uid": procs[str(p).split("/")[2]][1]})())
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: "bash\0" + w + "\0" + procs[pid][0])
    assert srv.read_watcher_pids() == {77}

JOB_ID = "0c7530cd"

def test_job_fields_keeps_only_state_and_detail():
    obj = {"state": "working", "detail": "추론 결과 확인", "intent": "SECRET", "bridgeOwnerAccountUuid": "u", "sessionId": "s"}
    got = srv.job_fields(obj)
    assert got == {"job_state": "working", "job_detail": "추론 결과 확인"}
    assert "SECRET" not in json.dumps(got) and "bridge" not in json.dumps(got)

def test_job_fields_cleans_and_truncates():
    got = srv.job_fields({"state": "needs_input", "detail": "a\x1b]0;x\x07b\nc" + "z" * 200})
    assert got["job_detail"].startswith("a]0;xb c") and len(got["job_detail"]) == 120 and "\x1b" not in got["job_detail"]
    assert srv.job_fields({"state": "Working!", "detail": 5}) == {"job_state": None, "job_detail": None}
    assert srv.job_fields({"state": "x" * 21})["job_state"] is None
    assert srv.job_fields({"detail": "  "})["job_detail"] is None
    assert srv.job_fields([1]) == {"job_state": None, "job_detail": None}

def _job(tmp_path, job_id=JOB_ID, body=None):
    d = tmp_path / "jobs" / job_id; d.mkdir(parents=True)
    (d / "state.json").write_text(json.dumps(body or {"state": "working", "detail": "d", "intent": "SECRET"}))
    return tmp_path / "jobs"

def test_read_job_state_rejects_bad_ids_symlinks_and_size(tmp_path):
    jobs = _job(tmp_path)
    assert srv.read_job_state(jobs, JOB_ID) == {"job_state": "working", "job_detail": "d"}
    none = {"job_state": None, "job_detail": None}
    for bad in ("../x", "0C7530CD", "0c7530c", "0c7530cdd", "0c7530cd\n", None, 5):
        assert srv.read_job_state(jobs, bad) == none
    real = tmp_path / "real.json"; real.write_text(json.dumps({"state": "working"}))
    d2 = jobs / "aaaaaaaa"; d2.mkdir(); os.symlink(real, d2 / "state.json")
    assert srv.read_job_state(jobs, "aaaaaaaa") == none
    os.symlink(jobs / JOB_ID, jobs / "bbbbbbbb")
    assert srv.read_job_state(jobs, "bbbbbbbb") == none
    d3 = jobs / "cccccccc"; d3.mkdir(); (d3 / "state.json").write_text(json.dumps({"state": "working", "pad": "x" * 70000}))
    assert srv.read_job_state(jobs, "cccccccc") == none
    d4 = jobs / "dddddddd"; d4.mkdir(); (d4 / "state.json").write_text("{not json")
    assert srv.read_job_state(jobs, "dddddddd") == none
    assert srv.read_job_state(jobs, "eeeeeeee") == none

def test_read_sessions_attaches_job_state(tmp_path):
    jobs = _job(tmp_path)
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    sess = tmp_path / "sess"; sess.mkdir()
    (sess / "1.json").write_text(json.dumps({"pid": 1, "sessionId": sid, "name": "n", "status": "shell", "jobId": JOB_ID}))
    (sess / "2.json").write_text(json.dumps({"pid": 2, "sessionId": sid, "name": "m", "status": "idle", "jobId": "../../etc"}))
    got = srv.read_sessions(sess, alive=lambda pid: True, jobs_dir=jobs)
    assert got == [{"sid": sid, "name": "n", "status": "shell", "job": JOB_ID, "job_state": "working", "job_detail": "d"},
                   {"sid": sid, "name": "m", "status": "idle", "job": None, "job_state": None, "job_detail": None}]
    assert "SECRET" not in json.dumps(got)


GIB = 1 << 30
DF_HEAD = "Filesystem 1-blocks Used Available Capacity Mounted on\n"

def _sys_block(root, rot):
    for name, v in rot.items():
        q = root / name / "queue"; q.mkdir(parents=True)
        (q / "rotational").write_text(v + "\n")
    return root

def test_parse_disks_classifies_sorts_and_drops_small(tmp_path):
    sysb = _sys_block(tmp_path, {"sda": "0", "sdd": "0", "sdb": "1", "sdc": "1", "nvme0n1": "0"})
    df = DF_HEAD + (
        f"/dev/sdc {2000 * GIB} {500 * GIB} {1500 * GIB} 25% /mnt/hdd1\n"
        f"/dev/sda2 {900 * GIB} {800 * GIB} {100 * GIB} 89% /\n"
        f"/dev/sda1 {512 << 20} 1 {500 << 20} 1% /boot/efi\n"
        f"/dev/sdb {2000 * GIB} {500 * GIB} {1500 * GIB} 25% /mnt/hdd0\n"
        f"/dev/sdd {2000 * GIB} {1500 * GIB} {500 * GIB} 75% /mnt/ssd\n"
        f"/dev/nvme0n1p2 {500 * GIB} {100 * GIB} {400 * GIB} 20% /mnt/nv\n"
        f"/dev/sde {100 * GIB} {1 * GIB} {99 * GIB} 1% /mnt/unknown\n"
        f"tmpfs {10 * GIB} 0 {10 * GIB} 0% /run\n")
    got = srv.parse_disks(df, sysb)
    assert [(d["dev"], d["kind"], d["mount"]) for d in got] == [
        ("nvme0n1p2", "SSD", "/mnt/nv"), ("sda2", "SSD", "/"), ("sdd", "SSD", "/mnt/ssd"),
        ("sdb", "HDD", "/mnt/hdd0"), ("sdc", "HDD", "/mnt/hdd1"), ("sde", "?", "/mnt/unknown")]
    assert got[2]["total"] == 2000 * GIB and got[2]["avail"] == 500 * GIB

def test_parse_disks_cap_dedup_and_clean(tmp_path):
    sysb = _sys_block(tmp_path, {"sdz": "0"})
    rows = "".join(f"/dev/sd{c} {10 * GIB} 1 {5 * GIB} 1% /m{c}\n" for c in "abcdefghij")
    assert len(srv.parse_disks(DF_HEAD + rows, sysb)) == 8
    df = DF_HEAD + (f"/dev/sdz {10 * GIB} 1 {5 * GIB} 1% /a b\x1b]0;x\x07\n"
                    f"/dev/sdz {10 * GIB} 1 {5 * GIB} 1% /dup\n")
    got = srv.parse_disks(df, sysb)
    assert len(got) == 1 and got[0]["mount"] == "/a b]0;x"

def test_parse_disks_failure_is_none_and_no_dev_is_empty(tmp_path):
    assert srv.parse_disks(None, tmp_path) is None
    assert srv.parse_disks("", tmp_path) is None
    assert srv.parse_disks(DF_HEAD + f"tmpfs {10 * GIB} 0 {10 * GIB} 0% /run\n", tmp_path) == []

def test_disk_kind_partition_names(tmp_path):
    sysb = _sys_block(tmp_path, {"sda": "1", "nvme0n1": "0", "mmcblk0": "0"})
    assert srv.disk_kind("sda2", sysb) == "HDD" and srv.disk_kind("sda", sysb) == "HDD"
    assert srv.disk_kind("nvme0n1p2", sysb) == "SSD" and srv.disk_kind("mmcblk0p1", sysb) == "SSD"
    assert srv.disk_kind("vg-root", sysb) == "?" and srv.disk_kind("sdq1", sysb) == "?"
    (sysb / "sdx" / "queue").mkdir(parents=True)
    (sysb / "sdx" / "queue" / "rotational").write_text("junk")
    assert srv.disk_kind("sdx", sysb) == "?"

def test_collect_has_disks_key_and_keeps_root_disk(monkeypatch, tmp_path):
    _gpu_env(monkeypatch, tmp_path, 2.0)
    seen = []
    base = srv.run
    def fake(argv, timeout=3):
        seen.append(argv)
        return DF if argv[:2] == ["df", "-B1"] and argv[-1] == "/" else base(argv, timeout)
    monkeypatch.setattr(srv, "run", fake)
    out = srv.collect()
    assert out["disk"] == {"total": 1000000000000, "avail": 129922662400}
    assert "disks" in out and any(a[:2] == ["df", "-B1"] and "-x" in a for a in seen)


def _task(folder, n, status, subject):
    (folder / f"{n}.json").write_text(json.dumps({"id": str(n), "subject": subject, "status": status, "blocks": [], "blockedBy": []}))

def test_todos_counts_and_items(tmp_path):
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    f = tmp_path / "session-0c7530cd"; f.mkdir()
    for i in range(1, 33):
        _task(f, i, "completed", f"done {i}")
    _task(f, 33, "pending", "open a")
    _task(f, 34, "in_progress", "doing a")
    _task(f, 35, "pending", "open b" + chr(0x202E) + chr(0x200B) + chr(0x1B) + "!")
    _task(f, 36, "in_progress", "doing b")
    (f / ".lock").write_text("")
    (f / "37.json").write_text("{bad")
    _task(f, 38, "deleted", "unknown state")
    got = wrk.todos(sid, tmp_path)
    assert (got["done"], got["doing"], got["open"]) == (32, 2, 2)
    assert [x["subject"] for x in got["items"]] == ["doing a", "doing b", "open a", "open b!"]
    assert [x["state"] for x in got["items"]] == ["doing", "doing", "open", "open"]

def test_todos_none_without_folder_or_bad_sid(tmp_path):
    assert wrk.todos("0c7530cd-4cc9-47a1-9df0-ab9103f6e70d", tmp_path) is None
    assert wrk.todos("../etc", tmp_path) is None
    assert wrk.todos(None, tmp_path) is None

def test_todos_skips_symlink_and_oversize(tmp_path):
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    f = tmp_path / "session-0c7530cd"; f.mkdir()
    real = tmp_path / "real.json"; real.write_text(json.dumps({"status": "pending", "subject": "link"}))
    (f / "1.json").symlink_to(real)
    (f / "2.json").write_text(json.dumps({"status": "pending", "subject": "x" * 70000}))
    _task(f, 3, "pending", "ok")
    got = wrk.todos(sid, tmp_path)
    assert got["open"] == 1 and [x["subject"] for x in got["items"]] == ["ok"]


def test_todos_doing_kept_when_many_open_before_it(tmp_path):
    sid = "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d"
    f = tmp_path / "session-0c7530cd"; f.mkdir()
    for i in range(1, 14):
        _task(f, i, "pending", f"open {i}")
    _task(f, 14, "in_progress", "late doing")
    (f / "15.json").write_text(json.dumps({"status": ["pending"], "subject": "list status"}))
    (f / "16.json").write_text("[" * 100000 + "]" * 100000)
    got = wrk.todos(sid, tmp_path)
    assert (got["doing"], got["open"]) == (1, 13)
    assert got["items"][0] == {"state": "doing", "subject": "late doing"}
    assert len(got["items"]) == wrk.MAX_TODO_ITEMS

def test_strip_ranges_match_band_model():
    src = (pathlib.Path(__file__).resolve().parents[2] / "mods/harness-mod/hooks/band/model.js").read_text(encoding="utf-8")
    import re as _re
    block = _re.search(r"export const STRIP_RANGES = \[(.*?)\]\n", src, _re.DOTALL).group(1)
    js = sorted((int(a, 16), int(b, 16)) for a, b in _re.findall(r"\[0x([0-9a-f]+), 0x([0-9a-f]+)\]", block))
    assert js == sorted(wrk._STRIP_RANGES)
    hidden = "".join(chr(c) for c in (0xAD, 0x2061, 0x206A, 0xFE0F, 0xE0041, 0x3164))
    assert wrk.strip_text("a" + hidden + "b") == "ab"


import subprocess


def _comm_of_self():
    return pathlib.Path("/proc/self/comm").read_text().strip()

def _no_children(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("no child process may be started")
    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)

def _named_sleep(tmp_path, name):
    link = tmp_path / name
    os.symlink("/bin/sleep", link)
    return subprocess.Popen([str(link), "30"])

def test_server_main_off_file_does_nothing(tmp_path, monkeypatch):
    d = tmp_path / "band"; d.mkdir()
    (d / "off").write_text("")
    monkeypatch.setattr(srv, "CACHE_DIR", d)
    _no_children(monkeypatch)
    monkeypatch.setattr(srv, "collect", lambda: (_ for _ in ()).throw(AssertionError("collect must not run")))
    srv.main()
    assert [p.name for p in d.iterdir()] == ["off"]

def test_server_main_off_dangling_symlink_also_stops(tmp_path, monkeypatch):
    d = tmp_path / "band"; d.mkdir()
    os.symlink(tmp_path / "nowhere", d / "off")
    monkeypatch.setattr(srv, "CACHE_DIR", d)
    _no_children(monkeypatch)
    srv.main()
    assert [p.name for p in d.iterdir()] == ["off"]

def test_collect_inflight_alive_starts_no_children_and_carries(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 2.0, prev_age=30)
    monkeypatch.setattr(srv, "SESS_DIR", tmp_path / "nosess")
    monkeypatch.setattr(srv, "INFLIGHT_COMMS", srv.INFLIGHT_COMMS | {_comm_of_self()})
    (tmp_path / "server.inflight").write_text(json.dumps({"pid": os.getpid(), "comm": _comm_of_self()}))
    prev = json.loads((tmp_path / "server.json").read_text())
    prev.update(train=[{"gpu": 1}], train_ts=time.time() - 30)
    (tmp_path / "server.json").write_text(json.dumps(prev))
    out = srv.collect()
    assert calls == [] and out["stuck"] is True
    assert out["gpus"] == [{"i": 9}] and out["train"] == [{"gpu": 1}]
    assert out["mem"] is None and out["disk"] is None and out["disks"] is None

def test_collect_inflight_stuck_drops_gpus_older_than_60s(monkeypatch, tmp_path):
    _gpu_env(monkeypatch, tmp_path, 2.0, prev_age=90)
    monkeypatch.setattr(srv, "SESS_DIR", tmp_path / "nosess")
    monkeypatch.setattr(srv, "INFLIGHT_COMMS", srv.INFLIGHT_COMMS | {_comm_of_self()})
    (tmp_path / "server.inflight").write_text(json.dumps({"pid": os.getpid(), "comm": _comm_of_self()}))
    out = srv.collect()
    assert out["stuck"] is True and out["gpus"] is None and out["train"] is None

def test_collect_inflight_dead_pid_or_other_comm_is_normal(monkeypatch, tmp_path):
    calls = _gpu_env(monkeypatch, tmp_path, 2.0)
    done = subprocess.Popen(["true"]); done.wait()
    for rec in ({"pid": done.pid, "comm": "true"},
                {"pid": os.getpid(), "comm": "nvidia-smi"},
                {"pid": "x", "comm": 1}, [1, 2]):
        calls.clear()
        (tmp_path / "server.inflight").write_text(json.dumps(rec))
        out = srv.collect()
        assert "nvidia-smi" in calls and "stuck" not in out and out["gpus"][0]["i"] == 0

def test_inflight_rejects_unlisted_comm_and_deep_json(monkeypatch, tmp_path):
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    (tmp_path / "server.inflight").write_text(json.dumps({"pid": os.getpid(), "comm": _comm_of_self()}))
    assert srv.inflight_stuck() is False
    (tmp_path / "server.inflight").write_text("[" * 100000)
    assert srv.inflight_stuck() is False
    monkeypatch.setattr(wrk, "CACHE_DIR", tmp_path)
    (tmp_path / "work_ps.inflight").write_text("[" * 100000)
    assert wrk.ps_stuck() is False

def test_run_clears_inflight_after_normal_exit_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    assert srv.run(["echo", "hi"]) == "hi\n"
    assert not (tmp_path / "server.inflight").exists()
    assert srv.run(["false"]) is None and not (tmp_path / "server.inflight").exists()
    assert srv.run(["sleep", "5"], timeout=0.2) is None
    assert not (tmp_path / "server.inflight").exists()
    assert srv.run(["no-such-binary-xyz"]) is None

def test_run_records_child_while_running(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    seen = {}
    orig = srv.clear_inflight
    def spy():
        seen["rec"] = json.loads((tmp_path / "server.inflight").read_text())
        orig()
    monkeypatch.setattr(srv, "clear_inflight", spy)
    srv.run(["echo", "x"])
    assert seen["rec"]["comm"] == "echo" and isinstance(seen["rec"]["pid"], int)

def test_run_keeps_inflight_when_child_survives_kill(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CACHE_DIR", tmp_path)
    real = subprocess.Popen
    class Immortal(real):
        def kill(self):
            pass
    monkeypatch.setattr(subprocess, "Popen", Immortal)
    monkeypatch.setattr(srv, "INFLIGHT_COMMS", srv.INFLIGHT_COMMS | {"sleep"})
    assert srv.run(["sleep", "30"], timeout=0.2) is None
    rec = json.loads((tmp_path / "server.inflight").read_text())
    try:
        assert rec["comm"] == "sleep" and srv.inflight_stuck()
    finally:
        os.kill(rec["pid"], 9)
        os.waitpid(rec["pid"], 0)

def test_nvidia_smi_stuck_uses_proc_not_pgrep(tmp_path, monkeypatch):
    p = _named_sleep(tmp_path, "nvidia-smi")
    try:
        _no_children(monkeypatch)
        assert p.pid in srv.nvidia_smi_pids()
        monkeypatch.setattr(srv, "_elapsed", lambda pid: 15.0)
        assert srv.nvidia_smi_stuck() is True
        monkeypatch.setattr(srv, "_elapsed", lambda pid: 1.0)
        assert srv.nvidia_smi_stuck() is False
    finally:
        p.kill(); p.wait()

def _fake_proc(monkeypatch, cmdline, state="S", elapsed=15.0):
    monkeypatch.setattr(srv, "nvidia_smi_pids", lambda: [123])
    monkeypatch.setattr(srv, "_elapsed", lambda pid: elapsed)
    def fake(pid, name, limit):
        if name == "cmdline":
            return "" if cmdline is None else "nvidia-smi\0" + "\0".join(cmdline) + "\0"
        return f"123 (nvidia-smi) {state} 1 1 1" if name == "stat" else ""
    monkeypatch.setattr(srv, "_read_proc", fake)

@pytest.mark.parametrize("argv", [
    ["-i", "2", "--query-gpu=memory.used", "--format=csv,noheader", "-lms", "500"],
    ["-l", "5"], ["--loop=1"], ["--loop-ms", "200"], ["-lms=500"], ["-l5"], ["-lms500"], ["dmon"], ["pmon", "-i", "0"]])
def test_nvidia_smi_stuck_ignores_loop_monitors(monkeypatch, argv):
    _fake_proc(monkeypatch, argv)
    assert srv.nvidia_smi_stuck() is False

def test_nvidia_smi_stuck_plain_query_over_limit(monkeypatch):
    _fake_proc(monkeypatch, ["--query-gpu=memory.used", "--format=csv"])
    assert srv.nvidia_smi_stuck() is True

def test_nvidia_smi_stuck_d_state_under_limit(monkeypatch):
    _fake_proc(monkeypatch, ["-q"], state="D", elapsed=1.0)
    assert srv.nvidia_smi_stuck() is True

def test_nvidia_smi_stuck_loop_in_d_state_is_stuck(monkeypatch):
    _fake_proc(monkeypatch, ["-lms", "500"], state="D")
    assert srv.nvidia_smi_stuck() is True

def test_nvidia_smi_stuck_d_state_does_not_read_cmdline(monkeypatch):
    _fake_proc(monkeypatch, ["-q"], state="D")
    def no_cmdline(pid):
        raise AssertionError("cmdline must not be read for a D-state pid")
    monkeypatch.setattr(srv, "_is_loop_mode", no_cmdline)
    assert srv.nvidia_smi_stuck() is True

def test_nvidia_smi_stuck_unreadable_cmdline_old_is_stuck(monkeypatch):
    _fake_proc(monkeypatch, None)
    assert srv.nvidia_smi_stuck() is True

def test_is_d_state_comm_with_paren_and_space(monkeypatch):
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: "123 (a) D b) S 1 1")
    assert srv._is_d_state(123) is False
    monkeypatch.setattr(srv, "_read_proc", lambda pid, name, limit: "123 (a) S b) D 1 1")
    assert srv._is_d_state(123) is True

def test_nvidia_smi_pids_skips_other_uid(tmp_path, monkeypatch):
    p = _named_sleep(tmp_path, "nvidia-smi")
    try:
        monkeypatch.setattr(os, "getuid", lambda: os.stat("/proc/self").st_uid + 1)
        assert p.pid not in srv.nvidia_smi_pids()
    finally:
        p.kill(); p.wait()

def test_work_main_off_file_skips_ps(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(wrk, "CACHE_DIR", tmp_path)
    (tmp_path / "off").write_text("")
    monkeypatch.setattr(wrk, "SESS_DIR", tmp_path / "nosess")
    monkeypatch.setattr(wrk, "TASKS_DIR", tmp_path / "notasks")
    _no_children(monkeypatch)
    monkeypatch.setattr(sys, "argv", ["x", "--session-id", "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d", "--cwd", "relative"])
    wrk.main()
    assert json.loads(capsys.readouterr().out) == {"codex": None, "grok": None, "train": None, "todos": None}

def test_work_ps_inflight_blocks_ps_then_recovers(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(wrk, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(wrk, "SESS_DIR", tmp_path / "nosess")
    monkeypatch.setattr(wrk, "TASKS_DIR", tmp_path / "notasks")
    monkeypatch.setattr(sys, "argv", ["x", "--session-id", "0c7530cd-4cc9-47a1-9df0-ab9103f6e70d", "--cwd", "relative"])
    p = _named_sleep(tmp_path, "ps")
    try:
        (tmp_path / "work_ps.inflight").write_text(json.dumps({"pid": p.pid, "comm": "ps"}))
        assert wrk.ps_stuck()
        _no_children(monkeypatch)
        wrk.main()
        assert json.loads(capsys.readouterr().out)["codex"] is None
    finally:
        p.kill(); p.wait()
    assert not wrk.ps_stuck()
    (tmp_path / "work_ps.inflight").write_text(json.dumps({"pid": os.getpid(), "comm": "nvidia-smi"}))
    assert not wrk.ps_stuck()

def test_work_run_ps_clears_inflight(tmp_path, monkeypatch):
    monkeypatch.setattr(wrk, "CACHE_DIR", tmp_path)
    out = wrk.run_ps()
    assert out and out.splitlines() and not (tmp_path / "work_ps.inflight").exists()
