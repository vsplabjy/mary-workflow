#!/usr/bin/env python3
"""Hub-and-spoke multi-server job orchestrator over SSH/rsync (stdlib only)."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import socket
import subprocess
import sys
import tempfile
from typing import Any

from mw_runtime import atomic_write_text, ensure_workflow_gitignore, workflow_lock

CLUSTER_SCHEMA = 1
TERMINAL = {"completed", "failed", "stopped"}
MAX_METRICS_BYTES = 1024 * 1024
DEFAULT_HUB = "komeijisuika"

DEFAULT_NODES: dict[str, dict[str, Any]] = {
    "genesis": {
        "ssh": "genesis",
        "kind": "nvidia",
        "gpus": "6x RTX 5090 (32GB)",
        "default_remote_root": "~/scratch",
        "shared_storage": ["/mnt/dataset", "/datasets"],
        "notes": "NVMe ~/scratch; archive ~/cold; SSH genesis.vsplab.cn:22112",
    },
    "ark": {
        "ssh": "ark",
        "kind": "nvidia",
        "gpus": "4x RTX 3090 (24GB)",
        "default_remote_root": "~/scratch",
        "shared_storage": ["/mnt/dataset"],
        "notes": "NVMe ~/scratch; 512 GiB home quota; SSH ark.vsplab.cn:22112",
    },
    "enoch": {
        "ssh": "enoch",
        "kind": "nvidia",
        "gpus": "4x RTX 4090 (24GB)",
        "default_remote_root": "~",
        "shared_storage": ["/mnt/dataset"],
        "notes": "Local NVMe /lv01 /lv02; /mnt/dataset != /mnt/datasets; SSH enoch.vsplab.cn:22",
    },
    "shinar": {
        "ssh": "shinar",
        "kind": "fpga",
        "fpgas": "Alveo U250 + U50LV",
        "default_remote_root": "~",
        "shared_storage": [],
        "env_setup": "source /opt/xilinx/setup_shinar.sh",
        "notes": "Vivado/Vitis 2025.1 + XRT 2.19.194; confirm card booking before flashing",
    },
    "eden": {
        "ssh": "eden",
        "kind": "nvidia",
        "gpus": "1x RTX 4090 (24GB)",
        "default_remote_root": "~",
        "shared_storage": ["/mnt/dataset"],
        "notes": "4TB system NVMe + /mnt/archive; SSH eden.vsplab.cn:22",
    },
    "tubal": {
        "ssh": "tubal",
        "kind": "amd",
        "gpus": "4x AMD MI50 (32GB gfx906)",
        "default_remote_root": "~",
        "shared_storage": [],
        "notes": "ROCm gfx906 (no CUDA); Vivado/Vitis 2026.1 & ASIC containers; SSH tubal.vsplab.cn:22",
    },
}

DEFAULT_RSYNC_EXCLUDES = (
    ".git/", ".env", ".env.*", "*.pem", "*.key", "id_rsa", "id_ed25519",
    ".mary-workflow/",
    ".mary-workflow-worker/",
    ".mary-research/",
    ".mary-cluster/",
    ".vspi/",
    "__pycache__/",
    "*.pyc",
    ".venv/",
    "venv/",
    "node_modules/",
)

PROBE_SCRIPT = r"""
echo "===HOST==="
hostname
echo "===LOAD==="
cat /proc/loadavg 2>/dev/null || uptime
echo "===MEM==="
free -m 2>/dev/null | awk '/^Mem:/ {print $2, $3, $7}'
echo "===DISK==="
df -BM -P "$HOME" /scratch /lv01 /lv02 /datasets /mnt/dataset 2>/dev/null | awk 'NR==1 || !seen[$0]++'
echo "===NVIDIA==="
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=index,name,memory.total,memory.used,memory.free,utilization.gpu,uuid --format=csv,noheader,nounits 2>/dev/null || echo "ERR"
fi
echo "===ROCM==="
if command -v rocm-smi >/dev/null 2>&1; then
  rocm-smi --showuse --showmeminfo vram 2>/dev/null || true
fi
echo "===XRT==="
if command -v xrt-smi >/dev/null 2>&1; then
  xrt-smi examine 2>/dev/null || true
elif [ -f /opt/xilinx/setup_shinar.sh ]; then
  bash -lc 'source /opt/xilinx/setup_shinar.sh >/dev/null 2>&1 && xrt-smi examine 2>/dev/null' || true
fi
echo "===TOOLS==="
echo "tmux=$(command -v tmux >/dev/null 2>&1 && echo 1 || echo 0) python3=$(command -v python3 >/dev/null 2>&1 && echo 1 || echo 0) git=$(command -v git >/dev/null 2>&1 && echo 1 || echo 0)"
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def validate_run_id(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}", value) or value in {".", ".."}:
        raise ValueError("Invalid run ID; use letters, numbers, dots, underscores or hyphens.")
    return value


def validate_node_name(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._@:-]{0,127}", value):
        raise ValueError(f"Invalid node name: {value!r}")
    return value


def validate_gpu_spec(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_,-]{1,128}", value) or value.startswith("-"):
        raise ValueError(f"Invalid GPU spec: {value!r}")
    parts = value.split(",")
    if any(not part or part.startswith("-") for part in parts):
        raise ValueError(f"Invalid GPU spec: {value!r}")
    return value


def _check_clean_path(path: str) -> str:
    if not isinstance(path, str) or not path or "\x00" in path or "\n" in path or "\r" in path:
        raise ValueError(f"Invalid remote path: {path!r}")
    return path


def remote_path_expr(path: str) -> str:
    """Convert a remote path into a POSIX-shell-safe expression expanding leading ~/."""
    _check_clean_path(path)
    if path == "~":
        return '"$HOME"'
    if path.startswith("~/"):
        rest = path[2:]
        return '"$HOME"' if not rest else '"$HOME"/' + shlex.quote(rest)
    return shlex.quote(path)


def rsync_remote_spec(ssh_target: str, path: str) -> str:
    """Format <host>:<path> for rsync without quoting away a leading ~/."""
    _check_clean_path(path)
    if path == "~":
        return f"{ssh_target}:~"
    if path.startswith("~/"):
        escaped = re.sub(r"([^A-Za-z0-9_./-])", r"\\\1", path[2:])
        return f"{ssh_target}:~/{escaped}"
    return f"{ssh_target}:{shlex.quote(path)}"


def parse_node_path(spec: str) -> tuple[str, str]:
    if not isinstance(spec, str) or ":" not in spec:
        raise ValueError(f"Expected <node>:<path>, got {spec!r}")
    node, path = spec.split(":", 1)
    return validate_node_name(node), _check_clean_path(path)


def cluster_root(project: Path) -> Path:
    project = project.resolve()
    root = project / ".mary-workflow" / "cluster"
    if not root.resolve().is_relative_to(project):
        raise ValueError("Cluster records cannot escape the project through symlinks.")
    return root


def runs_dir(project: Path) -> Path:
    return cluster_root(project) / "runs"


def run_record_path(project: Path, run_id: str) -> Path:
    return runs_dir(project) / f"{validate_run_id(run_id)}.json"


