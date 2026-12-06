#!/usr/bin/env python3
"""Unified thin-layer devvm CLI adapter for Lume, Cua/QEMU, and native SSH/PowerShell targets."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

LEASE_DIR = Path(os.environ.get("DEVVM_LEASE_DIR", Path.home() / ".local/share/devvm/leases"))

TARGETS = {
    "macmini-lume": {"host": "local", "adapter": "lume", "os": "macOS", "arch": "arm64"},
    "macmini-tart": {"host": "local", "adapter": "tart", "os": "macOS", "arch": "arm64"},
    "macmini-native": {"host": "local", "adapter": "native-mac", "os": "macOS", "arch": "arm64"},
    "mbp-lume": {"host": "mbp-direct", "adapter": "lume", "os": "macOS", "arch": "arm64"},
    "mbp-tart": {"host": "mbp-direct", "adapter": "tart", "os": "macOS", "arch": "arm64"},
    "ufo-linux": {"host": "ufo-direct", "adapter": "cua-qemu", "os": "Linux", "arch": "amd64"},
    "ufo-windows": {"host": "ufo-direct", "adapter": "cua-qemu", "os": "Windows", "arch": "amd64"},
    "rog16-native": {"host": "rog16-windows", "adapter": "native-win", "os": "Windows", "arch": "amd64"},
}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def run_cmd(cmd: list[str], timeout: int = 120) -> tuple[int, str, str]:
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def run_on_host(host: str, remote_cmd: str, timeout: int = 120) -> tuple[int, str, str]:
    if host == "local":
        return run_cmd(["bash", "-lc", f'export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"; {remote_cmd}'], timeout=timeout)
    if host == "rog16-windows":
        return run_cmd(["ssh", "-o", "ConnectTimeout=5", host, remote_cmd], timeout=timeout)
    wrapped = f'export PATH="/opt/homebrew/bin:$HOME/.local/bin:$HOME/.cua/bin:$PATH"; {remote_cmd}'
    return run_cmd(["ssh", "-o", "ConnectTimeout=5", host, wrapped], timeout=timeout)


def emit(data: dict, code: int = 0) -> int:
    print(json.dumps(data, indent=2, ensure_ascii=False))
    return code


def load_lease(lease_id: str) -> dict:
    path = LEASE_DIR / f"{lease_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Lease not found: {lease_id}")
    return json.loads(path.read_text())


def save_lease(lease: dict) -> None:
    LEASE_DIR.mkdir(parents=True, exist_ok=True)
    path = LEASE_DIR / f"{lease['lease_id']}.json"
    path.write_text(json.dumps(lease, indent=2, ensure_ascii=False))


def cmd_inventory(args: argparse.Namespace) -> int:
    hosts = ["macmini", "macbook", "ufo", "windows"] if args.host == "all" else [args.host]
    results = {}
    probes = {
        "macmini": ("local", "hostname; uname -m; sw_vers -productVersion; df -h / | tail -1; lume --version 2>/dev/null || echo no-lume"),
        "macbook": ("mbp-direct", "hostname; uname -m; sw_vers -productVersion; df -h / /Volumes/Portable2TB | tail -2; lume --version 2>/dev/null || echo no-lume"),
        "ufo": ("ufo-direct", "hostname; uname -m; free -h | awk '/Mem:/{print $2,$7}'; df -h / /media/hk/Data | tail -2; cua --version 2>/dev/null || echo no-cua"),
        "windows": ("rog16-windows", 'powershell -NoProfile -Command "$env:COMPUTERNAME; (Get-CimInstance Win32_OperatingSystem).Version; (Get-PSDrive C).Free; cua-driver.exe --version 2>$null"'),
    }
    for h in hosts:
        if h not in probes:
            results[h] = {"ok": False, "error": f"Unknown host: {h}"}
            continue
        ssh_host, cmd = probes[h]
        rc, out, err = run_on_host(ssh_host, cmd, timeout=15)
        results[h] = {"ok": rc == 0, "stdout": out, "stderr": err}
    return emit({"command": "inventory", "timestamp": now_iso(), "hosts": results})


def cmd_doctor(args: argparse.Namespace) -> int:
    t = TARGETS.get(args.target)
    if not t:
        return emit({"ok": False, "error": f"Unknown target: {args.target}", "valid_targets": list(TARGETS)}, 2)
    host = t["host"]
    adapter = t["adapter"]
    if adapter == "lume":
        rc, out, err = run_on_host(host, "lume --version && lume ls")
    elif adapter == "tart":
        rc, out, err = run_on_host(host, "tart --version && tart list")
    elif adapter == "cua-qemu":
        rc, out, err = run_on_host(host, "cua --version && cua runtime doctor")
    elif adapter == "native-win":
        rc, out, err = run_on_host(host, 'powershell -NoProfile -Command "cua-driver.exe status; cua-driver.exe autostart status"')
    else:
        rc, out, err = run_on_host(host, "sw_vers && command -v cua-driver || echo no-cua-driver")
    return emit({"command": "doctor", "target": args.target, "adapter": adapter, "ok": rc == 0, "stdout": out, "stderr": err}, 0 if rc == 0 else 1)


def cmd_acquire(args: argparse.Namespace) -> int:
    t = TARGETS.get(args.target)
    if not t:
        return emit({"ok": False, "error": f"Unknown target: {args.target}"}, 2)
    lease_id = f"lease-{args.run_id}-{uuid.uuid4().hex[:6]}"
    guest_id = args.guest_id or f"{args.project}-{args.run_id}".lower().replace("_", "-")
    lease = {
        "lease_id": lease_id,
        "run_id": args.run_id,
        "project": args.project,
        "target": args.target,
        "host": t["host"],
        "adapter": t["adapter"],
        "os": t["os"],
        "arch": t["arch"],
        "guest_id": guest_id,
        "worktree": args.worktree,
        "commit": args.commit,
        "acquired_at": now_iso(),
        "status": "active",
    }
    save_lease(lease)
    return emit({"command": "acquire", "ok": True, "lease": lease})


def cmd_deploy(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    artifact = Path(args.artifact)
    if not artifact.exists():
        return emit({"ok": False, "error": f"Artifact not found: {artifact}"}, 2)
    sha256 = hashlib.sha256(artifact.read_bytes()).hexdigest()
    stage_dir = f"/tmp/devvm-stage/{lease['run_id']}" if lease["os"] != "Windows" else f"C:\\Users\\shenh\\AppData\\Local\\Temp\\devvm-stage\\{lease['run_id']}"
    if lease["host"] == "local":
        Path(stage_dir).mkdir(parents=True, exist_ok=True)
        dest = Path(stage_dir) / artifact.name
        dest.write_bytes(artifact.read_bytes())
        rc, out, err = 0, str(dest), ""
    elif lease["host"] == "rog16-windows":
        scp_dir = stage_dir.replace("\\", "/")
        run_on_host(lease["host"], f'powershell -NoProfile -Command "New-Item -ItemType Directory -Force -Path {stage_dir} | Out-Null"')
        rc, out, err = run_cmd(["scp", "-o", "ConnectTimeout=5", str(artifact), f"{lease['host']}:{scp_dir}/{artifact.name}"])
    else:
        run_on_host(lease["host"], f"mkdir -p {shlex.quote(stage_dir)}")
        rc, out, err = run_cmd(["scp", "-o", "ConnectTimeout=5", str(artifact), f"{lease['host']}:{stage_dir}/{artifact.name}"])
    lease["artifact"] = str(artifact)
    lease["artifact_sha256"] = sha256
    lease["staged_path"] = f"{stage_dir}/{artifact.name}"
    save_lease(lease)
    return emit({"command": "deploy", "ok": rc == 0, "sha256": sha256, "staged_path": lease["staged_path"], "stderr": err}, 0 if rc == 0 else 1)


def cmd_exec(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    command = " ".join(args.cmd)
    if lease["adapter"] == "cua-qemu":
        remote = f"cua sb exec {shlex.quote(lease['guest_id'])} {shlex.quote(command)}"
    elif lease["adapter"] == "lume":
        remote = f"lume ssh {shlex.quote(lease['guest_id'])} {shlex.quote(command)}"
    elif lease["adapter"] == "tart":
        remote = f'ip=$(tart ip {shlex.quote(lease["guest_id"])}); sshpass -p admin ssh -o StrictHostKeyChecking=no admin@"$ip" {shlex.quote(command)}'
    else:
        remote = command
    rc, out, err = run_on_host(lease["host"], remote)
    return emit({"command": "exec", "lease_id": lease["lease_id"], "ok": rc == 0, "exit_code": rc, "stdout": out, "stderr": err}, 0 if rc == 0 else 1)


def cmd_ui(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    if lease["adapter"] == "native-win":
        rc, out, err = run_on_host(lease["host"], 'powershell -NoProfile -Command "cua-driver.exe status; cua-driver.exe call get_screen_size"')
    elif lease["adapter"] == "cua-qemu":
        rc, out, err = run_on_host(lease["host"], f"cua sb ls | grep -F {shlex.quote(lease['guest_id'])} || true")
    elif lease["adapter"] == "lume":
        rc, out, err = run_on_host(lease["host"], f"lume get {shlex.quote(lease['guest_id'])}")
    elif lease["adapter"] == "tart":
        rc, out, err = run_on_host(lease["host"], f"tart get {shlex.quote(lease['guest_id'])}")
    else:
        rc, out, err = run_on_host(lease["host"], "cua-driver status 2>&1 || true")
    return emit({"command": "ui", "lease_id": lease["lease_id"], "ok": rc == 0, "stdout": out, "stderr": err}, 0 if rc == 0 else 1)


def cmd_screenshot(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if lease["adapter"] == "native-win":
        remote_tmp = f"C:/Users/shenh/AppData/Local/Temp/devvm-shot-{lease['run_id']}.png"
        remote_ps = f"C:\\Users\\shenh\\AppData\\Local\\Temp\\devvm-shot-{lease['run_id']}.png"
        rc, out, err = run_on_host(lease["host"], f'powershell -NoProfile -Command "cua-driver.exe call get_desktop_state \\"{{}}\\" --screenshot-out-file {remote_ps}"')
        if rc == 0:
            rc2, _, err2 = run_cmd(["scp", "-o", "ConnectTimeout=5", f"{lease['host']}:{remote_tmp}", str(out_path)])
            rc, err = rc2, err2
    elif lease["adapter"] == "cua-qemu":
        remote_tmp = f"/tmp/devvm-shot-{lease['run_id']}.png"
        rc, out, err = run_on_host(lease["host"], f"cua sb screenshot {shlex.quote(lease['guest_id'])} -o {shlex.quote(remote_tmp)}")
        if rc == 0:
            rc2, _, err2 = run_cmd(["scp", "-o", "ConnectTimeout=5", f"{lease['host']}:{remote_tmp}", str(out_path)])
            rc, err = rc2, err2
    else:
        return emit({"command": "screenshot", "ok": False, "error": f"Unsupported adapter for screenshot yet: {lease['adapter']}"}, 2)
    return emit({"command": "screenshot", "lease_id": lease["lease_id"], "ok": rc == 0, "output": str(out_path), "stderr": err}, 0 if rc == 0 else 1)


def cmd_test(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    return emit({"command": "test", "lease_id": lease["lease_id"], "suite": args.suite, "status": "NOT_RUN", "message": "Dispatch suite commands via devvm exec or project test runner"})


def cmd_collect(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "lease.json").write_text(json.dumps(lease, indent=2, ensure_ascii=False))
    return emit({"command": "collect", "ok": True, "output": str(out_dir)})


def cmd_release(args: argparse.Namespace) -> int:
    lease = load_lease(args.lease)
    lease["status"] = "released"
    lease["released_at"] = now_iso()
    save_lease(lease)
    return emit({"command": "release", "ok": True, "lease_id": lease["lease_id"]})


def cmd_reset(args: argparse.Namespace) -> int:
    t = TARGETS.get(args.target)
    if not t:
        return emit({"ok": False, "error": f"Unknown target: {args.target}"}, 2)
    if not args.confirm_owned_run:
        return emit({"ok": False, "error": "--confirm-owned-run is required"}, 2)
    return emit({"command": "reset", "ok": True, "target": args.target, "confirmed_run": args.confirm_owned_run, "note": "Only owned run resources should be removed"})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="devvm", description="Unified cross-platform DevVM adapter")
    sub = p.add_subparsers(dest="subcommand", required=True)

    s_inv = sub.add_parser("inventory")
    s_inv.add_argument("--host", default="all")
    s_inv.set_defaults(func=cmd_inventory)

    s_doc = sub.add_parser("doctor")
    s_doc.add_argument("--target", required=True)
    s_doc.set_defaults(func=cmd_doctor)

    s_acq = sub.add_parser("acquire")
    s_acq.add_argument("--project", required=True)
    s_acq.add_argument("--run-id", required=True)
    s_acq.add_argument("--target", required=True)
    s_acq.add_argument("--guest-id")
    s_acq.add_argument("--worktree")
    s_acq.add_argument("--commit")
    s_acq.set_defaults(func=cmd_acquire)

    s_dep = sub.add_parser("deploy")
    s_dep.add_argument("--lease", required=True)
    s_dep.add_argument("--artifact", required=True)
    s_dep.add_argument("--manifest")
    s_dep.set_defaults(func=cmd_deploy)

    s_exe = sub.add_parser("exec")
    s_exe.add_argument("--lease", required=True)
    s_exe.add_argument("cmd", nargs=argparse.REMAINDER)
    s_exe.set_defaults(func=cmd_exec)

    s_ui = sub.add_parser("ui")
    s_ui.add_argument("--lease", required=True)
    s_ui.set_defaults(func=cmd_ui)

    s_scr = sub.add_parser("screenshot")
    s_scr.add_argument("--lease", required=True)
    s_scr.add_argument("--output", required=True)
    s_scr.set_defaults(func=cmd_screenshot)

    s_tst = sub.add_parser("test")
    s_tst.add_argument("--lease", required=True)
    s_tst.add_argument("--suite", required=True)
    s_tst.set_defaults(func=cmd_test)

    s_col = sub.add_parser("collect")
    s_col.add_argument("--lease", required=True)
    s_col.add_argument("--output", required=True)
    s_col.set_defaults(func=cmd_collect)

    s_rel = sub.add_parser("release")
    s_rel.add_argument("--lease", required=True)
    s_rel.set_defaults(func=cmd_release)

    s_res = sub.add_parser("reset")
    s_res.add_argument("--target", required=True)
    s_res.add_argument("--confirm-owned-run", required=True)
    s_res.set_defaults(func=cmd_reset)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
