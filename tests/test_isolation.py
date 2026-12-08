"""Opt-in checks for the Linux sandbox used by tools/check.sh."""

import os
import re
import resource
import shlex
import socket
import stat
from pathlib import Path

import pytest


def test_check_runner_remounts_root_and_devices_last():
    root = Path(__file__).resolve().parents[1]
    command = shlex.split((root / "tools/check.sh").read_text().replace("\\\n", ""))
    assert command[-6:] == [
        "--remount-ro",
        "/",
        "--remount-ro",
        "/dev",
        "$ROOT/.venv/bin/python",
        "$@",
    ]


@pytest.mark.skipif(
    os.environ.get("REPOLENS_SANDBOX") != "1",
    reason="Run through sh tools/check.sh to verify Linux isolation.",
)
def test_check_runner_enforces_isolation():
    root = Path(__file__).resolve().parents[1]
    with pytest.raises(OSError):
        (root / ".sandbox-write-probe").write_text("must fail")
    scratch = Path(os.environ["TMPDIR"])
    (scratch / "write-probe").write_text("allowed")
    assert (scratch / "write-probe").read_text() == "allowed"
    assert not Path("/etc/passwd").exists()
    assert set(os.environ) <= {
        "HOME",
        "TMPDIR",
        "PYTHONPATH",
        "PYTHONDONTWRITEBYTECODE",
        "PATH",
        "PWD",
        "REPOLENS_SANDBOX",
        "LC_CTYPE",
        "PYTEST_VERSION",
        "PYTEST_CURRENT_TEST",
    }
    assert os.environ["PWD"] == str(root)
    with socket.socket() as connection:
        connection.settimeout(0.1)
        with pytest.raises(OSError):
            connection.connect(("192.0.2.1", 9))
    assert resource.getrlimit(resource.RLIMIT_AS)[0] == 1073741824
    assert resource.getrlimit(resource.RLIMIT_FSIZE)[0] == 16777216
    assert resource.getrlimit(resource.RLIMIT_NPROC)[0] == 1024
    assert os.statvfs(scratch).f_blocks * os.statvfs(scratch).f_frsize <= 67108864
    for path in (Path("/"), Path("/dev"), Path("/dev/shm")):
        assert os.statvfs(path).f_flag & os.ST_RDONLY
        assert not os.access(path, os.W_OK)
    # Inspect every mount, not just the source and the bounded scratch filesystem.
    # proc/devpts and the exact character-device binds are legitimate kernel I/O,
    # not places to create regular files. Never exempt regular-file bind mounts.
    writable_scratch = []
    for line in Path("/proc/self/mountinfo").read_text().split("\n"):
        if not line:
            continue
        mount, filesystem = line.split(" - ", 1)
        fields = mount.split()
        if "rw" not in fields[5].split(","):
            continue
        point = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4]))
        fstype, source, *_ = filesystem.split()
        mode = point.stat().st_mode
        if (point, fstype, source, fields[3]) in {
            (Path("/proc"), "proc", "proc", "/"),
            (Path("/dev/pts"), "devpts", "devpts", "/"),
        }:
            assert stat.S_ISDIR(mode)
            continue
        if fstype == "devtmpfs" and point.parent == Path("/dev"):
            assert point.name in {"null", "zero", "full", "random", "urandom", "tty"}
            assert stat.S_ISCHR(mode)
            continue
        assert point.is_relative_to(scratch.parent), line
        assert fstype == "tmpfs" and stat.S_ISDIR(mode), line
        info = os.statvfs(point)
        assert info.f_blocks * info.f_frsize <= 67108864
        writable_scratch.append(point)
    assert writable_scratch == [scratch.parent]
