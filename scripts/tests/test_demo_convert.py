"""Tests for public/assets/tapes/convert.sh (screen recording to README GIF).

Run: uv run --no-project --with pytest python -m pytest -q -p no:cacheprovider scripts/tests/test_demo_convert.py
Isolation: videos are generated with ffmpeg lavfi into pytest tmp_path only. No network, no external files.
"""
import os
import shutil
import signal
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "public" / "assets" / "tapes" / "convert.sh"
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="ffmpeg and ffprobe are required")


def run(cmd, env=None, timeout=120):
    proc = subprocess.Popen(
        [str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True, env=env,
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise
    return proc.returncode, out, err


def convert(*args, env=None):
    return run([BASH, SCRIPT, *args], env=env)


def make_video(path, size="320x240", dur=3, rate=10):
    code, _, err = run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"testsrc2=size={size}:rate={rate}:duration={dur}", "-pix_fmt", "yuv420p", path])
    assert code == 0, err


def probe(path, entries, section="stream"):
    sel = ["-select_streams", "v:0"] if section == "stream" else []
    code, out, err = run([FFPROBE, "-v", "error", *sel, "-show_entries", f"{section}={entries}",
                          "-of", "csv=p=0", path])
    assert code == 0, err
    return out.strip().split(",")


def table_row(stdout):
    lines = [ln for ln in stdout.splitlines() if " | " in ln]
    assert len(lines) == 2, stdout
    return [c.strip() for c in lines[1].split(" | ")]


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "in.mp4"
    make_video(p, size="1280x720", dur=3, rate=15)
    return p


def test_script_syntax():
    assert run([BASH, "-n", SCRIPT])[0] == 0


def test_default_conversion_caps_width_and_prints_table(video, tmp_path):
    out = tmp_path / "o.gif"
    code, stdout, err = convert(video, out)
    assert code == 0, err
    assert out.read_bytes()[:6] == b"GIF89a"
    assert int(probe(out, "width,height")[0]) <= 900
    f, dur, res, kb, fps, width = table_row(stdout)
    assert f == str(out) and res == "900x506" and fps == "12" and width == "900"
    assert float(dur) > 2.5 and int(kb) > 0


def test_no_upscale_when_input_is_narrower_than_width(tmp_path):
    src, out = tmp_path / "small.mp4", tmp_path / "o.gif"
    make_video(src, size="320x240", dur=2)
    assert convert(src, out)[0] == 0
    assert probe(out, "width,height")[:2] == ["320", "240"]