def _merge_config(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(override, dict):
        raise ValueError("Cluster configuration must be a JSON object.")
    if "hub" in override:
        if not isinstance(override["hub"], str) or not override["hub"].strip():
            raise ValueError("hub must be a nonempty hostname string.")
        base["hub"] = override["hub"].strip()
    if "nodes" in override:
        nodes = override["nodes"]
        if not isinstance(nodes, dict):
            raise ValueError("nodes must be a JSON object keyed by node name.")
        for name, entry in nodes.items():
            validate_node_name(name)
            if not isinstance(entry, dict):
                raise ValueError(f"Node config for {name} must be an object.")
            merged = deepcopy(base["nodes"].get(name, {}))
            merged.update(deepcopy(entry))
            merged.setdefault("ssh", name)
            base["nodes"][name] = merged
    return base


def load_config(project: Path, config_path: Path | None = None) -> dict[str, Any]:
    cfg: dict[str, Any] = {"hub": DEFAULT_HUB, "nodes": deepcopy(DEFAULT_NODES)}
    candidates: list[tuple[Path, bool]] = [
        (Path.home() / ".mary-workflow" / "cluster.json", False),
        (project.resolve() / ".mary-workflow" / "cluster.json", False),
    ]
    if config_path is not None:
        candidates.append((Path(config_path).expanduser().resolve(), True))
    for path, required in candidates:
        if not path.is_file():
            if required:
                raise FileNotFoundError(f"Cluster config not found: {path}")
            continue
        _merge_config(cfg, json.loads(path.read_text(encoding="utf-8")))
    return cfg


def resolve_node(cfg: dict[str, Any], node: str) -> dict[str, Any]:
    validate_node_name(node)
    entry = deepcopy(cfg.get("nodes", {}).get(node, {}))
    entry.setdefault("ssh", node)
    entry.setdefault("kind", "auto")
    entry.setdefault("default_remote_root", "~/work")
    entry["name"] = node
    return entry


def init_config(project: Path, *, global_config: bool = False,
                nodes: list[str] | None = None, force: bool = False) -> Path:
    project = project.resolve()
    if global_config:
        target = Path.home() / ".mary-workflow" / "cluster.json"
    else:
        ensure_workflow_gitignore(project)
        target = project / ".mary-workflow" / "cluster.json"
    if target.exists() and not force:
        raise ValueError(f"Cluster config already exists at {target}; pass --force to overwrite.")
    selected = deepcopy(DEFAULT_NODES)
    if nodes:
        filtered: dict[str, Any] = {}
        for name in nodes:
            validate_node_name(name)
            filtered[name] = deepcopy(DEFAULT_NODES.get(name, {
                "ssh": name,
                "kind": "auto",
                "default_remote_root": "~/work",
            }))
        selected = filtered
    payload = {"hub": DEFAULT_HUB, "nodes": selected}
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(target, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return target


def _ssh_target(node_cfg: dict[str, Any]) -> str:
    ssh_host = str(node_cfg.get("ssh") or node_cfg["name"]).strip()
    validate_node_name(ssh_host)
    user = node_cfg.get("user")
    if user and "@" not in ssh_host:
        user_str = str(user).strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]+", user_str):
            raise ValueError(f"Invalid SSH user: {user_str!r}")
        return f"{user_str}@{ssh_host}"
    return ssh_host


def _control_dir() -> Path:
    directory = Path(tempfile.gettempdir()) / f"mw-ssh-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory


def ssh_transport_options(node_cfg: dict[str, Any], *, timeout: int = 8, use_mux: bool = True) -> list[str]:
    args = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", f"ConnectTimeout={max(1, int(timeout))}",
    ]
    if use_mux:
        ctrl = _control_dir()
        args.extend([
            "-o", "ControlMaster=auto",
            "-o", "ControlPersist=300",
            "-o", f"ControlPath={ctrl}/%C",
        ])
    port = node_cfg.get("port")
    if port is not None:
        port_num = int(port)
        if port_num <= 0 or port_num > 65535:
            raise ValueError(f"Invalid SSH port: {port!r}")
        args.extend(["-p", str(port_num)])
    identity = node_cfg.get("identity_file")
    if identity:
        args.extend(["-i", str(identity)])
    return args


def ssh_base_args(node_cfg: dict[str, Any], *, timeout: int = 8, use_mux: bool = True) -> list[str]:
    return ssh_transport_options(node_cfg, timeout=timeout, use_mux=use_mux) + ["--", _ssh_target(node_cfg)]


def run_ssh(node_cfg: dict[str, Any], remote_cmd: str, *, stdin_text: str | None = None,
            timeout: float | None = 15, use_mux: bool = True) -> subprocess.CompletedProcess[str]:
    connect_timeout = min(30, max(2, int(timeout or 8)))
    cmd = ssh_base_args(node_cfg, timeout=connect_timeout, use_mux=use_mux) + [remote_cmd]
    return subprocess.run(cmd, input=stdin_text, text=True, capture_output=True, timeout=timeout)


