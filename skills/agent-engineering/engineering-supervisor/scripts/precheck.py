#!/usr/bin/env python3
"""Engineering Supervisor ("吾日三省吾身") — Zero-token precheck & instant analysis CLI.

Python 3.9+, standard library only (zero external dependencies).
Read-only & advisory: never edits business code, never creates/removes worktrees,
and never mutates Orca items or GitHub PRs.

Exit codes:
  --precheck (default, Orca automation contract):
    0  One or more red-line anomalies triggered -> wake coordinator LLM
    1  All monitored projects healthy (0 triggers) -> Orca records skipped_precheck (0 tokens)
    2  Configuration, CLI argument, or unreadable anchor error (JSON on stderr)

  --analyze / --report (manual on-demand reflection):
    0  Analysis completed cleanly (healthy or anomalous)
    2  Configuration, CLI argument, or unreadable anchor error (JSON on stderr)
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

SCHEMA_VERSION = 1

DEFAULT_THRESHOLDS: Dict[str, Any] = {
    "approved_unmerged_hours": 24.0,
    "max_dispatches_per_item": 8,
    "max_review_rounds": 3,
    "max_abandoned_worktrees": 5,
    "zero_deliverable_hours": 48.0,
    "max_sidequest_worker_ratio": 0.4,
    "stalled_worker_hours": 6.0,
    "stalled_in_progress_hours": 24.0,
    "max_needs_you_pileup": 5,
    "max_needs_you_age_hours": 72.0,
    "min_live_workers_for_ratio": 2,
    "churn_active_window_hours": 48.0,
}

STALLED_WORKER_STATES = {
    "stalled",
    "quota_blocked",
    "rate_limited",
    "blocked",
    "error",
    "stuck",
    "failed_quota",
}

LIVE_WORKER_STATES = {"working", "running", "active"}
OPEN_ITEM_STATUSES = {"in_progress", "waiting", "needs_you"}
CLOSED_ITEM_STATUSES = {"done", "canceled", "cancelled", "closed"}
ABANDONED_WORKSPACE_STATUSES = {"merged", "done", "closed", "completed", "abandoned"}

REVIEW_DISPATCH_RE = re.compile(
    r"(\b(re-?review|review|audit|code\s*review|design\s*review)\b|评审|复审|终审|审查|hydrogen)",
    re.IGNORECASE,
)
ITEM_REF_RE = re.compile(r"(?:item[\s\-_#]*|(?<![A-Za-z0-9/])#)(\d+)", re.IGNORECASE)
PR_REF_RE = re.compile(r"\bpr[\s\-_#]*(\d+)\b", re.IGNORECASE)


class SupervisorConfigError(ValueError):
    """Raised when CLI input or a 00-NORTH-STAR.md anchor is invalid."""


@dataclass
class CommandResult:
    ok: bool
    returncode: int
    stdout: str
    stderr: str
    error: Optional[str] = None


CommandRunner = Callable[[Sequence[str], float, Optional[str]], CommandResult]


def default_command_runner(
    argv: Sequence[str],
    timeout: float = 15.0,
    cwd: Optional[str] = None,
) -> CommandResult:
    try:
        proc = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            check=False,
        )
        return CommandResult(
            ok=proc.returncode == 0,
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            error=None if proc.returncode == 0 else (proc.stderr.strip() or f"exit {proc.returncode}"),
        )
    except FileNotFoundError:
        return CommandResult(False, 127, "", "", f"command not found: {argv[0]}")
    except subprocess.TimeoutExpired:
        return CommandResult(False, 124, "", "", f"timeout after {timeout}s: {' '.join(argv[:3])}")
    except OSError as exc:
        return CommandResult(False, 1, "", "", f"os error: {exc}")


# ---------------------------------------------------------------------------
# Minimal zero-dependency YAML frontmatter parser
# ---------------------------------------------------------------------------


def _strip_inline_comment(raw: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(raw):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or raw[idx - 1].isspace():
                return raw[:idx].rstrip()
    return raw.rstrip()


def _split_top_level(text: str, sep: str = ",") -> List[str]:
    parts: List[str] = []
    buf: List[str] = []
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\" and in_double:
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
                buf.append(ch)
            elif ch in "]}":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == sep and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _parse_yaml_scalar(raw: str) -> Any:
    val = _strip_inline_comment(raw).strip()
    if not val or val in ("null", "Null", "NULL", "~"):
        return None
    if val in ("true", "True", "TRUE"):
        return True
    if val in ("false", "False", "FALSE"):
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        quote = val[0]
        inner = val[1:-1]
        if quote == '"':
            try:
                return json.loads(val)
            except json.JSONDecodeError:
                return inner
        return inner.replace("''", "'")
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_top_level(inner)]
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: Dict[str, Any] = {}
        for item in _split_top_level(inner):
            if ":" not in item:
                raise SupervisorConfigError(f"invalid inline mapping entry: {item!r}")
            k, v = item.split(":", 1)
            out[str(_parse_yaml_scalar(k.strip()))] = _parse_yaml_scalar(v.strip())
        return out
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if re.fullmatch(r"-?\d+\.\d+", val):
        return float(val)
    return val


def _split_key_value(line: str) -> Optional[Tuple[str, str]]:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(line) or line[idx + 1].isspace():
                return line[:idx].strip(), line[idx + 1 :].strip()
    return None


def _parse_yaml_block(lines: List[Tuple[int, str]], start: int, base_indent: int) -> Tuple[Any, int]:
    if start >= len(lines):
        return None, start
    indent, content = lines[start]
    if indent < base_indent:
        return None, start

    if content.startswith("- ") or content == "-":
        items: List[Any] = []
        idx = start
        while idx < len(lines):
            cur_indent, cur_text = lines[idx]
            if cur_indent < base_indent:
                break
            if cur_indent != base_indent or not (cur_text.startswith("- ") or cur_text == "-"):
                break
            rest = cur_text[1:].strip()
            idx += 1
            if not rest:
                if idx < len(lines) and lines[idx][0] > cur_indent:
                    child, idx = _parse_yaml_block(lines, idx, lines[idx][0])
                    items.append(child)
                else:
                    items.append(None)
                continue
            kv = _split_key_value(rest)
            if kv is not None and not (rest.startswith('"') or rest.startswith("'") or rest.startswith("{")):
                key, raw_val = kv
                entry: Dict[str, Any] = {}
                if raw_val:
                    entry[key] = _parse_yaml_scalar(raw_val)
                elif idx < len(lines) and lines[idx][0] > cur_indent + 1:
                    child, idx = _parse_yaml_block(lines, idx, lines[idx][0])
                    entry[key] = child
                else:
                    entry[key] = None
                while idx < len(lines) and lines[idx][0] > cur_indent:
                    sub_indent = lines[idx][0]
                    sub_kv = _split_key_value(lines[idx][1])
                    if sub_kv is None:
                        break
                    sk, sv = sub_kv
                    idx += 1
                    if sv:
                        entry[sk] = _parse_yaml_scalar(sv)
                    elif idx < len(lines) and lines[idx][0] > sub_indent:
                        sub_child, idx = _parse_yaml_block(lines, idx, lines[idx][0])
                        entry[sk] = sub_child
                    else:
                        entry[sk] = None
                items.append(entry)
            else:
                items.append(_parse_yaml_scalar(rest))
        return items, idx

    mapping: Dict[str, Any] = {}
    idx = start
    while idx < len(lines):
        cur_indent, cur_text = lines[idx]
        if cur_indent < base_indent:
            break
        if cur_indent > base_indent:
            raise SupervisorConfigError(f"unexpected indentation in YAML frontmatter near: {cur_text!r}")
        kv = _split_key_value(cur_text)
        if kv is None:
            raise SupervisorConfigError(f"invalid YAML frontmatter line: {cur_text!r}")
        key, raw_val = kv
        key = str(_parse_yaml_scalar(key))
        idx += 1
        if raw_val:
            mapping[key] = _parse_yaml_scalar(raw_val)
        elif idx < len(lines) and lines[idx][0] > cur_indent:
            child, idx = _parse_yaml_block(lines, idx, lines[idx][0])
            mapping[key] = child
        else:
            mapping[key] = None
    return mapping, idx


def parse_frontmatter(markdown_text: str, source_label: str = "<memory>") -> Dict[str, Any]:
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SupervisorConfigError(f"{source_label}: missing leading YAML frontmatter '---'")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise SupervisorConfigError(f"{source_label}: unterminated YAML frontmatter (missing closing '---')")

    cleaned: List[Tuple[int, str]] = []
    for raw_line in lines[1:end_idx]:
        stripped_comment = _strip_inline_comment(raw_line)
        if not stripped_comment.strip():
            continue
        indent = len(stripped_comment) - len(stripped_comment.lstrip(" "))
        cleaned.append((indent, stripped_comment.strip()))

    if not cleaned:
        raise SupervisorConfigError(f"{source_label}: empty YAML frontmatter")

    parsed, _ = _parse_yaml_block(cleaned, 0, cleaned[0][0])
    if not isinstance(parsed, dict):
        raise SupervisorConfigError(f"{source_label}: YAML frontmatter must be a mapping")
    return parsed


def load_north_star(path: Path) -> Dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SupervisorConfigError(f"cannot read North-Star file {path}: {exc}") from exc

    fm = parse_frontmatter(text, str(path))
    project = fm.get("project")
    if not project or not isinstance(project, str):
        raise SupervisorConfigError(f"{path}: frontmatter missing required string 'project'")

    bot = fm.get("bot")
    repo = fm.get("repo")
    if not bot and not repo:
        raise SupervisorConfigError(f"{path}: frontmatter must set at least one of 'bot' or 'repo'")

    raw_thresholds = fm.get("thresholds") or {}
    if not isinstance(raw_thresholds, dict):
        raise SupervisorConfigError(f"{path}: 'thresholds' must be a mapping")
    thresholds = dict(DEFAULT_THRESHOLDS)
    for key, value in raw_thresholds.items():
        if value is not None:
            thresholds[key] = value

    raw_p0 = fm.get("p0_items") or []
    if not isinstance(raw_p0, list):
        raise SupervisorConfigError(f"{path}: 'p0_items' must be a list")
    p0_items: List[int] = []
    for entry in raw_p0:
        try:
            p0_items.append(int(entry))
        except (TypeError, ValueError) as exc:
            raise SupervisorConfigError(f"{path}: invalid p0_items entry {entry!r}") from exc

    raw_frozen = fm.get("frozen_streams") or []
    if not isinstance(raw_frozen, list):
        raise SupervisorConfigError(f"{path}: 'frozen_streams' must be a list")
    frozen_streams = [str(x).strip() for x in raw_frozen if str(x).strip()]

    raw_envs = fm.get("environments") or []
    if not isinstance(raw_envs, list):
        raise SupervisorConfigError(f"{path}: 'environments' must be a list")
    environments = [str(x).strip() for x in raw_envs if str(x).strip()]

    raw_guards = fm.get("composition_root_guards") or []
    if not isinstance(raw_guards, list):
        raise SupervisorConfigError(f"{path}: 'composition_root_guards' must be a list")

    return {
        "path": str(path),
        "id": fm.get("id") or f"NS-{re.sub(r'[^a-z0-9]+', '-', project.lower()).strip('-')}",
        "project": project,
        "bot": str(bot) if bot else None,
        "repo": str(repo) if repo else None,
        "main_branch": str(fm.get("main_branch") or "main"),
        "updated_at": str(fm.get("updated_at") or ""),
        "p0_items": p0_items,
        "frozen_streams": frozen_streams,
        "thresholds": thresholds,
        "local_repo_path": str(fm["local_repo_path"]) if fm.get("local_repo_path") else None,
        "environments": environments,
        "composition_root_guards": raw_guards,
    }


# ---------------------------------------------------------------------------
# Timestamp and text helpers
# ---------------------------------------------------------------------------


def parse_timestamp(value: Any) -> Optional[dt.datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        if num > 1e11:
            num /= 1000.0
        try:
            return dt.datetime.fromtimestamp(num, tz=dt.timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if re.fullmatch(r"\d+(\.\d+)?", text):
            return parse_timestamp(float(text))
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = dt.datetime.fromisoformat(text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=dt.timezone.utc)
            return parsed.astimezone(dt.timezone.utc)
        except ValueError:
            return None
    return None


def hours_since(ts: Optional[dt.datetime], now: dt.datetime) -> Optional[float]:
    if ts is None:
        return None
    return max(0.0, (now - ts).total_seconds() / 3600.0)


def normalize_branch(branch: Optional[str]) -> str:
    if not branch:
        return ""
    text = str(branch).strip()
    if text.startswith("refs/heads/"):
        return text[len("refs/heads/") :]
    return text


def extract_item_numbers(text: Optional[str]) -> Set[int]:
    if not text:
        return set()
    return {int(m.group(1)) for m in ITEM_REF_RE.finditer(text)}


def extract_pr_numbers(text: Optional[str]) -> Set[int]:
    if not text:
        return set()
    return {int(m.group(1)) for m in PR_REF_RE.finditer(text)}


def _unwrap_orca_json(raw: str) -> Tuple[Optional[Any], Optional[str]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON: {exc}"
    if isinstance(data, dict):
        if data.get("ok") is False:
            err = data.get("error")
            if isinstance(err, dict):
                return None, str(err.get("message") or err.get("code") or "orca returned ok=false")
            return None, str(err or "orca returned ok=false")
        if "result" in data:
            return data["result"], None
    return data, None


def _matches_repo_worktree(wt: Dict[str, Any], repo: Optional[str]) -> bool:
    if not repo:
        return True
    repo_lower = repo.strip().lower()
    repo_name = repo_lower.split("/")[-1]
    project_id = str(wt.get("projectId") or "").strip().lower()
    if project_id.startswith("github:"):
        return project_id == f"github:{repo_lower}"
    if project_id:
        parts = [p for p in re.split(r"[:/]", project_id) if p]
        if parts and parts[-1] == repo_name:
            return True
    path = str(wt.get("path") or "").strip().lower()
    if path:
        segments = [seg for seg in re.split(r"[/\\]", path) if seg]
        if repo_name in segments:
            return True
    return False


# ---------------------------------------------------------------------------
# Read-only data collectors (resilient: failures become UNKNOWN, never crash)
# ---------------------------------------------------------------------------


def _extract_linked_item_number(wt: Dict[str, Any]) -> Optional[int]:
    for li in wt.get("linkedItems") or []:
        if isinstance(li, dict) and isinstance(li.get("number"), int):
            return li["number"]
    return None


def _collect_work_from_worktree_ps(
    bot: str,
    repo: Optional[str],
    target_envs: Sequence[str],
    include_remote_hosts: bool,
    runner: CommandRunner,
    timeout: float,
) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, Any]]:
    """Fallback cross-bot worker view via `orca worktree ps` (excludes botHome)."""
    raw_rows: List[Dict[str, Any]] = []
    ps_res = runner(["orca", "worktree", "ps", "--since", "7d", "--json"], timeout, None)
    if not ps_res.ok:
        return None, {"status": "UNKNOWN", "detail": ps_res.error or f"exit {ps_res.returncode}"}

    payload, err = _unwrap_orca_json(ps_res.stdout)
    if err is not None or not isinstance(payload, dict):
        return None, {"status": "UNKNOWN", "detail": err or "unexpected worktree ps shape"}
    for row in payload.get("worktrees") or []:
        if isinstance(row, dict):
            raw_rows.append(row)

    if include_remote_hosts and target_envs:
        remote_timeout = min(timeout, 8.0)
        for env_name in target_envs:
            r_res = runner(
                ["orca", "worktree", "ps", "--environment", env_name, "--since", "7d", "--json"],
                remote_timeout,
                None,
            )
            if not r_res.ok:
                continue
            r_payload, r_err = _unwrap_orca_json(r_res.stdout)
            if r_err is None and isinstance(r_payload, dict):
                for row in r_payload.get("worktrees") or []:
                    if isinstance(row, dict):
                        row.setdefault("_environment", env_name)
                        raw_rows.append(row)

    seen: Set[Tuple[str, str]] = set()
    workers: List[Dict[str, Any]] = []
    for row in raw_rows:
        if row.get("botHome"):
            continue
        row_bot = str(row.get("bot") or "")
        matches_bot = bool(bot and row_bot == bot)
        matches_repo = bool(repo and _matches_repo_worktree(row, repo))
        if not (matches_bot or (not row_bot and matches_repo)):
            continue
        host_label = str(row.get("_environment") or row.get("hostId") or "local")
        wt_key = (host_label, str(row.get("worktreeId") or row.get("path") or ""))
        if wt_key in seen:
            continue
        seen.add(wt_key)

        linked_item = _extract_linked_item_number(row)
        agents = [a for a in (row.get("agents") or []) if isinstance(a, dict)]
        for ag in agents:
            ag_state = str(ag.get("state") or "").lower()
            if ag_state not in LIVE_WORKER_STATES:
                continue
            workers.append({
                "dispatchId": str(ag.get("orcaSessionId") or row.get("worktreeInstanceId") or ""),
                "title": str(ag.get("taskTitle") or ag.get("displayName") or row.get("displayName") or ""),
                "state": ag_state,
                "server": host_label,
                "workspace": str(row.get("path") or ""),
                "startedAt": ag.get("stateStartedAt") or ag.get("updatedAt") or row.get("lastActivityAt"),
                "item": linked_item,
            })

    return workers, {"status": "OK", "detail": f"{len(workers)} live workers via worktree ps fallback"}


def _collect_orca_items_paginated(
    bot: str,
    extra_args: Sequence[str],
    runner: CommandRunner,
    timeout: float,
    max_pages: int = 5,
) -> Tuple[Optional[List[Dict[str, Any]]], Dict[str, int], Dict[str, Any]]:
    collected: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    cursor: Optional[str] = None
    pages = 0
    while pages < max_pages:
        argv = ["orca", "bot", "item", "list", "--bot", bot, "--limit", "100", "--json", *extra_args]
        if cursor:
            argv.extend(["--cursor", cursor])
        res = runner(argv, timeout, None)
        if not res.ok:
            if pages == 0:
                return None, {}, {"status": "UNKNOWN", "detail": res.error or f"exit {res.returncode}"}
            return collected, counts, {"status": "OK", "detail": f"partial ({pages} pages); {res.error}"}
        payload, err = _unwrap_orca_json(res.stdout)
        if err is not None:
            if pages == 0:
                return None, {}, {"status": "UNKNOWN", "detail": err}
            break
        if isinstance(payload, list):
            collected.extend(x for x in payload if isinstance(x, dict))
            break
        if not isinstance(payload, dict):
            return None, {}, {"status": "UNKNOWN", "detail": "unexpected item list shape"}
        page_items = payload.get("items") or []
        collected.extend(x for x in page_items if isinstance(x, dict))
        if isinstance(payload.get("counts"), dict):
            counts = {str(k): int(v) for k, v in payload["counts"].items() if isinstance(v, (int, float))}
        cursor = payload.get("nextCursor")
        pages += 1
        if not cursor or not page_items:
            break
    return collected, counts, {"status": "OK", "detail": f"{len(collected)} items ({pages} page(s))"}


def collect_project_snapshot(
    anchor: Dict[str, Any],
    runner: CommandRunner = default_command_runner,
    timeout: float = 15.0,
    include_remote_hosts: bool = True,
    repo_path_override: Optional[str] = None,
) -> Dict[str, Any]:
    sources: Dict[str, Dict[str, Any]] = {}
    snapshot: Dict[str, Any] = {
        "open_items": None,
        "closed_items": None,
        "item_counts": {},
        "work": None,
        "worktrees": None,
        "open_prs": None,
        "merged_prs": None,
        "composition_root_checks": [],
        "data_sources": sources,
    }

    bot = anchor.get("bot")
    repo = anchor.get("repo")

    # 1. Orca open & closed items
    if bot:
        open_items, counts, open_status = _collect_orca_items_paginated(bot, [], runner, timeout)
        snapshot["open_items"] = open_items
        snapshot["item_counts"] = counts
        sources["orca_open_items"] = open_status

        closed_items, _, closed_status = _collect_orca_items_paginated(
            bot, ["--status", "done,canceled"], runner, timeout, max_pages=2
        )
        if closed_items is None:
            closed_items, _, closed_status = _collect_orca_items_paginated(
                bot, ["--status", "done"], runner, timeout, max_pages=2
            )
        snapshot["closed_items"] = closed_items
        sources["orca_closed_items"] = closed_status

        # 2. Orca work list
        work_res = runner(["orca", "bot", "work", "list", "--bot", bot, "--json"], timeout, None)
        if not work_res.ok:
            sources["orca_work"] = {"status": "UNKNOWN", "detail": work_res.error or f"exit {work_res.returncode}"}
        else:
            payload, err = _unwrap_orca_json(work_res.stdout)
            if err is not None:
                sources["orca_work"] = {"status": "UNKNOWN", "detail": err}
            elif isinstance(payload, dict):
                items = payload.get("items")
                if items is None:
                    items = payload.get("work") or []
                snapshot["work"] = [x for x in items if isinstance(x, dict)]
                sources["orca_work"] = {"status": "OK", "detail": f"{len(snapshot['work'])} workers"}
            elif isinstance(payload, list):
                snapshot["work"] = [x for x in payload if isinstance(x, dict)]
                sources["orca_work"] = {"status": "OK", "detail": f"{len(snapshot['work'])} workers"}
            else:
                sources["orca_work"] = {"status": "UNKNOWN", "detail": "unexpected work list shape"}
    else:
        sources["orca_open_items"] = {"status": "SKIPPED", "detail": "no bot configured"}
        sources["orca_closed_items"] = {"status": "SKIPPED", "detail": "no bot configured"}
        sources["orca_work"] = {"status": "SKIPPED", "detail": "no bot configured"}

    # 3. Orca worktrees (local + optional remote environments)
    wt_res = runner(["orca", "worktree", "list", "--limit", "200", "--json"], timeout, None)
    if not wt_res.ok:
        sources["orca_worktrees"] = {"status": "UNKNOWN", "detail": wt_res.error or f"exit {wt_res.returncode}"}
    else:
        payload, err = _unwrap_orca_json(wt_res.stdout)
        if err is not None or not isinstance(payload, dict):
            sources["orca_worktrees"] = {"status": "UNKNOWN", "detail": err or "unexpected worktree list shape"}
        else:
            all_wts: List[Dict[str, Any]] = [
                x for x in (payload.get("worktrees") or []) if isinstance(x, dict)
            ]
            discovered_envs: List[str] = []
            host_scope = payload.get("hostScope")
            if isinstance(host_scope, dict):
                for entry in host_scope.get("omittedHostSelectors") or []:
                    if isinstance(entry, dict):
                        sel = str(entry.get("selector") or "").strip()
                        m = re.match(r"--environment\s+(.+)", sel)
                        if m:
                            discovered_envs.append(m.group(1).strip())

            configured_envs = [e for e in (anchor.get("environments") or []) if e.lower() != "local"]
            target_envs = configured_envs if configured_envs else discovered_envs
            remote_notes: Dict[str, str] = {}

            if include_remote_hosts and target_envs:
                remote_timeout = min(timeout, 8.0)
                for env_name in target_envs:
                    r_res = runner(
                        ["orca", "worktree", "list", "--environment", env_name, "--limit", "200", "--json"],
                        remote_timeout,
                        None,
                    )
                    if not r_res.ok:
                        remote_notes[env_name] = f"UNKNOWN ({r_res.error or r_res.returncode})"
                        continue
                    r_payload, r_err = _unwrap_orca_json(r_res.stdout)
                    if r_err is not None or not isinstance(r_payload, dict):
                        remote_notes[env_name] = f"UNKNOWN ({r_err or 'bad payload'})"
                        continue
                    r_wts = [x for x in (r_payload.get("worktrees") or []) if isinstance(x, dict)]
                    for rw in r_wts:
                        rw.setdefault("_environment", env_name)
                    all_wts.extend(r_wts)
                    remote_notes[env_name] = f"OK ({len(r_wts)})"

            # Deduplicate and filter to this project
            seen_keys: Set[Tuple[str, str]] = set()
            filtered_wts: List[Dict[str, Any]] = []
            for wt in all_wts:
                if not _matches_repo_worktree(wt, repo):
                    continue
                host_label = str(wt.get("_environment") or wt.get("hostId") or "local")
                key = (host_label, str(wt.get("path") or wt.get("id") or ""))
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                filtered_wts.append(wt)

            snapshot["worktrees"] = filtered_wts
            wt_status: Dict[str, Any] = {"status": "OK", "detail": f"{len(filtered_wts)} project worktrees"}
            if remote_notes:
                wt_status["remote_hosts"] = remote_notes
            sources["orca_worktrees"] = wt_status

            # Cross-bot fallback when `orca bot work list --bot <other-bot>` is rejected by Orca
            if bot and snapshot["work"] is None:
                ps_workers, ps_status = _collect_work_from_worktree_ps(
                    bot, repo, target_envs, include_remote_hosts, runner, timeout
                )
                if ps_workers is not None:
                    snapshot["work"] = ps_workers
                    sources["orca_work"] = ps_status

    # 4. GitHub PRs (open + merged)
    if repo:
        open_fields = "number,title,isDraft,reviewDecision,createdAt,updatedAt,headRefName,url,reviews"
        gh_open = runner(
            ["gh", "pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", open_fields],
            timeout,
            None,
        )
        if not gh_open.ok and "Unknown JSON field" in (gh_open.stderr or gh_open.error or ""):
            fallback_fields = "number,title,isDraft,reviewDecision,createdAt,updatedAt,headRefName,url"
            gh_open = runner(
                ["gh", "pr", "list", "--repo", repo, "--state", "open", "--limit", "100", "--json", fallback_fields],
                timeout,
                None,
            )
        if not gh_open.ok:
            sources["gh_open_prs"] = {"status": "UNKNOWN", "detail": gh_open.error or f"exit {gh_open.returncode}"}
        else:
            try:
                parsed = json.loads(gh_open.stdout or "[]")
                if isinstance(parsed, list):
                    snapshot["open_prs"] = [x for x in parsed if isinstance(x, dict)]
                    sources["gh_open_prs"] = {"status": "OK", "detail": f"{len(snapshot['open_prs'])} open PRs"}
                else:
                    sources["gh_open_prs"] = {"status": "UNKNOWN", "detail": "unexpected gh open PR payload"}
            except json.JSONDecodeError as exc:
                sources["gh_open_prs"] = {"status": "UNKNOWN", "detail": f"invalid JSON: {exc}"}

        merged_fields = "number,title,mergedAt,headRefName,url"
        gh_merged = runner(
            ["gh", "pr", "list", "--repo", repo, "--state", "merged", "--limit", "30", "--json", merged_fields],
            timeout,
            None,
        )
        if not gh_merged.ok:
            sources["gh_merged_prs"] = {"status": "UNKNOWN", "detail": gh_merged.error or f"exit {gh_merged.returncode}"}
        else:
            try:
                parsed = json.loads(gh_merged.stdout or "[]")
                if isinstance(parsed, list):
                    snapshot["merged_prs"] = [x for x in parsed if isinstance(x, dict)]
                    sources["gh_merged_prs"] = {"status": "OK", "detail": f"{len(snapshot['merged_prs'])} merged PRs"}
                else:
                    sources["gh_merged_prs"] = {"status": "UNKNOWN", "detail": "unexpected gh merged PR payload"}
            except json.JSONDecodeError as exc:
                sources["gh_merged_prs"] = {"status": "UNKNOWN", "detail": f"invalid JSON: {exc}"}
    else:
        sources["gh_open_prs"] = {"status": "SKIPPED", "detail": "no repo configured"}
        sources["gh_merged_prs"] = {"status": "SKIPPED", "detail": "no repo configured"}

    # 5. Optional composition-root bloat guards
    guards = anchor.get("composition_root_guards") or []
    local_repo = repo_path_override or anchor.get("local_repo_path")
    if guards:
        if not local_repo or not Path(local_repo).exists():
            sources["composition_root_guards"] = {
                "status": "UNKNOWN",
                "detail": f"local_repo_path unavailable: {local_repo!r}",
            }
        else:
            checks: List[Dict[str, Any]] = []
            any_ok = False
            for guard in guards:
                if not isinstance(guard, dict) or not guard.get("path") or not guard.get("pattern"):
                    continue
                g_path = str(guard["path"])
                g_pattern = str(guard["pattern"])
                base_ref = str(guard.get("base_ref") or f"origin/{anchor['main_branch']}")
                max_added = int(guard.get("max_added_matches", 0))
                diff_res = runner(
                    ["git", "-C", str(local_repo), "diff", "--unified=0", f"{base_ref}...HEAD", "--", g_path],
                    timeout,
                    None,
                )
                if not diff_res.ok:
                    diff_res = runner(
                        ["git", "-C", str(local_repo), "diff", "--unified=0", base_ref, "--", g_path],
                        timeout,
                        None,
                    )
                if not diff_res.ok:
                    checks.append({
                        "path": g_path,
                        "base_ref": base_ref,
                        "pattern": g_pattern,
                        "max_added_matches": max_added,
                        "status": "UNKNOWN",
                        "detail": diff_res.error,
                    })
                    continue
                any_ok = True
                try:
                    regex = re.compile(g_pattern)
                except re.error as exc:
                    checks.append({
                        "path": g_path,
                        "base_ref": base_ref,
                        "pattern": g_pattern,
                        "max_added_matches": max_added,
                        "status": "UNKNOWN",
                        "detail": f"invalid regex: {exc}",
                    })
                    continue
                matched_lines: List[str] = []
                for line in diff_res.stdout.splitlines():
                    if line.startswith("+") and not line.startswith("+++"):
                        added = line[1:]
                        if regex.search(added):
                            matched_lines.append(added.strip())
                checks.append({
                    "path": g_path,
                    "base_ref": base_ref,
                    "pattern": g_pattern,
                    "max_added_matches": max_added,
                    "added_matches": len(matched_lines),
                    "samples": matched_lines[:5],
                    "status": "OK",
                })
            snapshot["composition_root_checks"] = checks
            sources["composition_root_guards"] = {
                "status": "OK" if any_ok else "UNKNOWN",
                "detail": f"{len(checks)} guard(s) checked",
            }
    else:
        sources["composition_root_guards"] = {"status": "SKIPPED", "detail": "not configured"}

    return snapshot


# ---------------------------------------------------------------------------
# Pure anomaly evaluator
# ---------------------------------------------------------------------------


def _pr_approval_info(pr: Dict[str, Any], orca_approved_prs: Set[int]) -> Tuple[bool, Optional[dt.datetime]]:
    """Return (is_approved, approved_timestamp) for an open non-draft PR."""
    decision = str(pr.get("reviewDecision") or "").upper()
    reviews = pr.get("reviews")
    latest_approved_ts: Optional[dt.datetime] = None
    changes_requested_active = False

    if isinstance(reviews, list) and reviews:
        by_author: Dict[str, Tuple[str, Optional[dt.datetime]]] = {}
        for rev in reviews:
            if not isinstance(rev, dict):
                continue
            state = str(rev.get("state") or "").upper()
            if state not in ("APPROVED", "CHANGES_REQUESTED"):
                continue
            author_obj = rev.get("author")
            if isinstance(author_obj, dict):
                author = str(author_obj.get("login") or author_obj.get("name") or "reviewer")
            else:
                author = str(author_obj or "reviewer")
            ts = parse_timestamp(rev.get("submittedAt") or rev.get("createdAt"))
            by_author[author] = (state, ts)
        for state, ts in by_author.values():
            if state == "CHANGES_REQUESTED":
                changes_requested_active = True
            elif state == "APPROVED":
                if ts is not None and (latest_approved_ts is None or ts > latest_approved_ts):
                    latest_approved_ts = ts
        if decision == "APPROVED":
            return True, latest_approved_ts or parse_timestamp(pr.get("updatedAt") or pr.get("createdAt"))
        if decision == "" and latest_approved_ts is not None and not changes_requested_active:
            return True, latest_approved_ts

    if decision == "APPROVED":
        return True, parse_timestamp(pr.get("updatedAt") or pr.get("createdAt"))

    pr_num = pr.get("number")
    if isinstance(pr_num, int) and pr_num in orca_approved_prs:
        return True, parse_timestamp(pr.get("updatedAt") or pr.get("createdAt"))

    return False, None


def _matches_frozen_stream(text: str, frozen_streams: Sequence[str]) -> Optional[str]:
    if not text or not frozen_streams:
        return None
    low = text.lower()
    item_nums = extract_item_numbers(text)
    for stream in frozen_streams:
        s_low = stream.lower().strip()
        if not s_low:
            continue
        if s_low in low:
            return stream
        # Match hyphenated token slug like "item306-overdefense-netns-shim-localization"
        stream_items = extract_item_numbers(s_low)
        if stream_items and (stream_items & item_nums):
            return stream
        tokens = [t for t in re.split(r"[^a-z0-9]+", s_low) if len(t) >= 5 and not t.startswith("item")]
        if len(tokens) >= 2 and sum(1 for t in tokens if t in low) >= 2:
            return stream
    return None


def evaluate_project(
    anchor: Dict[str, Any],
    snapshot: Dict[str, Any],
    now: Optional[dt.datetime] = None,
) -> Dict[str, Any]:
    now_dt = now or dt.datetime.now(tz=dt.timezone.utc)
    thresholds = dict(DEFAULT_THRESHOLDS)
    thresholds.update(anchor.get("thresholds") or {})

    anomalies: List[Dict[str, Any]] = []
    p0_set: Set[int] = {int(x) for x in (anchor.get("p0_items") or [])}
    frozen_streams: List[str] = list(anchor.get("frozen_streams") or [])

    open_items = snapshot.get("open_items")
    closed_items = snapshot.get("closed_items")
    work = snapshot.get("work")
    worktrees = snapshot.get("worktrees")
    open_prs = snapshot.get("open_prs")
    merged_prs = snapshot.get("merged_prs")
    comp_checks = snapshot.get("composition_root_checks") or []
    sources = snapshot.get("data_sources") or {}

    # Build lookup maps from Orca items
    open_item_by_num: Dict[int, Dict[str, Any]] = {}
    closed_item_nums: Set[int] = set()
    dispatch_to_item: Dict[str, int] = {}
    p0_pr_numbers: Set[int] = set()
    orca_approved_prs: Set[int] = set()
    orca_merged_pr_nums: Set[int] = set()
    orca_open_pr_links: Dict[int, Dict[str, Any]] = {}
    live_dispatches_by_item: Dict[int, List[str]] = {}

    if isinstance(open_items, list):
        for item in open_items:
            num = item.get("number")
            if isinstance(num, int):
                open_item_by_num[num] = item
            for link in item.get("links") or []:
                if not isinstance(link, dict):
                    continue
                kind = link.get("kind")
                if kind == "dispatch":
                    ref = str(link.get("ref") or "")
                    if ref and isinstance(num, int):
                        dispatch_to_item[ref] = num
                        if str(link.get("state") or "").lower() in LIVE_WORKER_STATES:
                            live_dispatches_by_item.setdefault(num, []).append(ref)
                elif kind == "pr":
                    pr_obj = link.get("pr")
                    if isinstance(pr_obj, dict) and isinstance(pr_obj.get("number"), int):
                        pr_num = int(pr_obj["number"])
                        if isinstance(num, int) and num in p0_set:
                            p0_pr_numbers.add(pr_num)
                        pr_state = str(pr_obj.get("state") or "").lower()
                        if pr_state == "merged":
                            orca_merged_pr_nums.add(pr_num)
                        elif pr_state == "open":
                            orca_open_pr_links[pr_num] = {
                                "pr": pr_obj,
                                "item_number": num,
                                "item_updated_at": item.get("updatedAt"),
                            }
                            if str(pr_obj.get("review") or "").lower() == "approved":
                                orca_approved_prs.add(pr_num)

    if isinstance(closed_items, list):
        for item in closed_items:
            num = item.get("number")
            status = str(item.get("status") or "").lower()
            if isinstance(num, int) and status in CLOSED_ITEM_STATUSES:
                closed_item_nums.add(num)
            for link in item.get("links") or []:
                if isinstance(link, dict) and link.get("kind") == "pr":
                    pr_obj = link.get("pr")
                    if isinstance(pr_obj, dict) and str(pr_obj.get("state") or "").lower() == "merged":
                        if isinstance(pr_obj.get("number"), int):
                            orca_merged_pr_nums.add(int(pr_obj["number"]))

    # ------------------------------------------------------------------
    # Trigger 1: approved_unmerged_pr
    # ------------------------------------------------------------------
    approved_unmerged_limit = float(thresholds["approved_unmerged_hours"])
    approved_unmerged_hits: List[Dict[str, Any]] = []
    if isinstance(open_prs, list):
        for pr in open_prs:
            if pr.get("isDraft"):
                continue
            is_approved, approved_ts = _pr_approval_info(pr, orca_approved_prs)
            if not is_approved:
                continue
            age_h = hours_since(approved_ts, now_dt)
            if age_h is not None and age_h > approved_unmerged_limit:
                approved_unmerged_hits.append({
                    "pr": pr.get("number"),
                    "title": pr.get("title"),
                    "branch": pr.get("headRefName"),
                    "url": pr.get("url"),
                    "hours_unmerged": round(age_h, 1),
                })
    elif orca_open_pr_links:
        # Best-effort fallback from Orca item PR links if gh was unavailable
        for pr_num, meta in orca_open_pr_links.items():
            pr_obj = meta["pr"]
            if str(pr_obj.get("review") or "").lower() != "approved":
                continue
            ts = parse_timestamp(pr_obj.get("checkedAt") or meta.get("item_updated_at"))
            age_h = hours_since(ts, now_dt)
            if age_h is not None and age_h > approved_unmerged_limit:
                approved_unmerged_hits.append({
                    "pr": pr_num,
                    "title": pr_obj.get("title"),
                    "url": pr_obj.get("url"),
                    "hours_unmerged": round(age_h, 1),
                    "source": "orca_item_link",
                })

    if approved_unmerged_hits:
        anomalies.append({
            "code": "approved_unmerged_pr",
            "severity": "high",
            "threshold": approved_unmerged_limit,
            "measured": max(h["hours_unmerged"] for h in approved_unmerged_hits),
            "summary": f"{len(approved_unmerged_hits)} approved non-draft PR(s) unmerged > {approved_unmerged_limit:g}h",
            "items": approved_unmerged_hits,
            "advice": "Merge approved PR(s) into main branch or explicitly mark draft/re-scope; do not leave passing work rotting.",
        })

    # ------------------------------------------------------------------
    # Trigger 2: runaway_item_churn (dispatches & review rounds)
    # ------------------------------------------------------------------
    max_dispatches = int(thresholds["max_dispatches_per_item"])
    max_reviews = int(thresholds["max_review_rounds"])
    churn_window_h = float(thresholds["churn_active_window_hours"])
    runaway_dispatch_hits: List[Dict[str, Any]] = []
    runaway_review_hits: List[Dict[str, Any]] = []
    dormant_high_churn_count = 0

    if isinstance(open_items, list):
        for item in open_items:
            status = str(item.get("status") or "").lower()
            if status not in OPEN_ITEM_STATUSES:
                continue
            links = item.get("links") or []
            dispatches = [l for l in links if isinstance(l, dict) and l.get("kind") == "dispatch"]
            total_dispatches = len(dispatches)
            total_review_dispatches = [
                d for d in dispatches if REVIEW_DISPATCH_RE.search(str(d.get("title") or ""))
            ]

            # Filter dispatches by active churn window when timestamps exist, so long-running
            # multi-slice epics or stale idle items don't alert permanently on lifetime totals.
            dispatch_pairs = [
                (d, parse_timestamp(d.get("startedAt") or d.get("settledAt"))) for d in dispatches
            ]
            has_timestamps = any(ts is not None for _, ts in dispatch_pairs)
            if has_timestamps:
                recent_dispatches = [
                    d
                    for d, ts in dispatch_pairs
                    if ts is not None and (hours_since(ts, now_dt) or 0.0) <= churn_window_h
                ]
            else:
                recent_dispatches = dispatches

            dispatch_count = len(recent_dispatches)
            review_dispatches = [
                d for d in recent_dispatches if REVIEW_DISPATCH_RE.search(str(d.get("title") or ""))
            ]
            review_rounds = len(review_dispatches)

            latest_dispatch_ts = max((ts for _, ts in dispatch_pairs if ts is not None), default=None)
            dispatch_age = hours_since(latest_dispatch_ts, now_dt)
            recent_activity = (not has_timestamps) or (
                dispatch_age is not None and dispatch_age <= churn_window_h
            )

            # Check decisive review rounds on linked open PRs only when item is actively churning
            pr_review_rounds = 0
            if isinstance(open_prs, list):
                linked_pr_nums = {
                    int(l["pr"]["number"])
                    for l in links
                    if isinstance(l, dict)
                    and l.get("kind") == "pr"
                    and isinstance(l.get("pr"), dict)
                    and isinstance(l["pr"].get("number"), int)
                }
                for pr in open_prs:
                    if pr.get("number") in linked_pr_nums and isinstance(pr.get("reviews"), list):
                        decisive = [
                            r
                            for r in pr["reviews"]
                            if isinstance(r, dict)
                            and str(r.get("state") or "").upper() in ("CHANGES_REQUESTED", "APPROVED")
                        ]
                        pr_review_rounds = max(pr_review_rounds, len(decisive))

            if status == "in_progress" and recent_activity:
                review_rounds = max(review_rounds, pr_review_rounds)

            lifetime_exceeds = (
                total_dispatches > max_dispatches
                or max(len(total_review_dispatches), pr_review_rounds) > max_reviews
            )
            # Items already paused in waiting/needs_you never wake Layer 1 --precheck; track as dormant.
            if status != "in_progress":
                if lifetime_exceeds:
                    dormant_high_churn_count += 1
                continue

            exceeds_dispatches = dispatch_count > max_dispatches
            exceeds_reviews = review_rounds > max_reviews
            if not (exceeds_dispatches or exceeds_reviews):
                if lifetime_exceeds:
                    dormant_high_churn_count += 1
                continue

            if exceeds_dispatches:
                runaway_dispatch_hits.append({
                    "item": item.get("number"),
                    "title": item.get("title"),
                    "status": status,
                    "dispatches": dispatch_count,
                    "total_dispatches": total_dispatches,
                })
            if exceeds_reviews:
                runaway_review_hits.append({
                    "item": item.get("number"),
                    "title": item.get("title"),
                    "status": status,
                    "review_rounds": review_rounds,
                })

    if runaway_dispatch_hits:
        anomalies.append({
            "code": "runaway_item_dispatches",
            "severity": "high",
            "threshold": max_dispatches,
            "measured": max(h["dispatches"] for h in runaway_dispatch_hits),
            "summary": f"{len(runaway_dispatch_hits)} open item(s) exceeded {max_dispatches} dispatches",
            "items": runaway_dispatch_hits,
            "advice": "Pause further dispatches on churning item(s), audit scope/boundaries against 00-NORTH-STAR.md, and split or freeze low-ROI tail.",
        })

    if runaway_review_hits:
        anomalies.append({
            "code": "runaway_review_rounds",
            "severity": "high",
            "threshold": max_reviews,
            "measured": max(h["review_rounds"] for h in runaway_review_hits),
            "summary": f"{len(runaway_review_hits)} open item(s) exceeded {max_reviews} review rounds",
            "items": runaway_review_hits,
            "advice": "Stop micro-review ping-pong; align acceptance criteria once or narrow the PR.",
        })

    # ------------------------------------------------------------------
    # Trigger 3: abandoned_worktrees
    # ------------------------------------------------------------------
    max_abandoned = int(thresholds["max_abandoned_worktrees"])
    abandoned_wts: List[Dict[str, Any]] = []
    merged_branches: Set[str] = set()
    merged_pr_nums: Set[int] = set(orca_merged_pr_nums)
    open_pr_branches: Set[str] = set()

    if isinstance(merged_prs, list):
        for pr in merged_prs:
            if isinstance(pr.get("number"), int):
                merged_pr_nums.add(int(pr["number"]))
            b = normalize_branch(pr.get("headRefName"))
            if b:
                merged_branches.add(b)
    if isinstance(open_prs, list):
        for pr in open_prs:
            b = normalize_branch(pr.get("headRefName"))
            if b:
                open_pr_branches.add(b)

    main_branch = normalize_branch(anchor.get("main_branch") or "main")
    if isinstance(worktrees, list):
        for wt in worktrees:
            if wt.get("isMainWorktree") or wt.get("isArchived"):
                continue
            branch = normalize_branch(wt.get("branch"))
            if branch and branch == main_branch:
                continue

            reasons: List[str] = []
            linked_pr = wt.get("linkedPR")
            if isinstance(linked_pr, dict):
                l_num = linked_pr.get("number")
                l_state = str(linked_pr.get("state") or "").lower()
                if l_state == "merged" or (isinstance(l_num, int) and l_num in merged_pr_nums):
                    reasons.append(f"linked PR #{l_num} already merged")
            elif isinstance(linked_pr, int) and linked_pr in merged_pr_nums:
                reasons.append(f"linked PR #{linked_pr} already merged")

            if branch and branch in merged_branches and branch not in open_pr_branches:
                reasons.append(f"branch {branch!r} already merged")

            linked_items = wt.get("linkedItems") or []
            linked_item_nums: Set[int] = set()
            for li in linked_items:
                if isinstance(li, dict) and isinstance(li.get("number"), int):
                    linked_item_nums.add(int(li["number"]))
                elif isinstance(li, int):
                    linked_item_nums.add(li)
            if linked_item_nums and linked_item_nums.issubset(closed_item_nums):
                reasons.append(f"linked item(s) {sorted(linked_item_nums)} already closed")

            if not reasons:
                name_hint = f"{branch} {wt.get('displayName') or ''} {Path(str(wt.get('path') or '')).name}"
                hinted_nums = extract_item_numbers(name_hint)
                closed_hints = hinted_nums & closed_item_nums
                open_hints = hinted_nums & set(open_item_by_num.keys())
                if closed_hints and not open_hints:
                    reasons.append(f"references closed item(s) {sorted(closed_hints)}")

            ws_status = str(wt.get("workspaceStatus") or "").lower()
            if ws_status in ABANDONED_WORKSPACE_STATUSES:
                reasons.append(f"workspaceStatus={ws_status}")

            if reasons:
                abandoned_wts.append({
                    "host": wt.get("_environment") or wt.get("hostId") or "local",
                    "path": wt.get("path"),
                    "branch": branch or wt.get("displayName"),
                    "reasons": reasons,
                })

    if len(abandoned_wts) > max_abandoned:
        anomalies.append({
            "code": "abandoned_worktrees",
            "severity": "medium",
            "threshold": max_abandoned,
            "measured": len(abandoned_wts),
            "summary": f"{len(abandoned_wts)} abandoned worktree(s) from closed items / merged PRs (limit {max_abandoned})",
            "items": abandoned_wts[:15],
            "advice": "Verify clean/unpushed state and remove merged/done worktrees via `orca worktree rm` (never --force blindly).",
        })

    # ------------------------------------------------------------------
    # Trigger 4: zero_deliverable_hours, sidequest_worker_ratio, frozen_stream_violation
    # ------------------------------------------------------------------
    live_workers: List[Dict[str, Any]] = []
    recent_workers_count = 0
    zero_deliv_limit = float(thresholds["zero_deliverable_hours"])

    if isinstance(work, list):
        for w in work:
            state = str(w.get("state") or "").lower()
            if state in LIVE_WORKER_STATES:
                live_workers.append(w)
            started_ts = parse_timestamp(w.get("startedAt"))
            started_age = hours_since(started_ts, now_dt)
            if state in LIVE_WORKER_STATES or (started_age is not None and started_age <= zero_deliv_limit):
                recent_workers_count += 1

    # 4a. Zero deliverable hours while workers are active/recent
    deliverable_timestamps: List[dt.datetime] = []
    has_deliverable_source = isinstance(merged_prs, list) or isinstance(closed_items, list)
    if isinstance(merged_prs, list):
        for pr in merged_prs:
            ts = parse_timestamp(pr.get("mergedAt"))
            if ts is not None:
                deliverable_timestamps.append(ts)
    if isinstance(closed_items, list):
        for item in closed_items:
            status = str(item.get("status") or "").lower()
            num = item.get("number")
            if status == "done" and (not p0_set or (isinstance(num, int) and num in p0_set)):
                ts = parse_timestamp(item.get("closedAt") or item.get("updatedAt"))
                if ts is not None:
                    deliverable_timestamps.append(ts)

    latest_deliverable = max(deliverable_timestamps) if deliverable_timestamps else None
    hours_without_deliverable = hours_since(latest_deliverable, now_dt) if latest_deliverable else None

    if has_deliverable_source and recent_workers_count > 0:
        if latest_deliverable is None or (hours_without_deliverable is not None and hours_without_deliverable > zero_deliv_limit):
            anomalies.append({
                "code": "zero_deliverable_hours",
                "severity": "high",
                "threshold": zero_deliv_limit,
                "measured": round(hours_without_deliverable, 1) if hours_without_deliverable is not None else None,
                "summary": (
                    f"No merged PR or completed P0 deliverable in "
                    f"{f'{hours_without_deliverable:.1f}h' if hours_without_deliverable is not None else 'recent history'} "
                    f"(limit {zero_deliv_limit:g}h) while {recent_workers_count} worker(s) ran"
                ),
                "items": [
                    {
                        "recent_workers": recent_workers_count,
                        "live_workers": len(live_workers),
                        "last_deliverable_at": latest_deliverable.isoformat() if latest_deliverable else None,
                    }
                ],
                "advice": "Converge active workers onto a single mergeable P0 deliverable before starting new threads.",
            })

    # 4b. Side-quest worker ratio + frozen stream violation
    p0_live_workers: List[Dict[str, Any]] = []
    sidequest_live_workers: List[Dict[str, Any]] = []
    frozen_hits: List[Dict[str, Any]] = []

    for w in live_workers:
        disp_id = str(w.get("dispatchId") or "")
        title = str(w.get("title") or "")
        workspace = str(w.get("workspace") or "")
        linked_num = dispatch_to_item.get(disp_id)
        if linked_num is None and isinstance(w.get("item"), int):
            linked_num = w["item"]
        linked_item_title = ""
        if linked_num is not None and linked_num in open_item_by_num:
            linked_item_title = str(open_item_by_num[linked_num].get("title") or "")

        combined_text = f"{title} {workspace} {linked_item_title}"
        frozen_match = _matches_frozen_stream(combined_text, frozen_streams)
        if frozen_match:
            frozen_hits.append({
                "dispatchId": disp_id,
                "title": title,
                "server": w.get("server") or "local",
                "matched_frozen_stream": frozen_match,
            })

        is_p0 = False
        if p0_set:
            if linked_num is not None and linked_num in p0_set:
                is_p0 = True
            elif extract_item_numbers(combined_text) & p0_set:
                is_p0 = True
            elif extract_pr_numbers(combined_text) & p0_pr_numbers:
                is_p0 = True
            else:
                pr_field = w.get("pr")
                if isinstance(pr_field, dict) and pr_field.get("number") in p0_pr_numbers:
                    is_p0 = True
                elif isinstance(pr_field, str) and (extract_pr_numbers(pr_field) & p0_pr_numbers):
                    is_p0 = True
        else:
            is_p0 = True

        worker_summary = {
            "dispatchId": disp_id,
            "title": title,
            "server": w.get("server") or "local",
            "item": linked_num,
        }
        if is_p0:
            p0_live_workers.append(worker_summary)
        else:
            sidequest_live_workers.append(worker_summary)

    if frozen_hits:
        anomalies.append({
            "code": "frozen_stream_violation",
            "severity": "high",
            "threshold": 0,
            "measured": len(frozen_hits),
            "summary": f"{len(frozen_hits)} live worker(s) operating on explicitly frozen stream(s)",
            "items": frozen_hits,
            "advice": "Stop or re-scope frozen-stream work immediately; redirect compute to 00-NORTH-STAR.md P0 items.",
        })

    max_sidequest_ratio = float(thresholds["max_sidequest_worker_ratio"])
    min_workers_ratio = int(thresholds["min_live_workers_for_ratio"])
    sidequest_ratio = (len(sidequest_live_workers) / len(live_workers)) if live_workers else 0.0
    if p0_set and len(live_workers) >= min_workers_ratio and sidequest_ratio > max_sidequest_ratio:
        anomalies.append({
            "code": "sidequest_worker_ratio",
            "severity": "medium",
            "threshold": max_sidequest_ratio,
            "measured": round(sidequest_ratio, 2),
            "summary": (
                f"{len(sidequest_live_workers)}/{len(live_workers)} live workers ({sidequest_ratio:.0%}) "
                f"are off-P0 side-quests (limit {max_sidequest_ratio:.0%})"
            ),
            "items": sidequest_live_workers,
            "advice": "Move non-P0 work to Planned and keep mainline compute focused on P0 items.",
        })

    # ------------------------------------------------------------------
    # Trigger 5: stalled_or_quota_workers & needs_you_pileup
    # ------------------------------------------------------------------
    stalled_worker_limit = float(thresholds["stalled_worker_hours"])
    stalled_in_progress_limit = float(thresholds["stalled_in_progress_hours"])
    stalled_worker_hits: List[Dict[str, Any]] = []

    if isinstance(work, list):
        for w in work:
            state = str(w.get("state") or "").lower()
            started_ts = parse_timestamp(w.get("startedAt"))
            age_h = hours_since(started_ts, now_dt)
            if state in STALLED_WORKER_STATES:
                stalled_worker_hits.append({
                    "dispatchId": w.get("dispatchId"),
                    "title": w.get("title"),
                    "state": state,
                    "server": w.get("server") or "local",
                    "hours_running": round(age_h, 1) if age_h is not None else None,
                })
            elif state in LIVE_WORKER_STATES and age_h is not None and age_h > stalled_worker_limit:
                stalled_worker_hits.append({
                    "dispatchId": w.get("dispatchId"),
                    "title": w.get("title"),
                    "state": "long_running",
                    "server": w.get("server") or "local",
                    "hours_running": round(age_h, 1),
                })

    if stalled_worker_hits:
        anomalies.append({
            "code": "stalled_or_quota_workers",
            "severity": "high",
            "threshold": stalled_worker_limit,
            "measured": len(stalled_worker_hits),
            "summary": f"{len(stalled_worker_hits)} stalled, quota-blocked, or >{stalled_worker_limit:g}h running worker(s)",
            "items": stalled_worker_hits,
            "advice": "Inspect worker session, switch model/host if quota-blocked, or settle and recycle the dispatch.",
        })

    stalled_items: List[Dict[str, Any]] = []
    if isinstance(open_items, list):
        for item in open_items:
            if str(item.get("status") or "").lower() != "in_progress":
                continue
            num = item.get("number")
            has_live = bool(isinstance(num, int) and live_dispatches_by_item.get(num))
            if has_live:
                continue
            act_ts = parse_timestamp(item.get("lastActivityAt") or item.get("updatedAt"))
            age_h = hours_since(act_ts, now_dt)
            if age_h is not None and age_h > stalled_in_progress_limit:
                stalled_items.append({
                    "item": num,
                    "title": item.get("title"),
                    "hours_idle": round(age_h, 1),
                })

    if stalled_items:
        anomalies.append({
            "code": "stalled_in_progress_items",
            "severity": "medium",
            "threshold": stalled_in_progress_limit,
            "measured": max(i["hours_idle"] for i in stalled_items),
            "summary": f"{len(stalled_items)} in_progress item(s) idle > {stalled_in_progress_limit:g}h with 0 live workers",
            "items": stalled_items,
            "advice": "Either dispatch the next concrete slice or demote paused items to Planned.",
        })

    max_needs_you = int(thresholds["max_needs_you_pileup"])
    max_needs_you_age = float(thresholds["max_needs_you_age_hours"])
    needs_you_items: List[Dict[str, Any]] = []
    if isinstance(open_items, list):
        for item in open_items:
            if str(item.get("status") or "").lower() != "needs_you":
                continue
            ts = parse_timestamp(item.get("updatedAt") or item.get("lastActivityAt"))
            age_h = hours_since(ts, now_dt)
            needs_you_items.append({
                "item": item.get("number"),
                "title": item.get("title"),
                "hours_waiting": round(age_h, 1) if age_h is not None else None,
            })

    total_needs_you = max(
        len(needs_you_items),
        int((snapshot.get("item_counts") or {}).get("needs_you", 0)),
    )
    aged_needs_you = [
        i for i in needs_you_items if i["hours_waiting"] is not None and i["hours_waiting"] > max_needs_you_age
    ]
    if total_needs_you > max_needs_you or aged_needs_you:
        anomalies.append({
            "code": "needs_you_pileup",
            "severity": "medium",
            "threshold": {"max_count": max_needs_you, "max_age_hours": max_needs_you_age},
            "measured": {
                "count": total_needs_you,
                "aged_count": len(aged_needs_you),
            },
            "summary": (
                f"Needs-you pileup: {total_needs_you} open (limit {max_needs_you}), "
                f"{len(aged_needs_you)} waiting > {max_needs_you_age:g}h"
            ),
            "items": aged_needs_you or needs_you_items[:10],
            "advice": "Batch-triage Needs-you items; demote non-hard-stop questions to agent recommendations and keep owner inbox clean.",
        })

    # ------------------------------------------------------------------
    # Trigger 6: composition_root_bloat (optional)
    # ------------------------------------------------------------------
    bloat_hits = [
        c
        for c in comp_checks
        if isinstance(c, dict)
        and c.get("status") == "OK"
        and int(c.get("added_matches", 0)) > int(c.get("max_added_matches", 0))
    ]
    if bloat_hits:
        anomalies.append({
            "code": "composition_root_bloat",
            "severity": "medium",
            "threshold": [c.get("max_added_matches", 0) for c in bloat_hits],
            "measured": sum(int(c.get("added_matches", 0)) for c in bloat_hits),
            "summary": f"{len(bloat_hits)} frozen composition-root file(s) gained new handler/registration lines",
            "items": bloat_hits,
            "advice": "Extract new action handlers into declarative feature modules instead of expanding the frozen composition root.",
        })

    unknown_sources = [k for k, v in sources.items() if isinstance(v, dict) and v.get("status") == "UNKNOWN"]

    metrics = {
        "open_items_count": len(open_items) if isinstance(open_items, list) else None,
        "item_counts": snapshot.get("item_counts") or {},
        "live_workers_count": len(live_workers) if isinstance(work, list) else None,
        "p0_live_workers_count": len(p0_live_workers) if isinstance(work, list) else None,
        "sidequest_live_workers_count": len(sidequest_live_workers) if isinstance(work, list) else None,
        "sidequest_worker_ratio": round(sidequest_ratio, 2) if isinstance(work, list) and live_workers else 0.0,
        "open_prs_count": len(open_prs) if isinstance(open_prs, list) else None,
        "merged_prs_sample_count": len(merged_prs) if isinstance(merged_prs, list) else None,
        "hours_since_last_deliverable": (
            round(hours_without_deliverable, 1) if hours_without_deliverable is not None else None
        ),
        "project_worktrees_count": len(worktrees) if isinstance(worktrees, list) else None,
        "abandoned_worktrees_count": len(abandoned_wts) if isinstance(worktrees, list) else None,
        "needs_you_count": total_needs_you if isinstance(open_items, list) else None,
        "dormant_high_churn_items_count": dormant_high_churn_count if isinstance(open_items, list) else None,
    }

    return {
        "project": anchor["project"],
        "id": anchor["id"],
        "bot": anchor["bot"],
        "repo": anchor["repo"],
        "main_branch": anchor["main_branch"],
        "anchor_path": anchor["path"],
        "p0_items": anchor["p0_items"],
        "status": "ANOMALY" if anomalies else "HEALTHY",
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
        "metrics": metrics,
        "p0_live_workers": p0_live_workers,
        "sidequest_live_workers": sidequest_live_workers,
        "abandoned_worktrees_preview": abandoned_wts[:10],
        "data_sources": sources,
        "unknown_sources": unknown_sources,
    }


# ---------------------------------------------------------------------------
# Report rendering (Markdown & JSON)
# ---------------------------------------------------------------------------


def render_markdown(report: Dict[str, Any]) -> str:
    lines: List[str] = []
    verdict = "RED-LINE" if report["total_anomalies"] > 0 else "HEALTHY"
    lines.append(f"# Engineering Supervisor Report — {verdict}")
    lines.append("")
    lines.append(
        f"- **Generated at**: `{report['generated_at']}` | **Projects**: {len(report['projects'])} "
        f"| **Total Red-Line Triggers**: {report['total_anomalies']}"
    )
    lines.append("")

    for proj in report["projects"]:
        p_verdict = f"RED-LINE ({proj['anomaly_count']})" if proj["anomaly_count"] > 0 else "HEALTHY"
        lines.append(f"## {proj['project']} — {p_verdict}")
        lines.append("")
        lines.append(
            f"- **Bot**: `{proj['bot'] or '—'}` | **Repo**: `{proj['repo'] or '—'}` "
            f"(`{proj['main_branch']}`) | **P0 Items**: `{proj['p0_items']}`"
        )
        lines.append(f"- **Anchor**: `{proj['anchor_path']}`")
        lines.append("")

        m = proj["metrics"]
        lines.append("| Metric | Value |")
        lines.append("|---|---:|")
        lines.append(f"| Live workers (P0 / side-quest) | {m['live_workers_count']} ({m['p0_live_workers_count']} / {m['sidequest_live_workers_count']}, ratio {m['sidequest_worker_ratio']:.0%}) |")
        lines.append(f"| Open PRs / Merged PRs (recent) | {m['open_prs_count']} / {m['merged_prs_sample_count']} |")
        lines.append(f"| Hours since last deliverable | {m['hours_since_last_deliverable'] if m['hours_since_last_deliverable'] is not None else 'UNKNOWN'} |")
        lines.append(f"| Project worktrees (abandoned) | {m['project_worktrees_count']} ({m['abandoned_worktrees_count']}) |")
        lines.append(f"| Needs-you items | {m['needs_you_count']} |")
        lines.append("")

        if proj["anomalies"]:
            lines.append("### Triggered Red Lines")
            lines.append("")
            for an in proj["anomalies"]:
                lines.append(f"- **[{an['severity'].upper()}] `{an['code']}`**: {an['summary']}")
                lines.append(f"  - *Advice*: {an['advice']}")
                for detail in (an.get("items") or [])[:5]:
                    lines.append(f"  - `{json.dumps(detail, ensure_ascii=False)}`")
            lines.append("")
        else:
            lines.append("### Triggered Red Lines")
            lines.append("")
            lines.append("- None. All checked North-Star thresholds are within bounds.")
            lines.append("")

        src_parts = []
        for s_name, s_info in (proj.get("data_sources") or {}).items():
            st = s_info.get("status", "UNKNOWN") if isinstance(s_info, dict) else str(s_info)
            detail = s_info.get("detail", "") if isinstance(s_info, dict) else ""
            remote = s_info.get("remote_hosts") if isinstance(s_info, dict) else None
            extra = ""
            if isinstance(remote, dict) and remote:
                extra = "; hosts: " + ", ".join(f"{k}={v}" for k, v in remote.items())
            desc = f"{detail}{extra}".strip()
            src_parts.append(f"`{s_name}={st}` ({desc})" if desc else f"`{s_name}={st}`")
        lines.append("### Data Sources")
        lines.append("")
        lines.append("- " + "; ".join(src_parts))
        if proj["unknown_sources"]:
            lines.append(
                f"- **Note**: `UNKNOWN` sources ({', '.join(proj['unknown_sources'])}) were skipped rather than false-alarming."
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Discovery & CLI entrypoint
# ---------------------------------------------------------------------------


def discover_north_star_files(
    paths: Sequence[str],
    scan_dirs: Sequence[str],
    project_root: Optional[str] = None,
) -> List[Path]:
    found: List[Path] = []
    seen: Set[Path] = set()

    def add(p: Path) -> None:
        resolved = p.expanduser().resolve()
        if resolved not in seen:
            seen.add(resolved)
            found.append(resolved)

    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_dir():
            candidate = p / "00-NORTH-STAR.md"
            if candidate.is_file():
                add(candidate)
            else:
                raise SupervisorConfigError(f"directory {p} does not contain 00-NORTH-STAR.md")
        elif p.is_file():
            add(p)
        else:
            raise SupervisorConfigError(f"North-Star path not found: {raw}")

    for raw_dir in scan_dirs:
        d = Path(raw_dir).expanduser()
        if not d.is_dir():
            raise SupervisorConfigError(f"--scan-dir is not a directory: {raw_dir}")
        direct = d / "00-NORTH-STAR.md"
        if direct.is_file():
            add(direct)
        for child in sorted(d.iterdir()):
            if child.is_dir():
                sub = child / "00-NORTH-STAR.md"
                if sub.is_file():
                    add(sub)

    if not found and not paths and not scan_dirs:
        root = Path(project_root or os.getcwd()).expanduser().resolve()
        for rel in ("00-NORTH-STAR.md", "docs/00-NORTH-STAR.md"):
            cand = root / rel
            if cand.is_file():
                add(cand)
                break

    if not found:
        raise SupervisorConfigError(
            "no 00-NORTH-STAR.md files found; pass file path(s), --north-star <path>, or --scan-dir <projects-dir>"
        )
    return found


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".supervisor-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="precheck.py",
        description="Engineering Supervisor zero-token Orca --precheck & on-demand --analyze/--report CLI.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--precheck",
        action="store_true",
        help="Orca precheck mode (default): exit 0 on anomaly, exit 1 when healthy (0 LLM tokens).",
    )
    mode.add_argument(
        "--analyze",
        "--report",
        dest="analyze",
        action="store_true",
        help="Manual on-demand analysis mode: print full Markdown/JSON report and exit 0.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Path(s) to 00-NORTH-STAR.md files or project directories containing 00-NORTH-STAR.md.",
    )
    parser.add_argument(
        "--north-star",
        action="append",
        default=[],
        help="Explicit path to a 00-NORTH-STAR.md file (repeatable).",
    )
    parser.add_argument(
        "--scan-dir",
        action="append",
        default=[],
        help="Directory whose immediate children are scanned for 00-NORTH-STAR.md (repeatable).",
    )
    parser.add_argument(
        "--project-root",
        default=None,
        help="Fallback root directory to search for 00-NORTH-STAR.md when no paths are passed.",
    )
    parser.add_argument(
        "--repo-path",
        default=None,
        help="Override local_repo_path for optional composition_root_guards diff check.",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default=None,
        help="Output format (defaults to json in --precheck mode, markdown in --analyze/--report mode).",
    )
    parser.add_argument(
        "--json",
        dest="force_json",
        action="store_true",
        help="Shorthand for --format json.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path to write the rendered JSON/Markdown report atomically.",
    )
    parser.add_argument(
        "--fixture",
        default=None,
        help="Load a pre-recorded snapshot JSON file instead of running live orca/gh/git CLIs.",
    )
    parser.add_argument(
        "--no-remote-hosts",
        action="store_true",
        help="Skip querying remote paired Orca environments for worktree checks.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="Per-command timeout in seconds (default: 15).",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="Override current UTC timestamp (ISO-8601) for reproducible runs/tests.",
    )
    parser.add_argument(
        "--quiet-healthy",
        action="store_true",
        help="In --precheck mode, print nothing to stdout when exiting 1 (healthy).",
    )
    return parser


def run_cli(
    argv: Optional[Sequence[str]] = None,
    runner: CommandRunner = default_command_runner,
) -> Tuple[int, str, str]:
    parser = build_arg_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return (2 if code != 0 else 0), "", ""

    try:
        now_dt = parse_timestamp(args.now) if args.now else dt.datetime.now(tz=dt.timezone.utc)
        if args.now and now_dt is None:
            raise SupervisorConfigError(f"invalid --now timestamp: {args.now!r}")

        anchor_paths = discover_north_star_files(
            [*args.paths, *args.north_star],
            args.scan_dir,
            project_root=args.project_root,
        )
        anchors = [load_north_star(p) for p in anchor_paths]

        fixture_data: Optional[Dict[str, Any]] = None
        if args.fixture:
            try:
                fixture_data = json.loads(Path(args.fixture).expanduser().read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise SupervisorConfigError(f"cannot load --fixture {args.fixture}: {exc}") from exc

        evaluations: List[Dict[str, Any]] = []
        for anchor in anchors:
            if fixture_data is not None:
                if isinstance(fixture_data.get("projects"), dict):
                    snap = (
                        fixture_data["projects"].get(anchor["project"])
                        or fixture_data["projects"].get(anchor["id"])
                        or {}
                    )
                else:
                    snap = fixture_data
            else:
                snap = collect_project_snapshot(
                    anchor,
                    runner=runner,
                    timeout=args.timeout,
                    include_remote_hosts=not args.no_remote_hosts,
                    repo_path_override=args.repo_path,
                )
            evaluations.append(evaluate_project(anchor, snap, now=now_dt))

        total_anomalies = sum(p["anomaly_count"] for p in evaluations)
        mode_name = "analyze" if args.analyze else "precheck"
        report = {
            "schema_version": SCHEMA_VERSION,
            "mode": mode_name,
            "generated_at": now_dt.isoformat(),
            "status": "ANOMALY" if total_anomalies > 0 else "HEALTHY",
            "total_anomalies": total_anomalies,
            "projects": evaluations,
        }

        fmt = "json" if args.force_json else (args.format or ("markdown" if args.analyze else "json"))
        rendered = (
            json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if fmt == "json"
            else render_markdown(report)
        )

        if args.out:
            _write_atomic(Path(args.out).expanduser(), rendered)

        if args.analyze:
            return 0, rendered, ""

        # --precheck exit contract: 0 on anomaly (wake LLM), 1 on healthy (skip LLM, 0 tokens)
        if total_anomalies > 0:
            return 0, rendered, ""
        return 1, ("" if args.quiet_healthy else rendered), ""

    except SupervisorConfigError as exc:
        err_json = json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False) + "\n"
        return 2, "", err_json


def main(argv: Optional[Sequence[str]] = None) -> int:
    code, out, err = run_cli(argv)
    if out:
        sys.stdout.write(out)
    if err:
        sys.stderr.write(err)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