def test_two_pass_palette_pipeline(video, tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "ffmpeg.log"
    wrapper = bindir / "ffmpeg"
    wrapper.write_text(f'#!{BASH}\nprintf "%s\\n" "$*" >> "{log}"\nexec "{FFMPEG}" "$@"\n')
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    code, _, err = convert(video, tmp_path / "o.gif", env=env)
    assert code == 0, err
    calls = log.read_text().splitlines()
    assert len(calls) == 2
    assert "palettegen" in calls[0] and "paletteuse" not in calls[0]
    assert "paletteuse" in calls[1] and "palette.png" in calls[1]


def test_start_end_shortens_clip(video, tmp_path):
    full, cut = tmp_path / "full.gif", tmp_path / "cut.gif"
    assert convert(video, full)[0] == 0
    assert convert(video, cut, "--start", "1", "--end", "2")[0] == 0
    d_full = float(probe(full, "duration", "format")[0])
    d_cut = float(probe(cut, "duration", "format")[0])
    assert d_full - d_cut > 1.0 and 0.5 < d_cut < 1.5


def test_end_only_trims_tail(video, tmp_path):
    out = tmp_path / "o.gif"
    assert convert(video, out, "--end", "1")[0] == 0
    assert float(probe(out, "duration", "format")[0]) < 1.5


def test_existing_output_is_refused_then_force_overwrites(video, tmp_path):
    out = tmp_path / "o.gif"
    out.write_bytes(b"keep me")
    code, _, err = convert(video, out)
    assert code == 2 and "already exists" in err
    assert out.read_bytes() == b"keep me"
    code, _, err = convert(video, out, "--force")
    assert code == 0, err
    assert out.read_bytes()[:6] == b"GIF89a"


def test_missing_input(tmp_path):
    code, _, err = convert(tmp_path / "nope.mp4", tmp_path / "o.gif")
    assert code == 2 and len(err.strip().splitlines()) == 1 and err.startswith("error:")


def test_unreadable_input(tmp_path):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    src = tmp_path / "locked.mp4"
    src.write_bytes(b"x")
    src.chmod(0)
    assert convert(src, tmp_path / "o.gif")[0] == 2


def test_output_folder_missing_is_not_created(video, tmp_path):
    out = tmp_path / "nodir" / "o.gif"
    code, _, err = convert(video, out)
    assert code == 2 and "folder" in err
    assert not (tmp_path / "nodir").exists()


@pytest.mark.parametrize("args", [
    ["--start", "abc"], ["--end", "x1"], ["--start", "-1"], ["--fps", "0"], ["--fps", "1.5"],
    ["--width", "wide"], ["--max-mb", "0"], ["--max-mb", "big"],
    ["--start", "2", "--end", "2"], ["--start", "3", "--end", "1"],
    ["--start"], ["--bogus"],
])
def test_bad_arguments_exit_2(video, tmp_path, args):
    out = tmp_path / "o.gif"
    assert convert(video, out, *args)[0] == 2
    assert not out.exists()


def test_missing_positionals():
    assert convert()[0] == 2


def test_ffmpeg_missing(video, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    code, _, err = convert(video, tmp_path / "o.gif", env={"PATH": str(empty)})
    assert code == 2 and "ffmpeg" in err


def test_small_limit_lowers_fps_then_width_and_warns(tmp_path):
    src, out = tmp_path / "wide.mp4", tmp_path / "o.gif"
    make_video(src, size="1280x720", dur=2, rate=15)
    code, stdout, err = convert(src, out, "--max-mb", "0.01")
    assert code == 0, err
    attempts = [ln for ln in err.splitlines() if ln.startswith("attempt:")]
    fps_seq = [int(a.split("fps=")[1].split()[0]) for a in attempts]
    width_seq = [int(a.split("width=")[1].split()[0]) for a in attempts]
    assert fps_seq == [12, 10, 8, 8, 8, 8] and width_seq == [900, 900, 900, 800, 720, 640]
    assert "still" in err and "trim more" in err
    _, _, res, _, fps, width = table_row(stdout)
    assert (fps, width, res.split("x")[0]) == ("8", "640", "640")


def test_user_fps_above_ladder_starts_from_given_value(tmp_path):
    src, out = tmp_path / "wide.mp4", tmp_path / "o.gif"
    make_video(src, size="640x360", dur=1, rate=15)
    code, _, err = convert(src, out, "--fps", "13", "--max-mb", "0.001")
    assert code == 0
    fps_seq = [int(a.split("fps=")[1].split()[0]) for a in err.splitlines() if a.startswith("attempt:")]
    assert fps_seq[:4] == [13, 12, 10, 8]


def test_large_enough_limit_stops_at_first_attempt(video, tmp_path):
    code, _, err = convert(video, tmp_path / "o.gif", "--max-mb", "50")
    assert code == 0
    assert len([ln for ln in err.splitlines() if ln.startswith("attempt:")]) == 1
    assert "still" not in err


def test_input_name_with_spaces(tmp_path):
    src, out = tmp_path / "my screen recording.mp4", tmp_path / "out put.gif"
    make_video(src, dur=2)
    code, stdout, err = convert(src, out)
    assert code == 0, err
    assert out.exists() and "out put.gif" in stdout


def test_temp_folder_is_removed(video, tmp_path):
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    env = {**os.environ, "TMPDIR": str(tmpdir)}
    assert convert(video, tmp_path / "o.gif", env=env)[0] == 0
    assert list(tmpdir.iterdir()) == []
    assert convert(video, tmp_path / "o.gif", env=env)[0] == 2
    assert list(tmpdir.iterdir()) == []


def test_script_is_ascii_only():
    SCRIPT.read_bytes().decode("ascii")