def run_rsync(src: str, dst: str, *, ssh_cmd: str | None = None,
              excludes: tuple[str, ...] | list[str] = (),
              respect_gitignore: bool = False, delete: bool = False,
              dry_run: bool = False, partial: bool = False,
              timeout: float | None = None, files: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    cmd = ["rsync", "-az"]
    if files is not None:
        cmd.extend(["--from0", "--files-from=-"])
    if partial:
        cmd.append("--partial")
    if delete:
        cmd.append("--delete")
    if dry_run:
        cmd.extend(["--dry-run", "--itemize-changes"])
    if respect_gitignore:
        cmd.append("--filter=:- .gitignore")
    if ssh_cmd:
        cmd.extend(["-e", ssh_cmd])
    for pattern in excludes:
        cmd.extend(["--exclude", pattern])
    cmd.extend(["--", src, dst])
    payload = "".join(name + "\0" for name in files) if files is not None else None
    return subprocess.run(cmd, input=payload, text=True, errors="surrogateescape", capture_output=True, timeout=timeout)


def _to_int(value: str) -> int | None:
    try:
        return int(float(value.strip()))
    except (TypeError, ValueError):
        return None


def parse_nvidia_smi(text: str, *, vram_free_mb: int = 1500, util_free_pct: int = 15) -> list[dict[str, Any]]:
    gpus: list[dict[str, Any]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "ERR":
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 6:
            continue
        index = _to_int(parts[0])
        if index is None:
            continue
        mem_total = _to_int(parts[2])
        mem_used = _to_int(parts[3])
        mem_free = _to_int(parts[4])
        util = _to_int(parts[5])
        uuid = parts[6] if len(parts) >= 7 else ""
        is_free = (
            mem_free is not None
            and util is not None
            and mem_free >= vram_free_mb
            and util <= util_free_pct
        )
        gpus.append({
            "index": index,
            "name": parts[1],
            "mem_total_mb": mem_total,
            "mem_used_mb": mem_used,
            "mem_free_mb": mem_free,
            "util_pct": util,
            "uuid": uuid,
            "free": is_free,
        })
    return gpus


def _parse_sections(stdout: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in stdout.splitlines():
        match = re.fullmatch(r"===([A-Z0-9_]+)===", line.strip())
        if match:
            current = match.group(1)
            sections.setdefault(current, [])
        elif current is not None:
            sections[current].append(line)
    return {key: "\n".join(lines).strip() for key, lines in sections.items()}


def _parse_disks(text: str) -> list[dict[str, Any]]:
    disks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("Filesystem"):
            continue
        parts = stripped.split()
        if len(parts) < 6:
            continue
        mount = " ".join(parts[5:])
        if mount in seen:
            continue
        seen.add(mount)
        avail = _to_int(parts[3].rstrip("Mm"))
        total = _to_int(parts[1].rstrip("Mm"))
        disks.append({
            "filesystem": parts[0],
            "mount": mount,
            "total_mb": total,
            "avail_mb": avail,
            "use_pct": parts[4],
        })
    return disks


def _parse_xrt(text: str) -> list[dict[str, str]]:
    devices: list[dict[str, str]] = []
    for line in text.splitlines():
        match = re.search(r"\[([0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F])\]\s*:\s*(.+)", line)
        if match:
            devices.append({"bdf": match.group(1), "platform": match.group(2).strip()})
    return devices


def parse_probe_output(node_name: str, stdout: str, *,
                       vram_free_mb: int = 1500, util_free_pct: int = 15) -> dict[str, Any]:
    sec = _parse_sections(stdout)
    gpus = parse_nvidia_smi(sec.get("NVIDIA", ""), vram_free_mb=vram_free_mb, util_free_pct=util_free_pct)
    mem_parts = sec.get("MEM", "").split()
    load_parts = sec.get("LOAD", "").split()
    tools: dict[str, bool] = {}
    for token in sec.get("TOOLS", "").split():
        if "=" in token:
            k, v = token.split("=", 1)
            tools[k] = v == "1"
    xrt_devices = _parse_xrt(sec.get("XRT", ""))
    return {
        "node": node_name,
        "reachable": True,
        "hostname": sec.get("HOST", "").splitlines()[0].strip() if sec.get("HOST") else "",
        "load_1m": float(load_parts[0]) if load_parts and re.fullmatch(r"[0-9.]+", load_parts[0]) else None,
        "mem_total_mb": _to_int(mem_parts[0]) if len(mem_parts) >= 1 else None,
        "mem_used_mb": _to_int(mem_parts[1]) if len(mem_parts) >= 2 else None,
        "mem_avail_mb": _to_int(mem_parts[2]) if len(mem_parts) >= 3 else None,
        "disks": _parse_disks(sec.get("DISK", "")),
        "gpus": gpus,
        "free_gpus": [g["index"] for g in gpus if g["free"]],
        "rocm_raw": sec.get("ROCM", ""),
        "xrt_devices": xrt_devices,
        "tools": tools,
    }


def probe_nodes(project: Path, nodes: list[str] | None = None, *,
                config_path: Path | None = None, timeout: int = 10,
                vram_free_mb: int = 1500, util_free_pct: int = 15) -> dict[str, Any]:
    cfg = load_config(project, config_path)
    targets = list(nodes) if nodes else list(cfg["nodes"])
    for name in targets:
        validate_node_name(name)

    def _one(name: str) -> dict[str, Any]:
        node_cfg = resolve_node(cfg, name)
        try:
            proc = run_ssh(node_cfg, "bash -s", stdin_text=PROBE_SCRIPT, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"node": name, "reachable": False, "error": str(exc), "gpus": [], "free_gpus": []}
        if proc.returncode != 0:
            return {
                "node": name,
                "reachable": False,
                "error": (proc.stderr or f"SSH exited {proc.returncode}").strip(),
                "gpus": [],
                "free_gpus": [],
            }
        return parse_probe_output(name, proc.stdout, vram_free_mb=vram_free_mb, util_free_pct=util_free_pct)

    workers = min(8, max(1, len(targets)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_one, targets))

    candidates: list[dict[str, Any]] = []
    for item in results:
        for gpu in item.get("gpus", []):
            if gpu.get("free"):
                candidates.append({
                    "node": item["node"],
                    "index": gpu["index"],
                    "name": gpu["name"],
                    "mem_free_mb": gpu.get("mem_free_mb") or 0,
                    "mem_used_mb": gpu.get("mem_used_mb") or 0,
                    "util_pct": gpu.get("util_pct") or 0,
                })
    candidates.sort(key=lambda g: (-g["mem_free_mb"], g["mem_used_mb"], g["node"], g["index"]))
    return {
        "probed_at": now(),
        "hub": cfg["hub"],
        "local_hostname": socket.gethostname(),
        "nodes": results,
        "recommended_free_gpus": candidates,
    }


def format_probe_table(report: dict[str, Any]) -> str:
    lines = [
        f"Hub: {report.get('hub')} (local: {report.get('local_hostname')})  Probed: {report.get('probed_at')}",
        f"{'NODE':<10} {'STATUS':<11} {'LOAD':<6} {'MEM_AVAIL':<10} {'FREE_GPUS / DEVICES':<36} {'ROOT_DISK'}",
    ]
    for item in report.get("nodes", []):
        if not item.get("reachable"):
            lines.append(f"{item['node']:<10} {'UNREACHABLE':<11} {'-':<6} {'-':<10} {item.get('error', '')[:36]:<36} -")
            continue
        load = f"{item['load_1m']:.2f}" if item.get("load_1m") is not None else "-"
        mem = f"{item['mem_avail_mb']}M" if item.get("mem_avail_mb") is not None else "-"
        gpus = item.get("gpus", [])
        if gpus:
            free = item.get("free_gpus", [])
            dev = f"free={free} ({len(free)}/{len(gpus)} {gpus[0]['name']})"
        elif item.get("xrt_devices"):
            dev = "FPGA: " + ", ".join(d["bdf"] for d in item["xrt_devices"])
        elif item.get("rocm_raw"):
            dev = "AMD ROCm (see JSON)"
        else:
            dev = "CPU / no GPU detected"
        disks = item.get("disks", [])
        disk_str = f"{disks[0]['mount']} {disks[0]['avail_mb']}M free" if disks and disks[0].get("avail_mb") is not None else "-"
        lines.append(f"{item['node']:<10} {'OK':<11} {load:<6} {mem:<10} {dev[:36]:<36} {disk_str}")
    return "\n".join(lines) + "\n"


def _default_remote_dir(project: Path, node_cfg: dict[str, Any], remote_dir: str | None) -> str:
    if remote_dir:
        return _check_clean_path(remote_dir)
    base = str(node_cfg.get("default_remote_root") or "~/work").rstrip("/")
    return f"{base}/{project.name}"


def code_files(project: Path, extra: list[str] | None = None) -> list[str]:
    """Send tracked working copies, plus individually named project files."""
    git = subprocess.run(["git", "ls-files", "--cached", "-z"], cwd=project,
                         capture_output=True, timeout=30)
    if git.returncode and not extra:
        raise ValueError("Code sync requires Git or explicit --include-file paths.")
    names = set(os.fsdecode(git.stdout).split("\0")) if not git.returncode else set()
    names.discard("")
    for name in extra or ():
        path = project / name
        if (Path(name).is_absolute() or ".." in Path(name).parts or
                path.resolve() != path or not path.is_file()):
            raise ValueError(f"Expected a file inside the project: {name}")
        names.add(str(Path(name)))
    # Never follow a replaced parent symlink into a different source tree.
    selected = sorted(n for n in names if (project / n).is_file()
                      and (project / n).resolve() == project / n)
    if not selected:
        raise ValueError("No code files selected. Stage files or use --include-file.")
    return selected


def sync_code(project: Path, node: str, *, remote_dir: str | None = None,
              mode: str = "rsync", branch: str | None = None, ref: str | None = None,
              excludes: list[str] | None = None, respect_gitignore: bool = False,
              include_files: list[str] | None = None,
              delete: bool = False, dry_run: bool = False,
              config_path: Path | None = None, timeout: int = 60) -> dict[str, Any]:
    project = project.resolve()
    cfg = load_config(project, config_path)
    node_cfg = resolve_node(cfg, node)
    target_dir = _default_remote_dir(project, node_cfg, remote_dir)
    ssh_target = _ssh_target(node_cfg)

    if include_files and mode != "rsync":
        raise ValueError("--include-file requires rsync")
    if mode == "rsync":
        if delete:
            raise ValueError("Refusing --delete with selective code sync.")
        files = code_files(project, include_files)
        if not dry_run:
            mk = run_ssh(node_cfg, f"mkdir -p {remote_path_expr(target_dir)}", timeout=min(15, timeout))
            if mk.returncode != 0:
                raise RuntimeError(f"Failed to prepare remote dir on {node}: {mk.stderr.strip()}")
        ssh_cmd = shlex.join(ssh_transport_options(node_cfg, timeout=min(30, timeout)))
        all_excludes = list(DEFAULT_RSYNC_EXCLUDES) + list(excludes or [])
        proc = run_rsync(
            f"{project}/",
            rsync_remote_spec(ssh_target, target_dir.rstrip("/")) + "/",
            ssh_cmd=ssh_cmd,
            excludes=all_excludes, files=files,
            respect_gitignore=respect_gitignore,
            delete=delete,
            dry_run=dry_run,
            timeout=timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"rsync to {node} failed ({proc.returncode}): {proc.stderr.strip()}")
        return {
            "mode": "rsync",
            "node": node,
            "remote_dir": target_dir,
            "dry_run": dry_run,
            "output": proc.stdout.strip(),
        }

    if mode == "git":
        target_expr = remote_path_expr(target_dir)
        if branch:
            cmd = (
                f"git -C {target_expr} fetch origin --prune && "
                f"git -C {target_expr} checkout {shlex.quote(branch)} && "
                f"git -C {target_expr} pull --ff-only origin {shlex.quote(branch)}"
            )
            checked = branch
        else:
            resolved_ref = ref
            if not resolved_ref:
                head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project,
                                      capture_output=True, text=True, timeout=5)
                if head.returncode != 0 or not head.stdout.strip():
                    raise ValueError("Cannot resolve local git HEAD; pass --ref or --branch, or use --mode rsync.")
                resolved_ref = head.stdout.strip()
            cmd = (
                f"git -C {target_expr} fetch origin --prune && "
                f"git -C {target_expr} checkout --detach {shlex.quote(resolved_ref)}"
            )
            checked = resolved_ref
        if dry_run:
            return {"mode": "git", "node": node, "remote_dir": target_dir, "target": checked, "dry_run": True, "command": cmd}
        proc = run_ssh(node_cfg, cmd, timeout=timeout)
        if proc.returncode != 0:
            raise RuntimeError(f"Remote git sync on {node} failed ({proc.returncode}): {proc.stderr.strip()}")
        return {
            "mode": "git",
            "node": node,
            "remote_dir": target_dir,
            "target": checked,
            "dry_run": False,
            "stdout": proc.stdout.strip(),
        }

    raise ValueError(f"Unsupported sync mode: {mode}")


def build_remote_wrapper_script(*, run_id: str, remote_dir: str, remote_run_dir: str,
                                remote_output_dir: str, argv: list[str],
                                gpu: str | None = None, env_cmd: str | None = None,
                                timeout_seconds: float | None = None) -> str:
    if not argv:
        raise ValueError("Executable argv is required.")
    lines = [
        "#!/usr/bin/env bash",
        "set -o pipefail",
        f"RUN_DIR={remote_path_expr(remote_run_dir)}",
        f"WORK_DIR={remote_path_expr(remote_dir)}",
        f"OUT_DIR={remote_path_expr(remote_output_dir)}",
        'mkdir -p "$RUN_DIR" "$OUT_DIR"',
        'if [ -f "$RUN_DIR/USER_STOP" ]; then',
        '  date -u +%Y-%m-%dT%H:%M:%SZ > "$RUN_DIR/ended_at.tmp" && mv "$RUN_DIR/ended_at.tmp" "$RUN_DIR/ended_at"',
        '  exit 0',
        'fi',
        'printf \'%s\\n\' "$$" > "$RUN_DIR/pid.tmp" && mv "$RUN_DIR/pid.tmp" "$RUN_DIR/pid"',
        'PGID="$(ps -o pgid= -q $$ 2>/dev/null | tr -d \' \')"',
        'printf \'%s\\n\' "${PGID:-$$}" > "$RUN_DIR/pgid.tmp" && mv "$RUN_DIR/pgid.tmp" "$RUN_DIR/pgid"',
        'date -u +%Y-%m-%dT%H:%M:%SZ > "$RUN_DIR/started_at.tmp" && mv "$RUN_DIR/started_at.tmp" "$RUN_DIR/started_at"',
        f"export MARY_RUN_ID={shlex.quote(run_id)}",
        'export MARY_OUTPUT_DIR="$OUT_DIR"',
    ]
    if gpu is not None:
        lines.append(f"export CUDA_VISIBLE_DEVICES={shlex.quote(gpu)}")
    if env_cmd:
        lines.extend([env_cmd, 'if [ "$?" -ne 0 ]; then echo 2 > "$RUN_DIR/exit_code"; exit 2; fi'])
    lines.append(
        'cd "$WORK_DIR" || { echo "Missing remote workdir: $WORK_DIR" >&2; '
        'printf "2\\n" > "$RUN_DIR/exit_code.tmp" && mv "$RUN_DIR/exit_code.tmp" "$RUN_DIR/exit_code"; exit 2; }'
    )
    cmd_str = shlex.join(argv)
    if timeout_seconds is not None:
        timeout_arg = str(int(timeout_seconds)) if float(timeout_seconds).is_integer() else f"{timeout_seconds:g}"
        lines.extend([
            'if command -v timeout >/dev/null 2>&1; then',
            f'  timeout --signal=TERM --kill-after=5 {shlex.quote(timeout_arg)} {cmd_str} >"$RUN_DIR/stdout.log" 2>"$RUN_DIR/stderr.log"',
            'else',
            '  echo "Cannot enforce budget: timeout missing" >"$RUN_DIR/stderr.log"; (exit 127)',
            'fi',
        ])
    else:
        lines.append(f'{cmd_str} >"$RUN_DIR/stdout.log" 2>"$RUN_DIR/stderr.log"')
    lines.extend([
        'RC=$?',
        'date -u +%Y-%m-%dT%H:%M:%SZ > "$RUN_DIR/ended_at.tmp" && mv "$RUN_DIR/ended_at.tmp" "$RUN_DIR/ended_at"',
        'printf \'%s\\n\' "$RC" > "$RUN_DIR/exit_code.tmp" && mv "$RUN_DIR/exit_code.tmp" "$RUN_DIR/exit_code"',
        'exit "$RC"',
    ])
    return "\n".join(lines) + "\n"


def _local_git_head(project: Path) -> str | None:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project,
                              capture_output=True, text=True, timeout=1)
        return proc.stdout.strip() if proc.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _save_run(project: Path, record: dict[str, Any]) -> None:
    path = run_record_path(project, record["run_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(record, ensure_ascii=False, indent=2) + "\n")


def _load_run(project: Path, run_id: str) -> dict[str, Any]:
    path = run_record_path(project, run_id)
    if not path.is_file():
        raise ValueError(f"Unknown cluster run ID: {run_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def start_remote_run(project: Path, node: str, argv: list[str], *,
                     remote_dir: str | None = None, run_id: str | None = None,
                     gpu: str | None = None, env_cmd: str | None = None,
                     output_dir: str | None = None, metrics_file: str | None = None,
                     launcher: str = "auto", sync_mode: str = "none",
                     sync_branch: str | None = None, sync_ref: str | None = None,
                     include_files: list[str] | None = None,
                     timeout: float | None = None, config_path: Path | None = None) -> dict[str, Any]:
    project = project.resolve()
    if not project.is_dir() or not argv:
        raise ValueError("A valid project directory and executable argv are required.")
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("Timeout must be a finite positive number.")
    if gpu is not None:
        validate_gpu_spec(gpu)
    if launcher not in {"auto", "tmux", "nohup"}:
        raise ValueError(f"Unsupported launcher: {launcher}")
    if include_files and sync_mode != "rsync":
        raise ValueError("--include-file requires --sync rsync")
    if sync_mode not in {"none", "rsync", "git"}:
        raise ValueError(f"Unsupported sync mode: {sync_mode}")

    cfg = load_config(project, config_path)
    node_cfg = resolve_node(cfg, node)
    ssh_target = _ssh_target(node_cfg)
    target_dir = _default_remote_dir(project, node_cfg, remote_dir)
    run_id = validate_run_id(run_id or (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + os.urandom(3).hex()))
    remote_run_dir = f"{target_dir.rstrip('/')}/.mary-cluster/{run_id}"
    remote_output_dir = _check_clean_path(output_dir) if output_dir else f"{remote_run_dir}/output"
    remote_metrics = _check_clean_path(metrics_file) if metrics_file else f"{remote_output_dir.rstrip('/')}/metrics.json"
    effective_env = env_cmd if env_cmd is not None else node_cfg.get("env_setup")

    ensure_workflow_gitignore(project)
    r_dir = runs_dir(project)
    r_dir.mkdir(parents=True, exist_ok=True)
    record_file = run_record_path(project, run_id)

    record = {
        "cluster_schema": CLUSTER_SCHEMA,
        "run_id": run_id,
        "hub": cfg["hub"],
        "node": node,
        "ssh_target": ssh_target,
        "remote_dir": target_dir,
        "remote_run_dir": remote_run_dir,
        "remote_output_dir": remote_output_dir,
        "metrics_file": remote_metrics,
        "stdout_log": f"{remote_run_dir}/stdout.log",
        "stderr_log": f"{remote_run_dir}/stderr.log",
        "gpu": gpu,
        "argv": argv,
        "env_cmd": effective_env,
        "timeout_seconds": timeout,
        "launch_id": os.urandom(12).hex(),
        "local_commit": _local_git_head(project),
        "remote_commit": None, "remote_dirty": None, "git_commit": None,
        "sync_mode": sync_mode, "sync_ref": sync_ref, "sync_branch": sync_branch,
        "include_files": include_files or [],
        "launcher": None, "tmux_session": None, "attach_cmd": None,
        "execution_status": "launching",
        "assessment_status": "unreviewed",
        "stop_requested": False,
        "stop_reason": None,
        "exit_code": None,
        "reachable": None,
        "created_at": now(),
        "updated_at": now(),
    }
    with workflow_lock(cluster_root(project)):
        if record_file.exists():
            raise FileExistsError(f"Cluster run ID already reserved: {run_id}")
        _save_run(project, record)

    dispatched = False
    try:
        if sync_mode != "none":
            sync_code(project, node, remote_dir=target_dir, mode=sync_mode,
                      branch=sync_branch, ref=sync_ref, include_files=include_files, config_path=config_path)

        wrapper = build_remote_wrapper_script(
            run_id=run_id,
            remote_dir=target_dir,
            remote_run_dir=remote_run_dir,
            remote_output_dir=remote_output_dir,
            argv=argv,
            gpu=gpu,
            env_cmd=effective_env,
            timeout_seconds=timeout,
        )
        delimiter = f"__MW_WRAPPER_{os.urandom(6).hex()}__"
        while delimiter in wrapper:
            delimiter = f"__MW_WRAPPER_{os.urandom(6).hex()}__"

        run_dir_expr = remote_path_expr(remote_run_dir)
        out_dir_expr = remote_path_expr(remote_output_dir)
        session_name = f"mw-{run_id}"
        session_q = shlex.quote(session_name)

        if launcher == "tmux":
            launch_block = (
                f'command -v tmux >/dev/null 2>&1 || {{ echo "tmux not found on remote host" >&2; exit 3; }}\n'
                f'tmux new-session -d -s {session_q} bash "$RUN_DIR/run.sh"\n'
                f'echo "LAUNCHER=tmux"'
            )
        elif launcher == "nohup":
            launch_block = (
                'nohup setsid "$RUN_DIR/run.sh" </dev/null >/dev/null 2>&1 &\n'
                'echo "LAUNCHER=nohup"'
            )
        else:
            launch_block = (
                f'if command -v tmux >/dev/null 2>&1; then\n'
                f'  tmux new-session -d -s {session_q} bash "$RUN_DIR/run.sh"\n'
                f'  echo "LAUNCHER=tmux"\n'
                f'else\n'
                f'  nohup setsid "$RUN_DIR/run.sh" </dev/null >/dev/null 2>&1 &\n'
                f'  echo "LAUNCHER=nohup"\n'
                f'fi'
            )

        remote_bootstrap = (
            "set -e\n"
            f"RUN_DIR={run_dir_expr}\n"
            f"OUT_DIR={out_dir_expr}\n"
            f"WORK_DIR={remote_path_expr(target_dir)}\n"
            'mkdir -p "$(dirname "$RUN_DIR")"\n'
            'mkdir "$RUN_DIR"\n'
            f'echo {record["launch_id"]} > "$RUN_DIR/launch_id"\n'
            'mkdir -p "$OUT_DIR"\n'
            'if commit=$(git -C "$WORK_DIR" rev-parse --verify HEAD 2>/dev/null); then\n'
            '  echo "remote_commit=$commit" > "$RUN_DIR/source"\n'
            '  if changes=$(git -C "$WORK_DIR" status --porcelain -- . ":!.mary-cluster" 2>/dev/null); then\n'
            '    if [ -n "$changes" ]; then echo remote_dirty=1; else echo remote_dirty=0; fi >> "$RUN_DIR/source"\n'
            '  fi\n'
            '  cat "$RUN_DIR/source"\n'
            'fi\n'
            f"cat <<'{delimiter}' > \"$RUN_DIR/run.sh\"\n"
            f"{wrapper}"
            f"{delimiter}\n"
            'chmod +x "$RUN_DIR/run.sh"\n'
            f"{launch_block}\n"
        )
        with workflow_lock(cluster_root(project)):
            current = _load_run(project, run_id)
            if current["stop_requested"]:
                current.update(execution_status="stopped", stop_reason="USER_STOP", ended_at=now())
                _save_run(project, current)
                return current
        dispatched = True
        proc = run_ssh(node_cfg, "bash -s", stdin_text=remote_bootstrap, timeout=30)
        ack = _parse_kv(proc.stdout)
        if proc.returncode or ack.get("LAUNCHER") not in {"tmux", "nohup"}:
            raise RuntimeError(f"Remote launch not confirmed ({proc.returncode}): {proc.stderr.strip()}")
    except BaseException as exc:
        with workflow_lock(cluster_root(project)):
            current = _load_run(project, run_id)
            if current["execution_status"] == "launching":
                current.update(execution_status="unknown" if dispatched else "failed",
                               observation=str(exc), updated_at=now())
                _save_run(project, current)
        if isinstance(exc, Exception):
            raise RuntimeError(f"Run {run_id} on {node}: {exc}. Check status {run_id} before retrying.") from exc
        raise

    with workflow_lock(cluster_root(project)):
        current = _load_run(project, run_id)
        _record_source(current, ack)
        current["launcher"] = ack["LAUNCHER"]
        if current["launcher"] == "tmux":
            current["tmux_session"] = session_name
            current["attach_cmd"] = f"ssh {ssh_target} -t {shlex.quote(f'tmux attach -t {session_name}')}"
        if current["execution_status"] == "launching":
            current.update(execution_status="running", reachable=True, updated_at=now())
        _save_run(project, current)
    if current["stop_requested"] and current["execution_status"] not in TERMINAL:
        return stop_remote_run(project, run_id, config_path=config_path)
    return current


def _record_source(record: dict[str, Any], values: dict[str, Any]) -> None:
    commit = values.get("remote_commit", "")
    if re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit):
        record["git_commit"] = record["remote_commit"] = commit
    if values.get("remote_dirty") in {"0", "1"}:
        record["remote_dirty"] = values["remote_dirty"] == "1"


def _check_launch(record: dict[str, Any]) -> str:
    # Old manifests predate launch IDs. Never adopt another attempt with the same run ID.
    if not record.get("launch_id"):
        return ""
    return (f'if [ "$(cat "$RUN_DIR/launch_id" 2>/dev/null)" != {shlex.quote(record["launch_id"])} ]; then '
            'echo "Missing or mismatched launch ID" >&2; exit 46; fi\n')


def _parse_kv(text: str) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            parsed[k.strip()] = v.strip()
    return parsed


def reconcile_remote_status(record: dict[str, Any], obs: dict[str, Any]) -> dict[str, Any]:
    updated = deepcopy(record)
    updated["updated_at"] = now()
    if not obs.get("reachable"):
        updated["reachable"] = False
        updated["observation"] = f"SSH unreachable: {obs.get('error', 'unknown error')}"
        return updated

    updated["reachable"] = True
    updated.pop("observation", None)
    _record_source(updated, obs)
    user_stop = bool(updated.get("stop_requested")) or obs.get("user_stop") == "1"
    if user_stop:
        updated["stop_requested"] = True
    for key in ("started_at", "ended_at"):
        if obs.get(key):
            updated[key] = obs[key]
    for int_key in ("pid", "pgid", "stdout_bytes", "stderr_bytes"):
        val = _to_int(obs.get(int_key, ""))
        if val is not None:
            updated[int_key] = val

    raw_rc = obs.get("exit_code", "")
    rc = _to_int(raw_rc) if raw_rc != "" else None
    if rc is not None:
        updated["exit_code"] = rc
        if user_stop:
            updated["execution_status"] = "stopped"
            updated["stop_reason"] = updated.get("stop_reason") or "USER_STOP"
        elif rc == 0:
            updated["execution_status"] = "completed"
            updated["stop_reason"] = None
        else:
            updated["execution_status"] = "failed"
            if rc == 124 and updated.get("timeout_seconds") and not updated.get("stop_reason"):
                updated["stop_reason"] = "TIMEOUT"
        return updated

    if obs.get("pid_alive") == "1" or obs.get("tmux_alive") == "1":
        updated["execution_status"] = "running"
        return updated

    if user_stop:
        updated["execution_status"] = "stopped"
        updated["stop_reason"] = updated.get("stop_reason") or "USER_STOP"
        return updated

    updated["execution_status"] = "unknown"
    updated["observation"] = (
        "Remote run directory missing." if obs.get("dir_exists") == "0"
        else "Remote process absent without exit_code."
    )
    return updated


def _probe_single_run(cfg: dict[str, Any], record: dict[str, Any], *, timeout: int = 8) -> dict[str, Any]:
    node_cfg = resolve_node(cfg, record["node"])
    run_dir_expr = remote_path_expr(record["remote_run_dir"])
    session = record.get("tmux_session") or f"mw-{record['run_id']}"
    script = (
        f"RUN_DIR={run_dir_expr}\n"
        f"SESSION={shlex.quote(session)}\n"
        + _check_launch(record)
        + 'if [ -f "$RUN_DIR/source" ]; then cat "$RUN_DIR/source"; fi\n'
        'echo "dir_exists=$([ -d "$RUN_DIR" ] && echo 1 || echo 0)"\n'
        'echo "exit_code=$(cat "$RUN_DIR/exit_code" 2>/dev/null || true)"\n'
        'echo "started_at=$(cat "$RUN_DIR/started_at" 2>/dev/null || true)"\n'
        'echo "ended_at=$(cat "$RUN_DIR/ended_at" 2>/dev/null || true)"\n'
        'echo "user_stop=$([ -f "$RUN_DIR/USER_STOP" ] && echo 1 || echo 0)"\n'
        'PID="$(cat "$RUN_DIR/pid" 2>/dev/null || true)"\n'
        'PGID="$(cat "$RUN_DIR/pgid" 2>/dev/null || true)"\n'
        'echo "pid=$PID"\n'
        'echo "pgid=$PGID"\n'
        'PID_ALIVE=0\n'
        'if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then PID_ALIVE=1; fi\n'
        'echo "pid_alive=$PID_ALIVE"\n'
        'TMUX_ALIVE=0\n'
        'if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$SESSION" 2>/dev/null; then TMUX_ALIVE=1; fi\n'
        'echo "tmux_alive=$TMUX_ALIVE"\n'
        'echo "stdout_bytes=$(wc -c < "$RUN_DIR/stdout.log" 2>/dev/null | tr -d \' \' || echo 0)"\n'
        'echo "stderr_bytes=$(wc -c < "$RUN_DIR/stderr.log" 2>/dev/null | tr -d \' \' || echo 0)"\n'
    )
    try:
        proc = run_ssh(node_cfg, "bash -s", stdin_text=script, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return reconcile_remote_status(record, {"reachable": False, "error": str(exc)})
    if proc.returncode == 46:
        return {**record, "reachable": True, "execution_status": "unknown",
                "observation": proc.stderr.strip(), "updated_at": now()}
    if proc.returncode != 0:
        return reconcile_remote_status(record, {
            "reachable": False,
            "error": (proc.stderr or f"SSH exited {proc.returncode}").strip(),
        })
    obs = _parse_kv(proc.stdout)
    obs["reachable"] = True
    return reconcile_remote_status(record, obs)


def list_runs(project: Path) -> list[dict[str, Any]]:
    directory = runs_dir(project)
    if not directory.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            items.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    items.sort(key=lambda item: (item.get("created_at", ""), item.get("run_id", "")))
    return items


def status_runs(project: Path, run_ids: list[str] | None = None, *,
                all_runs: bool = False, refresh: bool = False,
                config_path: Path | None = None, timeout: int = 8) -> list[dict[str, Any]]:
    cfg = load_config(project, config_path)
    if run_ids:
        records = [_load_run(project, rid) for rid in run_ids]
    else:
        all_records = list_runs(project)
        records = all_records if all_runs else [r for r in all_records if r.get("execution_status") not in TERMINAL]
        if not records and all_records and not all_runs:
            records = all_records

    to_query = [r for r in records if refresh or r.get("execution_status") not in TERMINAL]
    queried_map: dict[str, dict[str, Any]] = {}
    if to_query:
        workers = min(8, len(to_query))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            updated_list = list(pool.map(lambda rec: _probe_single_run(cfg, rec, timeout=timeout), to_query))
        for original, rec in zip(to_query, updated_list):
            with workflow_lock(cluster_root(project)):
                current = _load_run(project, rec["run_id"])
                if current == original:
                    _save_run(project, rec)
                else:
                    rec = current  # A concurrent stop/launch takes precedence.
                queried_map[rec["run_id"]] = rec
    return [queried_map.get(r["run_id"], r) for r in records]


def tail_logs(project: Path, run_id: str, *, stream: str = "both", lines: int = 80,
              config_path: Path | None = None, timeout: int = 12) -> dict[str, Any]:
    if lines <= 0:
        raise ValueError("--lines must be positive.")
    if stream not in {"stdout", "stderr", "both"}:
        raise ValueError(f"Unsupported stream: {stream}")
    cfg = load_config(project, config_path)
    record = _load_run(project, run_id)
    node_cfg = resolve_node(cfg, record["node"])
    run_dir_expr = remote_path_expr(record["remote_run_dir"])
    want_out = stream in {"stdout", "both"}
    want_err = stream in {"stderr", "both"}
    script_lines = [f"RUN_DIR={run_dir_expr}", _check_launch(record)]
    if want_out:
        script_lines.extend([
            'echo "===STDOUT==="',
            f'if [ -f "$RUN_DIR/stdout.log" ]; then tail -n {int(lines)} "$RUN_DIR/stdout.log"; fi',
        ])
    if want_err:
        script_lines.extend([
            'echo; echo "===STDERR==="',
            f'if [ -f "$RUN_DIR/stderr.log" ]; then tail -n {int(lines)} "$RUN_DIR/stderr.log"; fi',
        ])
    proc = run_ssh(node_cfg, "bash -s", stdin_text="\n".join(script_lines) + "\n", timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to read logs from {record['node']}: {proc.stderr.strip()}")
    sec = _parse_sections(proc.stdout)
    result: dict[str, Any] = {"run_id": run_id, "node": record["node"]}
    if want_out:
        result["stdout"] = sec.get("STDOUT", "")
    if want_err:
        result["stderr"] = sec.get("STDERR", "")
    return result


def stop_remote_run(project: Path, run_id: str, *, config_path: Path | None = None, timeout: int = 15) -> dict[str, Any]:
    cfg = load_config(project, config_path)
    with workflow_lock(cluster_root(project)):
        record = _load_run(project, run_id)
        if record.get("execution_status") in TERMINAL:
            return record
        record["stop_requested"] = True
        record["updated_at"] = now()
        _save_run(project, record)

    node_cfg = resolve_node(cfg, record["node"])
    run_dir_expr = remote_path_expr(record["remote_run_dir"])
    script = (
        f"RUN_DIR={run_dir_expr}\n"
        + _check_launch(record)
        + 'mkdir -p "$RUN_DIR"\n'
        'date -u +%Y-%m-%dT%H:%M:%SZ > "$RUN_DIR/USER_STOP"\n'
        'PID="$(cat "$RUN_DIR/pid" 2>/dev/null || true)"\n'
        'PGID="$(cat "$RUN_DIR/pgid" 2>/dev/null || true)"\n'
        'if [ -f "$RUN_DIR/exit_code" ]; then echo "exit_code=$(cat "$RUN_DIR/exit_code")"; exit 0; fi\n'
        'case "$PID:$PGID" in *[!0-9:]*) exit 47 ;; esac\n'
        'if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then\n'
        '  grep -Fzqx -- "$RUN_DIR/run.sh" "/proc/$PID/cmdline" || exit 47\n'
        '  [ "$(ps -o pgid= -q "$PID" | tr -d " ")" = "$PGID" ] || exit 47\n'
        'else PID=""; PGID=""; fi\n'
        # GNU timeout creates a separate group for the timed command.
        'GROUPS_TO_STOP="$PGID"\n'
        'if [ -n "$PID" ]; then\n'
        # On shared hosts ps --ppid scans every process and can outlive a short trial.
        '  for child in $(cat "/proc/$PID/task/$PID/children" 2>/dev/null); do\n'
        '    read -r id comm state parent group rest < "/proc/$child/stat" || continue\n'
        '    if [[ "$comm" == "(timeout)" && "$parent" == "$PID" && "$id" == "$group" ]]; then\n'
        '      GROUPS_TO_STOP="$GROUPS_TO_STOP $group"\n'
        '    fi\n'
        '  done\n'
        'fi\n'
        'for group in $GROUPS_TO_STOP; do kill -TERM -- "-$group" 2>/dev/null || true; done\n'
        'for group in $GROUPS_TO_STOP; do\n'
        '  for _ in 1 2 3 4 5; do\n'
        '    kill -0 -- "-$group" 2>/dev/null || break; sleep 0.2\n'
        '  done\n'
        '  kill -KILL -- "-$group" 2>/dev/null || true\n'
        'done\n'
        'echo "exit_code=$(cat "$RUN_DIR/exit_code" 2>/dev/null || true)"\n'
        'echo "ended_at=$(cat "$RUN_DIR/ended_at" 2>/dev/null || true)"\n'
    )
    try:
        proc = run_ssh(node_cfg, "bash -s", stdin_text=script, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        record["reachable"] = False
        record["observation"] = f"Stop requested locally; SSH unreachable: {exc}"
        _save_run(project, record)
        return record
    if proc.returncode != 0:
        record["reachable"] = False
        record["observation"] = f"Stop requested locally; SSH error: {proc.stderr.strip()}"
        _save_run(project, record)
        return record
    kv = _parse_kv(proc.stdout)
    record["reachable"] = True
    record.pop("observation", None)
    record["execution_status"] = "stopped"
    record["stop_reason"] = "USER_STOP"
    record["ended_at"] = kv.get("ended_at") or now()
    if kv.get("exit_code"):
        rc = _to_int(kv["exit_code"])
        if rc is not None:
            record["exit_code"] = rc
    record["updated_at"] = now()
    _save_run(project, record)
    return record


def transfer_file(project: Path, *, direction: str, node: str, remote_path: str, local_path: Path,
                  dry_run: bool = False, delete: bool = False,
                  config_path: Path | None = None, timeout: int | None = None) -> dict[str, Any]:
    cfg = load_config(project, config_path)
    node_cfg = resolve_node(cfg, node)
    ssh_target = _ssh_target(node_cfg)
    _check_clean_path(remote_path)
    ssh_cmd = shlex.join(ssh_transport_options(node_cfg, timeout=30))
    local_resolved = (project / local_path).resolve()
    local_spec = str(local_resolved) + ("/" if str(local_path).endswith("/") else "")
    remote_spec = rsync_remote_spec(ssh_target, remote_path)

    if direction == "pull":
        if not dry_run:
            target_parent = local_resolved if str(local_path).endswith("/") else local_resolved.parent
            target_parent.mkdir(parents=True, exist_ok=True)
        proc = run_rsync(remote_spec, local_spec, ssh_cmd=ssh_cmd, partial=True,
                         delete=delete, dry_run=dry_run, timeout=timeout)
    elif direction == "push":
        if not dry_run and not str(remote_path).endswith("/"):
            parent = str(PurePosixPath(remote_path).parent)
            if parent and parent != ".":
                run_ssh(node_cfg, f"mkdir -p {remote_path_expr(parent)}", timeout=15)
        elif not dry_run:
            run_ssh(node_cfg, f"mkdir -p {remote_path_expr(remote_path)}", timeout=15)
        proc = run_rsync(local_spec, remote_spec, ssh_cmd=ssh_cmd, partial=True,
                         delete=delete, dry_run=dry_run, timeout=timeout)
    else:
        raise ValueError(f"Unsupported transfer direction: {direction}")

    if proc.returncode != 0:
        raise RuntimeError(f"Transfer ({direction}) failed ({proc.returncode}): {proc.stderr.strip()}")
    return {
        "direction": direction,
        "node": node,
        "remote": remote_path,
        "local": str(local_resolved),
        "dry_run": dry_run,
        "output": proc.stdout.strip(),
    }


def relay_artifacts(project: Path, *, src_spec: str, dst_spec: str,
                    mode: str = "stream", compress: bool = False,
                    dry_run: bool = False, config_path: Path | None = None,
                    timeout: float | None = None) -> dict[str, Any]:
    if mode not in {"stream", "staged"}:
        raise ValueError(f"Unsupported relay mode: {mode}")
    src_node, src_path = parse_node_path(src_spec)
    dst_node, dst_path = parse_node_path(dst_spec)
    cfg = load_config(project, config_path)
    src_cfg = resolve_node(cfg, src_node)
    dst_cfg = resolve_node(cfg, dst_node)

    if mode == "stream":
        tar_flags_c = "-czf" if compress else "-cf"
        tar_flags_x = "-xzf" if compress else "-xf"
        src_expr = remote_path_expr(src_path.rstrip("/") or "/")
        if src_path.endswith("/"):
            src_cmd = f'SRC={src_expr}; tar {tar_flags_c} - -C "$SRC" .'
        else:
            src_cmd = f'SRC={src_expr}; PARENT=$(dirname "$SRC"); BASE=$(basename "$SRC"); tar {tar_flags_c} - -C "$PARENT" "$BASE"'
        dst_expr = remote_path_expr(dst_path)
        dst_cmd = f'DST={dst_expr}; mkdir -p "$DST" && tar {tar_flags_x} - -C "$DST"'

        if dry_run:
            return {
                "mode": "stream",
                "from": src_spec,
                "to": dst_spec,
                "compress": compress,
                "dry_run": True,
                "src_cmd": src_cmd,
                "dst_cmd": dst_cmd,
            }

        src_ssh = ssh_base_args(src_cfg, timeout=15, use_mux=True) + [src_cmd]
        dst_ssh = ssh_base_args(dst_cfg, timeout=15, use_mux=True) + [dst_cmd]
        src_proc = subprocess.Popen(src_ssh, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        dst_proc = subprocess.Popen(dst_ssh, stdin=src_proc.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert src_proc.stdout is not None
        src_proc.stdout.close()
        dst_out, dst_err = dst_proc.communicate(timeout=timeout)
        src_rc = src_proc.wait(timeout=timeout)
        src_err = src_proc.stderr.read().decode("utf-8", errors="replace") if src_proc.stderr else ""
        if src_rc != 0 or dst_proc.returncode != 0:
            raise RuntimeError(
                f"Stream relay failed (src_rc={src_rc}, dst_rc={dst_proc.returncode}): "
                f"src_err={src_err.strip()!r} dst_err={dst_err.strip()!r}"
            )
        return {
            "mode": "stream",
            "from": src_spec,
            "to": dst_spec,
            "compress": compress,
            "dry_run": False,
            "stdout": dst_out.strip(),
        }

    # Staged two-hop rsync through Hub temporary directory
    src_ssh_cmd = shlex.join(ssh_transport_options(src_cfg, timeout=30))
    dst_ssh_cmd = shlex.join(ssh_transport_options(dst_cfg, timeout=30))
    src_remote = rsync_remote_spec(_ssh_target(src_cfg), src_path)
    dst_remote = rsync_remote_spec(_ssh_target(dst_cfg), dst_path.rstrip("/") + "/")
    if dry_run:
        return {
            "mode": "staged",
            "from": src_spec,
            "to": dst_spec,
            "dry_run": True,
        }
    with tempfile.TemporaryDirectory(prefix="mw-relay-") as tmpdir:
        stage_dir = Path(tmpdir) / "payload"
        stage_dir.mkdir()
        pull_proc = run_rsync(src_remote, f"{stage_dir}/", ssh_cmd=src_ssh_cmd, partial=True, timeout=timeout)
        if pull_proc.returncode != 0:
            raise RuntimeError(f"Staged relay pull from {src_node} failed ({pull_proc.returncode}): {pull_proc.stderr.strip()}")
        mk = run_ssh(dst_cfg, f"mkdir -p {remote_path_expr(dst_path)}", timeout=15)
        if mk.returncode != 0:
            raise RuntimeError(f"Failed to prepare destination on {dst_node}: {mk.stderr.strip()}")
        push_proc = run_rsync(f"{stage_dir}/", dst_remote, ssh_cmd=dst_ssh_cmd, partial=True, timeout=timeout)
        if push_proc.returncode != 0:
            raise RuntimeError(f"Staged relay push to {dst_node} failed ({push_proc.returncode}): {push_proc.stderr.strip()}")
    return {
        "mode": "staged",
        "from": src_spec,
        "to": dst_spec,
        "dry_run": False,
    }


def _parse_metrics_payload(raw_bytes: bytes) -> dict[str, Any]:
    if len(raw_bytes) > MAX_METRICS_BYTES:
        raise ValueError("Metrics file exceeds 1 MiB.")
    values = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(values, dict):
        raise ValueError("Metrics must be a JSON object.")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values.values()):
        raise ValueError("Metrics must be finite numbers.")
    return {"metrics": values, "metrics_status": "observed" if values else "missing"}


def compare_runs(project: Path, run_ids: list[str], *, config_path: Path | None = None,
                 timeout: int = 10) -> dict[str, Any]:
    cfg = load_config(project, config_path)
    records = status_runs(project, run_ids, config_path=config_path, timeout=timeout)

    def _fetch(record: dict[str, Any]) -> dict[str, Any]:
        node_cfg = resolve_node(cfg, record["node"])
        metrics_expr = remote_path_expr(record["metrics_file"])
        cmd = (
            f'RUN_DIR={remote_path_expr(record["remote_run_dir"])}\n'
            + _check_launch(record)
            + f'if [ -f {metrics_expr} ]; then '
            f'SZ=$(wc -c < {metrics_expr} | tr -d " "); '
            f'if [ "$SZ" -gt {MAX_METRICS_BYTES} ]; then exit 45; fi; '
            f'cat {metrics_expr}; '
            f'else exit 44; fi'
        )
        try:
            proc = run_ssh(node_cfg, cmd, timeout=timeout)
            if proc.returncode == 44:
                return {**record, "metrics": {}, "metrics_status": "unavailable", "metrics_error": "Metrics file is missing."}
            if proc.returncode == 45:
                return {**record, "metrics": {}, "metrics_status": "unavailable", "metrics_error": "Metrics file exceeds 1 MiB."}
            if proc.returncode != 0:
                return {**record, "metrics": {}, "metrics_status": "unavailable",
                        "metrics_error": (proc.stderr or f"SSH exited {proc.returncode}").strip()}
            parsed = _parse_metrics_payload(proc.stdout.encode("utf-8"))
            return {**record, **parsed}
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            return {**record, "metrics": {}, "metrics_status": "unavailable", "metrics_error": str(exc)}

    workers = min(8, max(1, len(records)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_fetch, records))
    return {
        "runs": rows,
        "assessment_status": "unreviewed",
        "note": "Observed metrics only; check configuration, data, evaluation and budgets before drawing conclusions.",
    }


def _is_hub_local(hub: str, local_host: str) -> bool:
    h = hub.strip().lower()
    l = local_host.strip().lower()
    return bool(h and (l == h or l.split(".", 1)[0] == h.split(".", 1)[0]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("--config", type=Path, help="Optional extra cluster JSON config")
    sub = parser.add_subparsers(dest="action", required=True)

    p_init = sub.add_parser("init-config", help="Write starter cluster.json")
    p_init.add_argument("--global", dest="global_config", action="store_true")
    p_init.add_argument("--nodes", nargs="+")
    p_init.add_argument("--force", action="store_true")

    sub.add_parser("nodes", help="Show hub and merged node inventory")

    p_probe = sub.add_parser("probe", help="Probe remote GPUs/FPGAs/load/disk in parallel")
    p_probe.add_argument("--nodes", nargs="+")
    p_probe.add_argument("--timeout", type=int, default=10)
    p_probe.add_argument("--vram-free-mb", type=int, default=1500)
    p_probe.add_argument("--util-free-pct", type=int, default=15)
    p_probe.add_argument("--table", action="store_true")

    p_sync = sub.add_parser("sync", help="Sync code from hub or git remote to a spoke")
    p_sync.add_argument("--node", required=True)
    p_sync.add_argument("--remote-dir")
    p_sync.add_argument("--mode", choices=("rsync", "git"), default="rsync")
    p_sync.add_argument("--branch")
    p_sync.add_argument("--ref")
    p_sync.add_argument("--include-file", action="append", help="Include one extra project file in rsync")
    p_sync.add_argument("--exclude", action="append", default=[])
    p_sync.add_argument("--respect-gitignore", action="store_true")
    p_sync.add_argument("--dry-run", action="store_true")
    p_sync.add_argument("--timeout", type=int, default=60)

    p_run = sub.add_parser("run", help="Launch a detached job on a spoke")
    p_run.add_argument("--node", required=True)
    p_run.add_argument("--remote-dir")
    p_run.add_argument("--id", dest="run_id")
    p_run.add_argument("--gpu")
    p_run.add_argument("--env", dest="env_cmd")
    p_run.add_argument("--output-dir")
    p_run.add_argument("--metrics-file")
    p_run.add_argument("--launcher", choices=("auto", "tmux", "nohup"), default="auto")
    p_run.add_argument("--sync", dest="sync_mode", choices=("none", "rsync", "git"), default="none")
    p_run.add_argument("--sync-branch")
    p_run.add_argument("--sync-ref")
    p_run.add_argument("--include-file", action="append", help="Include one extra project file in rsync")
    p_run.add_argument("--timeout", type=float)
    p_run.add_argument("command", nargs=argparse.REMAINDER, help="-- executable arg ...")

    p_status = sub.add_parser("status", help="Reconcile run status from spokes")
    p_status.add_argument("run_ids", nargs="*")
    p_status.add_argument("--all", action="store_true")
    p_status.add_argument("--refresh", action="store_true")
    p_status.add_argument("--timeout", type=int, default=8)

    p_logs = sub.add_parser("logs", help="Tail remote stdout/stderr logs")
    p_logs.add_argument("run_id")
    p_logs.add_argument("--stream", choices=("stdout", "stderr", "both"), default="both")
    p_logs.add_argument("--lines", type=int, default=80)
    p_logs.add_argument("--timeout", type=int, default=12)

    p_stop = sub.add_parser("stop", help="Stop a remote run and mark USER_STOP")
    p_stop.add_argument("run_id")
    p_stop.add_argument("--timeout", type=int, default=15)

    sub.add_parser("list", help="List locally recorded cluster runs without SSH")

    p_pull = sub.add_parser("pull", help="Pull files from a spoke to hub")
    p_pull.add_argument("--node", required=True)
    p_pull.add_argument("--remote", required=True)
    p_pull.add_argument("--local", type=Path, required=True)
    p_pull.add_argument("--delete", action="store_true")
    p_pull.add_argument("--dry-run", action="store_true")

    p_push = sub.add_parser("push", help="Push files from hub to a spoke")
    p_push.add_argument("--node", required=True)
    p_push.add_argument("--local", type=Path, required=True)
    p_push.add_argument("--remote", required=True)
    p_push.add_argument("--delete", action="store_true")
    p_push.add_argument("--dry-run", action="store_true")

    p_relay = sub.add_parser("relay", help="Relay artifacts from spoke A to spoke B via hub")
    p_relay.add_argument("--from", dest="src_spec", required=True, help="nodeA:pathA")
    p_relay.add_argument("--to", dest="dst_spec", required=True, help="nodeB:pathB")
    p_relay.add_argument("--mode", choices=("stream", "staged"), default="stream")
    p_relay.add_argument("--compress", action="store_true")
    p_relay.add_argument("--dry-run", action="store_true")

    p_cmp = sub.add_parser("compare", help="Compare finite metrics across cluster runs")
    p_cmp.add_argument("run_ids", nargs="+")
    p_cmp.add_argument("--timeout", type=int, default=10)

    args = parser.parse_args(argv)
    project = args.project.resolve()
    try:
        if args.action == "init-config":
            path = init_config(project, global_config=args.global_config, nodes=args.nodes, force=args.force)
            print(json.dumps({"config_path": str(path)}, ensure_ascii=False, indent=2))
            return 0
        if args.action == "nodes":
            cfg = load_config(project, args.config)
            local_host = socket.gethostname()
            print(json.dumps({
                "local_hostname": local_host,
                "hub": cfg["hub"],
                "is_hub": _is_hub_local(cfg["hub"], local_host),
                "nodes": cfg["nodes"],
            }, ensure_ascii=False, indent=2))
            return 0
        if args.action == "probe":
            report = probe_nodes(project, args.nodes, config_path=args.config,
                                 timeout=args.timeout, vram_free_mb=args.vram_free_mb,
                                 util_free_pct=args.util_free_pct)
            if args.table:
                print(format_probe_table(report), end="")
            else:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.action == "sync":
            res = sync_code(project, args.node, remote_dir=args.remote_dir, mode=args.mode,
                            branch=args.branch, ref=args.ref, excludes=args.exclude, include_files=args.include_file,
                            respect_gitignore=args.respect_gitignore,
                            dry_run=args.dry_run, config_path=args.config, timeout=args.timeout)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "run":
            cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
            res = start_remote_run(
                project, args.node, cmd, remote_dir=args.remote_dir, run_id=args.run_id,
                gpu=args.gpu, env_cmd=args.env_cmd, output_dir=args.output_dir,
                metrics_file=args.metrics_file, launcher=args.launcher,
                sync_mode=args.sync_mode, sync_branch=args.sync_branch,
                sync_ref=args.sync_ref, include_files=args.include_file, timeout=args.timeout, config_path=args.config,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "status":
            rows = status_runs(project, args.run_ids or None, all_runs=args.all,
                               refresh=args.refresh, config_path=args.config, timeout=args.timeout)
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        if args.action == "logs":
            res = tail_logs(project, args.run_id, stream=args.stream, lines=args.lines,
                            config_path=args.config, timeout=args.timeout)
            if args.stream == "both":
                print("=== STDOUT ===")
                if res.get("stdout"):
                    print(res["stdout"])
                print("=== STDERR ===")
                if res.get("stderr"):
                    print(res["stderr"])
            else:
                out = res.get(args.stream, "")
                if out:
                    print(out)
            return 0
        if args.action == "stop":
            res = stop_remote_run(project, args.run_id, config_path=args.config, timeout=args.timeout)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("reachable", True) else 1
        if args.action == "list":
            print(json.dumps(list_runs(project), ensure_ascii=False, indent=2))
            return 0
        if args.action == "pull":
            res = transfer_file(project, direction="pull", node=args.node,
                                remote_path=args.remote, local_path=args.local,
                                dry_run=args.dry_run, delete=args.delete, config_path=args.config)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "push":
            res = transfer_file(project, direction="push", node=args.node,
                                remote_path=args.remote, local_path=args.local,
                                dry_run=args.dry_run, delete=args.delete, config_path=args.config)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "relay":
            res = relay_artifacts(project, src_spec=args.src_spec, dst_spec=args.dst_spec,
                                  mode=args.mode, compress=args.compress, dry_run=args.dry_run,
                                  config_path=args.config)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "compare":
            res = compare_runs(project, args.run_ids, config_path=args.config, timeout=args.timeout)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"cluster: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
