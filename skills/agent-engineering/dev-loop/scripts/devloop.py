#!/usr/bin/env python3
"""dev-loop helper: resolve configuration, lay out the docs store, and keep feature,
decision and requirement records consistent.

Python 3.9+, standard library only. Exit codes: 0 ok, 1 a check failed (baseline check, store
check, a sync hook), 2 configuration or input error (JSON on stderr). Never contacts a service and never reads credentials. Remote
instruction sources (Notion, Google Docs, S3, URLs) are reported as `fetch_required`;
the agent fetches them with whatever tool it has. Every write goes to the local working
copy of the docs store; a store's pull/push hooks run only through `store pull|push`.
"""
import argparse
import copy
import datetime as dt
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

# v2 stage ids. Old v1 ids and the design's P-numbers stay valid as aliases.
STAGES = ["intake", "research", "baseline", "requirements", "design", "design_review", "decide", "plan",
          "implement", "verify", "code_review", "merge", "deploy", "report", "close_out", "patrol", "migrate"]
STAGE_ALIASES = {"intent": "intake", "record": "intake", "slice": "plan", "reflect": "patrol",
                 "P0": "intake", "P1": "research", "P2": "baseline", "P3": "requirements", "P4": "design",
                 "P5": "design_review", "P6": "decide", "P7": "plan", "P8": "implement", "P9": "verify",
                 "P10": "code_review", "P11": "merge", "P12": "report", "P13": "close_out"}
FLOWS = {
    "feature": ["intake", "research", "baseline", "requirements", "design", "design_review", "decide", "plan",
                "implement", "verify", "code_review", "merge", "report", "close_out"],
    "bug": ["intake", "baseline", "implement", "verify", "merge", "close_out"],
}
FLOWS["patch"] = FLOWS["bug"]
# Logical areas of the docs store and their default folder names.
AREAS = {"requirements": "10-Requirements", "decisions": "20-Decisions", "architecture": "30-Architecture",
         "research": "40-Research", "features": "50-Features", "reports": "60-Reports",
         "inbox": "80-Inbox", "archive": "90-Archive"}
ADAPTERS = ("tracker", "executor", "scheduler", "asker", "publisher")
REVIEWER_KINDS = ("web-chat", "cli", "subagent")
DEFAULTS = {
    "language": "en",
    "store": {"root": "docs", "paths_by_host": {}, "host_aliases": {}, "areas": {},
              "sync": {"pull": None, "push": None, "by": "script"}, "canary_max_age_minutes": 15},
    "tracker": {"kind": "file", "uri": "TASKS.md"},
    "executor": {"kind": "host-subagent"},
    "scheduler": {"kind": "none", "notes": "No scheduler: advance to the next stop in this session; "
                                           "`feature status` prints the next step and 'continue' resumes."},
    "asker": {"kind": "chat", "cadence": "immediate", "blocking": False},
    "publisher": {"kind": "local-markdown", "format": "md"},
    "protected_areas": ["security", "permissions", "pairing", "trust", "wire-protocol", "egress",
                        "licensing", "billing", "data-migration", "release"],
    "protected_paths": [],
    "stops": {"hard": ["push-or-publish", "spend-money", "data-egress", "destructive-migration", "licensing",
                       "security-or-trust-model", "overturn-owner-decision"]},
    "baseline": {"must_limit": 15},
    "allow": {"push": False, "deploy": False, "spend": False},
}
# Top-level keys that layer as whole values (store layers key by key).
SINGLE_KEYS = ("inbox", "research_store", "roles", "review", "reflect", "constraints", "language", "spec_tool",
               "tracker", "executor", "scheduler", "asker", "publisher", "protected_areas", "protected_paths",
               "stops", "coordinator", "allow", "project", "baseline")
MEMORY_KEYS = set(SINGLE_KEYS) | {"store", "layout", "stage_tools"}
KNOWN_KEYS = MEMORY_KEYS | {"version", "scope", "instruction_sources", "projects"}
MEMORY_BLOCK = re.compile(r"```dev-loop[ \t]*\n(.*?)```", re.S)
# Detection hints only. The skill never requires any of these tools.
CATEGORIES = {
    "spec": ("openspec", "spec-kit", "speckit", "specify", "kiro", "requirements"),
    "plan": ("writing-plans", "brainstorm", "plan", "design"),
    "review": ("review", "audit"),
    "tdd": ("tdd", "test-driven", "testing"),
    "worktree": ("worktree",),
    "debug": ("debug", "root-cause"),
    "orchestration": ("subagent", "orchestrat", "parallel", "dispatch"),
}
KNOWN_CLIS = ("orca", "openspec", "codex", "opencode", "claude", "gh", "hc", "herdr", "git")
LOCAL_KINDS = {"file", "dir", "text", "memory"}
DEFAULT_LAYOUT = {
    "decisions": "docs/decisions",
    "plans": "docs/plans",
    "register": "docs/plans/WORK-REGISTER.md",
    "intake": "docs/plans/INTAKE.md",
    "adr": "docs/adr",
    "backlog": "docs/backlog",
    "patches": "docs/backlog/PATCHES.md",
    "research": "docs/research",
    "handbook": "docs/handbook",
    "followups": "docs/review-followups.md",
    "journal": ".journal",
    "references": "references",
    "artifacts": "artifacts",
    "private": ".repo-local",
}
IGNORED = ("references", "artifacts", "private")
TEMPLATE_FILES = {"patches": "PATCHES.md", "register": "WORK-REGISTER.md", "intake": "INTAKE.md", "followups": "review-followups.md"}


class ConfigError(ValueError):
    pass


def expanded(value):
    return Path(os.path.expandvars(str(value))).expanduser().resolve()


def stage_id(name):
    stage = STAGE_ALIASES.get(name, name)
    if stage not in STAGES:
        raise ConfigError(f"unknown stage {name!r}; use one of {STAGES} or an alias {sorted(STAGE_ALIASES)}")
    return stage


def is_argv(value):
    return value is None or (isinstance(value, list) and value and all(isinstance(a, str) for a in value))


def check_store(path, store):
    if not isinstance(store, dict):
        raise ConfigError(f"{path}: store must be an object")
    for key in ("paths_by_host", "host_aliases", "areas"):
        mapping = store.get(key, {})
        if not isinstance(mapping, dict) or not all(isinstance(v, str) and v.strip() for v in mapping.values()):
            raise ConfigError(f"{path}: store.{key} must map names to non-empty strings")
    unknown = set(store.get("areas", {})) - set(AREAS)
    if unknown:
        raise ConfigError(f"{path}: unknown store areas {sorted(unknown)}; known: {sorted(AREAS)}")
    sync = store.get("sync", {})
    if not isinstance(sync, dict) or not is_argv(sync.get("pull")) or not is_argv(sync.get("push")):
        raise ConfigError(f"{path}: store.sync.pull/push must be argv lists or null, never shell strings")
    if sync.get("by", "script") not in ("script", "agent"):
        raise ConfigError(f"{path}: store.sync.by must be script or agent")


def _validate_config_fields(path, value):
    layout = value.get("layout", {})
    if not isinstance(layout, dict) or not all(isinstance(v, str) and v.strip() for v in layout.values()):
        raise ConfigError(f"{path}: layout must map names to non-empty paths")
    unknown = set(layout) - set(DEFAULT_LAYOUT)
    if unknown:
        raise ConfigError(f"{path}: unknown layout keys {sorted(unknown)}")
    for key in ("inbox", "research_store", *ADAPTERS):
        if key in value and not (isinstance(value[key], dict) and isinstance(value[key].get("kind"), str)):
            raise ConfigError(f"{path}: {key}.kind is required")
    if "store" in value:
        check_store(path, value["store"])
    for key in ("protected_areas", "protected_paths"):
        if key in value and not (isinstance(value[key], list) and all(isinstance(v, str) for v in value[key])):
            raise ConfigError(f"{path}: {key} must be a list of strings")
    reviewers = value.get("review", {}).get("reviewers", []) if isinstance(value.get("review", {}), dict) else []
    for reviewer in reviewers:
        if not isinstance(reviewer, dict) or reviewer.get("kind") not in REVIEWER_KINDS:
            raise ConfigError(f"{path}: every reviewer needs kind in {REVIEWER_KINDS}")
        if reviewer["kind"] == "cli" and not is_argv(reviewer.get("command")):
            raise ConfigError(f"{path}: cli reviewer {reviewer.get('id')} needs command as an argv list")
    stage_tools = value.get("stage_tools", {})
    if not isinstance(stage_tools, dict):
        raise ConfigError(f"{path}: stage_tools must be an object")
    for stage, tool in stage_tools.items():
        stage_id(stage)
        if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
            raise ConfigError(f"{path}: stage_tools.{stage} needs a name")
    sources = value.get("instruction_sources", [])
    if not isinstance(sources, list):
        raise ConfigError(f"{path}: instruction_sources must be a list")
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("id"), str) or not isinstance(source.get("kind"), str):
            raise ConfigError(f"{path}: every instruction source needs id and kind")
        if source["id"] in seen:
            raise ConfigError(f"{path}: duplicate instruction source id {source['id']}")
        seen.add(source["id"])
        if source["kind"] == "text":
            if not isinstance(source.get("text"), str):
                raise ConfigError(f"{path}: source {source['id']} kind=text needs text")
        elif not isinstance(source.get("uri"), str) or not source["uri"].strip():
            raise ConfigError(f"{path}: source {source['id']} needs uri")
        bad = []
        for stage in source.get("applies_to", []):
            try:
                stage == "all" or stage_id(stage)
            except ConfigError:
                bad.append(stage)
        if bad:
            raise ConfigError(f"{path}: source {source['id']} names unknown stages {bad}")
        if source.get("mode", "append") not in ("append", "replace", "skip"):
            raise ConfigError(f"{path}: source {source['id']} mode must be append, replace or skip")


def load(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Cannot read configuration {path}: {exc}") from exc
    if not isinstance(value, dict) or value.get("version") not in (1, 2):
        raise ConfigError(f"{path}: expected configuration version 1 or 2")
    _validate_config_fields(path, value)
    if "projects" in value:
        projects = value["projects"]
        if not isinstance(projects, dict) or not all(isinstance(k, str) and k.strip() and isinstance(v, dict) for k, v in projects.items()):
            raise ConfigError(f"{path}: projects must map non-empty project names/paths to config objects")
        for proj_key, proj_cfg in projects.items():
            _validate_config_fields(f"{path}#projects[{proj_key}]", proj_cfg)
    return value


def config_layers(project, explicit=None, env=None, home=None):
    """(path, layer) pairs, highest priority first: explicit > user > project (owner decision 2026-12-06)."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else Path(home)
    found = []
    configured = explicit or env.get("DEV_LOOP_CONFIG")
    if configured:
        selected = expanded(configured)
        if not selected.is_file():
            raise ConfigError(f"Explicit configuration does not exist: {selected}")
        found.append((selected, "explicit"))
    xdg = Path(env.get("XDG_CONFIG_HOME") or home / ".config").expanduser()
    found.append((xdg / "dev-loop" / "config.json", "user"))
    root = expanded(project)
    for parent in (root, *root.parents):
        match = parent / ".dev-loop" / "config.json"
        if match.is_file():
            found.append((match, "project"))
            break
    unique, seen = [], set()
    for path, layer in found:
        path = path.resolve()
        if path.is_file() and path not in seen:
            seen.add(path)
            unique.append((path, layer))
    return unique


def candidates(project, explicit=None, env=None, home=None):
    return [path for path, _ in config_layers(project, explicit, env, home)]


def read_local(source, base):
    kind = source["kind"]
    if kind == "text":
        return {"text": source["text"]}
    if kind not in LOCAL_KINDS or "://" in source["uri"]:
        return {"fetch_required": True}
    path = Path(os.path.expandvars(source["uri"])).expanduser()
    if not path.is_absolute():
        path = base / path
    path = path.resolve()
    if kind == "memory" and not path.exists():
        return {"path": str(path), "missing": True}  # memory is per agent and per machine
    try:
        if kind == "dir":
            files = sorted(p for p in path.iterdir() if p.suffix in (".md", ".txt"))
            return {"path": str(path), "text": "\n\n".join(f"# {p.name}\n{p.read_text(encoding='utf-8')}" for p in files)}
        return {"path": str(path), "text": path.read_text(encoding="utf-8")}
    except OSError as exc:
        raise ConfigError(f"Cannot load instruction source {source['id']} at {path}: {exc}") from exc


def memory_settings(source_id, text, ignored):
    """Settings from fenced ```dev-loop {json}``` blocks in an agent memory or instruction file."""
    found = {}
    for block in MEMORY_BLOCK.findall(text):
        try:
            data = json.loads(block)
        except ValueError:
            ignored.append({"key": None, "source": source_id, "reason": "dev-loop block is not valid JSON"})
            continue
        if not isinstance(data, dict):
            ignored.append({"key": None, "source": source_id, "reason": "dev-loop block must be a JSON object"})
            continue
        for key, val in data.items():
            if key in MEMORY_KEYS:
                found[key] = val
            else:
                ignored.append({"key": key, "source": source_id, "reason": "not a dev-loop configuration key"})
    return found


def host_name(env, aliases=None):
    raw = (env.get("DEV_LOOP_HOST") or socket.gethostname().split(".")[0]).lower()
    return (aliases or {}).get(raw, raw)


def _match_project(pattern, project_root, project_name=None):
    if "/" in pattern or pattern.startswith(("~", "$")):
        pat_path = str(Path(os.path.expandvars(pattern)).expanduser())
        return fnmatch.fnmatch(str(project_root), pat_path) or str(project_root) == str(expanded(pattern))
    if fnmatch.fnmatch(project_root.name.lower(), pattern.lower()):
        return True
    return bool(project_name and fnmatch.fnmatch(project_name.lower(), pattern.lower()))


def resolve(project, explicit=None, env=None, home=None, memory=None, overrides=None):
    """Merge every layer. Priority: this turn > agent memory > user config > project config > defaults."""
    env = os.environ if env is None else env
    project_root = expanded(project)
    pairs = config_layers(project, explicit, env, home)
    loaded = [(p, layer, load(p)) for p, layer in pairs]
    layers, layout, sources, stage_tools = [], dict(DEFAULT_LAYOUT), {}, {}
    values, origins, store, store_origin = {}, {}, {}, None
    setters, warnings = {}, []  # setters: key -> [(origin, value)] to report disagreements between layers

    def setting(key, value, origin):
        setters.setdefault(key, []).append({"layer": origin, "value": value})

    def apply_cfg(cfg, origin, config_path):
        nonlocal store_origin
        layout.update(cfg.get("layout", {}))
        for key in SINGLE_KEYS:
            if key in cfg:
                values[key], origins[key] = cfg[key], origin
                setting(key, cfg[key], origin)
        if "store" in cfg:
            store.update(cfg["store"])
            store_origin = origin
            for sub, val in cfg["store"].items():
                setting(f"store.{sub}", val, origin)
        for source in cfg.get("instruction_sources", []):
            entry = {**source, "from_config": str(config_path), **read_local(source, config_path.parent)}
            sources[source["id"]] = entry  # same id in a higher layer replaces the lower one
        stage_tools.update({stage_id(k): v for k, v in cfg.get("stage_tools", {}).items()})

    unknown_keys = sorted({k for _, _, cfg in loaded for k in cfg if k not in KNOWN_KEYS})
    for path, layer, cfg in reversed(loaded):  # lowest priority first, so higher layers override
        origin = f"{layer}:{path}"
        apply_cfg(cfg, origin, path)
        matched_project = False
        proj_name = values.get("project", {}).get("name") if isinstance(values.get("project"), dict) else None
        for proj_key, proj_cfg in cfg.get("projects", {}).items():
            if _match_project(proj_key, project_root, proj_name):
                apply_cfg(proj_cfg, f"{origin}#projects[{proj_key}]", path)
                matched_project = True
        if layer == "user" and "store" in cfg and not matched_project:
            warnings.append("User config sets top-level 'store' without a matching 'projects' override; "
                            "this store applies to all projects on this host.")
        layers.append({"config": str(path), "scope": layer, "version": cfg.get("version")})
    mem = {"sources": [], "ignored": []}
    memory_sources = [e for e in sources.values() if e["kind"] == "memory"]
    memory_paths = memory if memory else [p for p in env.get("DEV_LOOP_MEMORY", "").split(os.pathsep) if p]
    for index, uri in enumerate(memory_paths):
        if uri:
            entry = {"id": f"memory-{index + 1}", "kind": "memory", "uri": uri}
            memory_sources.append({**entry, **read_local(entry, project_root)})
    for entry in memory_sources:
        summary = {k: entry.get(k) for k in ("id", "uri", "path", "missing", "fetch_required") if entry.get(k) is not None}
        if "text" in entry:
            # Free-text lines about dev-loop are instructions the agent must read and apply (highest persistent layer).
            prose = MEMORY_BLOCK.sub("", entry["text"])
            summary["free_text_mentions"] = sum(1 for line in prose.splitlines() if "dev-loop" in line.lower())
        mem["sources"].append(summary)
        if "text" not in entry:
            continue
        origin = f"memory:{entry['id']}"
        for key, val in memory_settings(entry["id"], entry["text"], mem["ignored"]).items():
            if key == "store" and isinstance(val, dict):
                for sub, subval in val.items():
                    setting(f"store.{sub}", subval, origin)
            else:
                setting(key, val, origin)
            if key == "store":
                check_store(origin, val)
                store.update(val)
                store_origin = origin
            elif key == "layout":
                layout.update(val)
            elif key == "stage_tools":
                stage_tools.update({stage_id(k): v for k, v in val.items()})
            else:
                values[key], origins[key] = val, origin
    for key, val in (overrides or {}).items():
        # This turn's instruction is the user speaking now: it wins and is never a conflict to ask about.
        if key == "store":
            check_store("this turn's --set", val)
            store.update(val)
            store_origin = "turn"
        else:
            values[key], origins[key] = val, "turn"
    for key, val in DEFAULTS.items():
        if key != "store" and key not in values:
            values[key], origins[key] = copy.deepcopy(val), "default"
    merged_store = {**copy.deepcopy(DEFAULTS["store"]), **store}
    merged_store["sync"] = {**DEFAULTS["store"]["sync"], **store.get("sync", {})}
    origins["store"] = store_origin or "default"
    host = host_name(env, merged_store["host_aliases"])
    raw_root = merged_store["paths_by_host"].get(host, merged_store["root"])
    root = Path(os.path.expandvars(raw_root)).expanduser()
    root = (root if root.is_absolute() else project_root / root).resolve()
    areas = {}
    for area, default in AREAS.items():
        rel = Path(os.path.expandvars(merged_store["areas"].get(area, default))).expanduser()
        areas[area] = str((rel if rel.is_absolute() else root / rel).resolve())
    merged_store.update({"root": str(root), "configured_root": raw_root, "host": host})
    conflicts = []
    for key, entries in setters.items():
        if origins.get(key) == "turn" or (key.startswith("store.") and store_origin == "turn" and key[6:] in (overrides or {}).get("store", {})):
            continue
        distinct = []
        for entry in entries:
            if entry["value"] not in [d["value"] for d in distinct]:
                distinct.append(entry)
        if len(distinct) > 1:
            conflicts.append({"key": key, "values": list(reversed(entries)), "using": origins.get(key),
                              "action": "Ask the user which value is right and write the answer into the layer they choose."})
    by_stage = {stage: [] for stage in STAGES}
    for entry in sources.values():
        applies = entry.get("applies_to") or ["all"]
        for stage in (STAGES if "all" in applies else [stage_id(s) for s in applies]):
            by_stage[stage].append(entry["id"])
    result = {"configured": bool(loaded), "layers": layers, "layout": layout, **values,
              "store": merged_store, "areas": areas, "project_root": str(project_root),
              "stage_tools": stage_tools, "instruction_sources": list(sources.values()),
              "sources_by_stage": {k: v for k, v in by_stage.items() if v},
              "origins": origins, "conflicts": conflicts, "warnings": warnings, "memory": mem, "unknown_keys": unknown_keys,
              "stage_aliases": STAGE_ALIASES,
              "precedence": "This turn's instruction > agent memory > user config > project config > skill defaults. "
                            "Any disagreement between layers is listed under conflicts: ask the user and write the "
                            "answer into the layer they choose. A source with mode=replace overrides that stage's "
                            "default guide; append adds to it; skip turns the stage off."}
    if loaded:
        result["config"] = str(loaded[0][0])
    else:
        result["message"] = "No configuration. Defaults apply; run interactive setup (guides/customization.md)."
    return result


def context(project, explicit=None, env=None, home=None, memory=None, overrides=None):
    """resolve() plus Path objects for the store root and each area."""
    ctx = resolve(project, explicit, env, home, memory, overrides)
    ctx["store_root"] = Path(ctx["store"]["root"])
    ctx["areas"] = {k: Path(v) for k, v in ctx["areas"].items()}
    ctx["host"] = ctx["store"]["host"]
    ctx["project_root"] = Path(ctx["project_root"])
    return ctx


def skill_name(skill_md):
    try:
        text = skill_md.read_text(encoding="utf-8")[:2000]
    except OSError:
        return None
    match = re.search(r"^name:\s*(.+)$", text, re.M)
    return match.group(1).strip().strip("\"'") if match else skill_md.parent.name


def discover(project, roots=None, home=None, env=None):
    """List installed skills and CLIs that could fill workflow stages. Read-only."""
    home = Path.home() if home is None else Path(home)
    env = os.environ if env is None else env
    project = expanded(project)
    if roots is None:
        roots = [home / ".claude/skills", home / ".claude/plugins", home / ".agents/skills", home / ".codex/skills",
                 home / ".config/opencode/skills", home / ".config/opencode/skill",
                 project / ".claude/skills", project / ".agents/skills", project / "skills"]
    found, seen = [], set()
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for skill_md in sorted(root.rglob("SKILL.md")):
            if len(skill_md.relative_to(root).parts) > 6:
                continue
            real = skill_md.resolve()
            name = skill_name(skill_md)
            if not name or real in seen:
                continue
            seen.add(real)
            lowered = name.lower()
            cats = [c for c, words in CATEGORIES.items() if any(w in lowered for w in words)]
            if cats:
                found.append({"name": name, "categories": cats, "path": str(real)})
    path_env = env.get("PATH")
    clis = {c: shutil.which(c, path=path_env) for c in KNOWN_CLIS}
    return {"skills": found, "clis": {k: v for k, v in clis.items() if v},
            "note": "Detection by name only. Ask the user which of these they actually use; never adopt one silently."}


def initialize(path, scope="project", version=2):
    state = {"version": version, "scope": scope,
             "inbox": {"kind": "local_file", "uri": "docs/backlog/INDEX.md", "notes": "Where the owner's wishes land."},
             "research_store": {"kind": "local_dir", "uri": "references"},
             "layout": {}, "language": "en",
             "review": {"design": {"when": "new or risky design"}, "code": {"when": "security, lifecycle or default-on changes"}, "round_limit": 3},
             "reflect": {"interval_minutes": 30},
             "instruction_sources": []}
    if version == 2:
        state.update({"store": {"root": "docs", "sync": {"pull": None, "push": None, "by": "script"}},
                      "tracker": {"kind": "file", "uri": "TASKS.md"},
                      "asker": {"kind": "chat", "cadence": "immediate", "blocking": False},
                      "publisher": {"kind": "local-markdown", "format": "md"}})
        state["review"]["reviewers"] = [{"id": "fresh-subagent", "kind": "subagent", "notes": "independent context"}]
    path = expanded(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise ConfigError(f"Refusing to overwrite existing configuration: {path}") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(state, out, ensure_ascii=False, indent=2)
        out.write("\n")
    return {"created": str(path)}


def scaffold(root, layout, templates, dry_run=False):
    root = expanded(root)
    actions = []
    files = {k: v for k, v in layout.items() if k in TEMPLATE_FILES}
    for key, rel in layout.items():
        target = root / rel
        if key in files:
            if target.exists():
                actions.append({"skip": str(target)})
                continue
            source = templates / TEMPLATE_FILES[key]
            actions.append({"write": str(target)})
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        elif target.exists():
            actions.append({"skip": str(target)})
        elif key in ("references",):
            actions.append({"mkdir": str(target)})  # user may replace it with a symlink
            if not dry_run:
                target.mkdir(parents=True)
        else:
            actions.append({"mkdir": str(target)})
            if not dry_run:
                target.mkdir(parents=True)
    ignore = [layout[k].rstrip("/") + "/" for k in IGNORED]
    gitignore = root / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    missing = [line for line in ignore if line not in existing]
    if missing:
        actions.append({"gitignore_add": missing})
        if not dry_run:
            with gitignore.open("a", encoding="utf-8") as out:
                out.write(("\n" if existing and existing[-1] else "") + "\n".join(missing) + "\n")
    return {"root": str(root), "dry_run": dry_run, "actions": actions}


TERMINAL = ("done", "dropped", "merged-into")


def open_intake(path):
    """Intake rows (W-### tables) whose status is not terminal."""
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 6 and re.fullmatch(r"W-\d+", cells[0]) and cells[2]:
            if not cells[5].lower().startswith(TERMINAL):
                rows.append({"id": cells[0], "status": cells[5]})
    return rows


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else ""


def worktrees(root, now):
    found, current = [], {}
    for line in git(root, "worktree", "list", "--porcelain").splitlines() + [""]:
        if line.startswith("worktree "):
            current = {"path": line[len("worktree "):]}
        elif line.startswith("branch "):
            current["branch"] = line[len("branch refs/heads/"):]
        elif not line and current:
            path = current["path"]
            stamp = git(path, "log", "-1", "--format=%ct").strip()
            current["dirty"] = bool(git(path, "status", "--porcelain").strip())
            current["idle_hours"] = round((now - int(stamp)) / 3600, 1) if stamp else None
            found.append(current)
            current = {}
    return found


def preflight(project, layout, state_path=None, stale_hours=1.0, now=None, features=None):
    """Cheap board check for the reflect step. No model call; decides whether the orchestrator must wake."""
    now = time.time() if now is None else now
    root = expanded(project)
    intake = open_intake(root / layout["intake"])
    trees = worktrees(root, now)
    register = root / layout["register"]
    reasons = []
    captured = [r["id"] for r in intake if r["status"].lower().startswith("captured")]
    if captured:
        reasons.append(f"untriaged intake rows: {', '.join(captured)}")
    stale = [t["path"] for t in trees[1:] if t["idle_hours"] is not None and t["idle_hours"] >= stale_hours]
    if stale:
        reasons.append(f"lanes with no commit for {stale_hours}h+: {', '.join(stale)}")
    features = features or []
    ready = [f["id"] for f in features if f.get("ready_slices") and f.get("status") == "active"]
    if ready:
        reasons.append(f"features with ready slices: {', '.join(ready)}")
    snapshot = {"intake": intake, "worktrees": [{k: t.get(k) for k in ("path", "branch", "dirty")} for t in trees],
                "register_mtime": register.stat().st_mtime if register.is_file() else None,
                "features": [[f.get("id"), f.get("stage"), f.get("status"), f.get("ready_slices")] for f in features]}
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    changed = True
    if state_path:
        state = expanded(state_path)
        changed = not state.is_file() or state.read_text(encoding="utf-8").strip() != digest
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(digest + "\n", encoding="utf-8")
    if changed:
        reasons.append("board changed since last check")
    return {"wake": bool(reasons), "reasons": reasons, "open_intake": len(intake), "features": len(features),
            "worktrees": trees, "digest": digest}




# ---------------------------------------------------------------------------
# v2: documents, IDs and safe writes
# ---------------------------------------------------------------------------

ID_TOKEN = re.compile(r"(?<![\w-])(?:REQ|US|DEC|CR|ADR|F|RES|DES)-[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]")
CONFLICT_COPY = (re.compile(r" \(\d+\)(\.[^./]+)?$"), re.compile(r"conflicted copy", re.I),
                 re.compile(r"\.sync-conflict-"), re.compile(r"\(conflict", re.I), re.compile(r"^\.devloop-tmp-"),
                 re.compile(r"^~\$"))
CONFLICT_HEADING = re.compile(r"conflicts?\s*(and|&)\s*supersessions?|冲突与取代", re.I)
DISPOSITION = re.compile(r"\b(keep|kept|extend|extends|extended|supersede|supersedes|superseded)\b|沿用|扩展|取代", re.I)
SUPERSEDE = re.compile(r"\bsupersed|取代", re.I)
AUTHORITATIVE = ("accepted", "final")
RETIRED = ("superseded", "revoked", "archived")
AUTH_TYPES = {"decision": 0, "adr": 0, "requirement": 1, "story": 2, "design": 3, "architecture": 4}
DEC_STATUSES = ("proposed", "proposed-default", "accepted", "superseded", "revoked")
STOPS = ("hard", "soft", "delegated")
EVENT_TYPES = ("created", "stage", "slice", "blocked", "unblocked", "decision", "note", "metric",
               "paused", "resumed", "abandoned", "done")
GENERATED_NAMES = {"TRACEABILITY.md", "PRD.md", "INDEX.md", "00-START-HERE.md", "baseline.md"}
BRIEF = "00-brief.md"
WORDS_PLACEHOLDER = "<the owner's words, verbatim or excerpted>"
TOC_START, TOC_END = "<!-- dev-loop:toc:start -->", "<!-- dev-loop:toc:end -->"


def utcnow(now=None):
    return now or dt.datetime.now(dt.timezone.utc)


def slugify(text, limit=48):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].rstrip("-") or "item"


def new_id(prefix, title, now=None, rand=None):
    """`<PREFIX>-<YYYYMMDD>-<slug>-<4 hex>`: no sequence number, so two machines never collide."""
    return f"{prefix}-{utcnow(now):%Y%m%d}-{slugify(title)}-{rand or secrets.token_hex(2)}"


def scalar(value):
    value = value.strip()
    if value in ("", "null", "~"):
        return None
    if value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        if '"' in inner:
            try:
                return json.loads(value)
            except ValueError:
                pass
        return [item.strip() for item in inner.split(",") if item.strip()]
    return value


def parse_front_matter(text):
    """A small YAML subset: `key: value`, `key: [a, b]`, block lists, `# comments`. Returns (meta, body)."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 3)
    if end < 0:
        return {}, text
    meta, key = {}, None
    for line in text[4:end].splitlines():
        quoted = re.match(r'^([A-Za-z0-9_.-]+):\s*(".*)$', line)
        if quoted:
            try:
                meta[quoted.group(1)], key = json.JSONDecoder().raw_decode(quoted.group(2))[0], quoted.group(1)
                continue
            except ValueError:
                pass
        stripped = re.sub(r"\s+#\s.*$", "", line).rstrip()
        if not stripped.strip():
            continue
        item = re.match(r"^\s+-\s*(.*)$", stripped)
        if item and key is not None:
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(scalar(item.group(1)))
            continue
        pair = re.match(r"^([A-Za-z0-9_.-]+):\s*(.*)$", stripped)
        if pair:
            key = pair.group(1)
            meta[key] = scalar(pair.group(2))
    return meta, text[end + 5:]


def dump_value(value):
    if value is None:
        return ""
    if isinstance(value, list):
        return "[" + ", ".join(json.dumps(v) if not re.fullmatch(r"[\w./@:+-]+", str(v)) else str(v) for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if text != text.strip() or re.search(r":\s|\s#|^[\[\"{>|&*!%@`-]", text) or text in ("null", "~"):
        return json.dumps(text, ensure_ascii=False)
    return text


def dump_front_matter(meta):
    lines = [f"{key}: {dump_value(val)}".rstrip() for key, val in meta.items()]
    return "---\n" + "\n".join(lines) + "\n---\n"


def as_list(value):
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def atomic_write(path, text, exclusive=False):
    """Write through a temp file in the same folder, then rename. exclusive=True refuses an existing file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive and path.exists():
        raise ConfigError(f"Refusing to overwrite {path}")
    fd, tmp = tempfile.mkstemp(prefix=".devloop-tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        if exclusive:
            try:
                os.link(tmp, path)
            except FileExistsError as exc:
                raise ConfigError(f"Refusing to overwrite {path}") from exc
            except OSError:  # some synced folders do not support hard links
                if path.exists():
                    raise ConfigError(f"Refusing to overwrite {path}")
                os.replace(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def render(template, values):
    """Fill {{key}} placeholders: front-matter values are quoted like dump_front_matter, body values are plain."""
    def fill(quoted):
        def inner(match):
            val = values.get(match.group(1), "")
            return dump_value(val) if quoted or isinstance(val, list) else ("" if val is None else str(val))
        return inner
    head, body = "", template
    if template.startswith("---\n") and "\n---\n" in template[3:]:
        end = template.index("\n---\n", 3) + 5
        head, body = template[:end], template[end:]
    text = re.sub(r"\{\{(\w+)\}\}", fill(True), head) + re.sub(r"\{\{(\w+)\}\}", fill(False), body)
    return re.sub(r"[ \t]+$", "", text, flags=re.M)


def template_text(name):
    return (Path(__file__).resolve().parents[1] / "templates" / name).read_text(encoding="utf-8")


def generated_header(ctx, now, **extra):
    return {"type": "generated", **extra, "generated_by": ctx["host"], "generated_at": utcnow(now).isoformat(timespec="seconds")}


def is_coordinator(ctx, force=False):
    coordinator = (ctx.get("coordinator") or "").lower()
    return force or not coordinator or coordinator == ctx["host"]


def feature_writer(ctx, fdir):
    brief_file = fdir / BRIEF
    if brief_file.is_file():
        meta, _ = parse_front_matter(brief_file.read_text(encoding="utf-8"))
        writer = meta.get("writer")
        if isinstance(writer, str) and writer.strip():
            return writer.strip().lower()
    return (ctx.get("coordinator") or "").lower()


def is_feature_writer(ctx, fdir, force=False):
    writer = feature_writer(ctx, fdir)
    return force or not writer or writer == ctx["host"]


def guard_coordinator(ctx, force=False):
    """Generated files have one writer: the configured coordinator host."""
    coordinator = (ctx.get("coordinator") or "").lower()
    if coordinator and coordinator != ctx["host"] and not force:
        raise ConfigError(f"Generated files are written only on the coordinator host {coordinator!r}; this is {ctx['host']!r}. "
                          "Read them here, or pass --force if the coordinator moved.")


def rel(ctx, path):
    return Path(path).resolve().relative_to(ctx["store_root"]).as_posix() if Path(path).resolve().is_relative_to(ctx["store_root"]) else str(path)


def first_heading(body):
    match = re.search(r"^#\s+(.+)$", body, re.M)
    return match.group(1).strip() if match else None


# ---------------------------------------------------------------------------
# init-docs and store
# ---------------------------------------------------------------------------

def init_docs(ctx, templates, dry_run=False):
    """Create the docs store layout and each area's README; never overwrites."""
    tree = Path(templates) / "docs-root"
    actions = []

    def ensure_dir(path):
        if path.is_dir():
            return
        actions.append({"mkdir": str(path)})
        if not dry_run:
            path.mkdir(parents=True, exist_ok=True)

    def ensure_file(target, source):
        if target.exists():
            actions.append({"skip": str(target)})
            return
        actions.append({"write": str(target)})
        if not dry_run:
            atomic_write(target, source.read_text(encoding="utf-8"), exclusive=True)

    ensure_dir(ctx["store_root"])
    for item in sorted(tree.iterdir()):
        if item.is_file():
            ensure_file(ctx["store_root"] / item.name, item)
    for area, path in ctx["areas"].items():
        ensure_dir(path)
        source_dir = tree / AREAS[area]
        if source_dir.is_dir():
            for source in sorted(source_dir.rglob("*")):
                target = path / source.relative_to(source_dir)
                if source.is_dir():
                    ensure_dir(target)
                elif source.name != ".keep":
                    ensure_file(target, source)
                else:
                    ensure_dir(target.parent)
    tracker = ctx.get("tracker", {})
    if tracker.get("kind") == "file" and tracker.get("uri") and "://" not in tracker["uri"]:
        target = Path(tracker["uri"]).expanduser()
        target = target if target.is_absolute() else ctx["project_root"] / target
        ensure_file(target, Path(templates) / "TASKS.md")
    return {"store_root": str(ctx["store_root"]), "dry_run": dry_run, "actions": actions}


def store_check(ctx, write_canary=False, now=None, force=False):
    """Where each area resolves, whether it is readable and writable, conflict copies, sync canary."""
    now = utcnow(now)
    root = ctx["store_root"]
    areas = {}
    for area, path in ctx["areas"].items():
        probe = path if path.exists() else path.parent
        areas[area] = {"path": str(path), "exists": path.is_dir(),
                       "readable": path.is_dir() and os.access(path, os.R_OK),
                       "writable": os.access(probe, os.W_OK) if probe.exists() else False}
    conflicts, headerless = [], []
    if root.is_dir():
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
            for name in files:
                if any(p.search(name) for p in CONFLICT_COPY):
                    conflicts.append(os.path.relpath(os.path.join(folder, name), root))
                elif name.endswith(".md"):
                    text = Path(folder, name).read_text(encoding="utf-8-sig", errors="replace")
                    if text.startswith("---") and not parse_front_matter(text)[0].get("type"):
                        headerless.append(Path(os.path.relpath(os.path.join(folder, name), root)).as_posix())
    canary_path = root / "SYNC-CANARY.json"
    if write_canary:
        guard_coordinator(ctx, force)
        atomic_write(canary_path, json.dumps({"host": ctx["host"], "time": now.isoformat(timespec="seconds")}) + "\n")
    canary = {"path": str(canary_path), "state": "missing"}
    if canary_path.is_file():
        try:
            data = json.loads(canary_path.read_text(encoding="utf-8"))
            age = (now - dt.datetime.fromisoformat(data["time"])).total_seconds() / 60
            limit = ctx["store"].get("canary_max_age_minutes", 15)
            canary.update({"host": data.get("host"), "time": data["time"], "age_minutes": round(age, 1),
                           "state": "stale" if age > limit else "fresh"})
        except (ValueError, KeyError, TypeError) as exc:
            canary.update({"state": "unreadable", "error": str(exc)})
    sync = ctx["store"]["sync"]
    ok = all(a["exists"] and a["writable"] for a in areas.values()) and not conflicts and canary["state"] not in ("stale", "unreadable")
    return {"ok": ok, "host": ctx["host"], "store_root": str(root), "areas": areas,
            "conflict_copies": sorted(conflicts), "canary": canary, "headerless": sorted(headerless),
            "sync": {**sync, "sync_required": sync.get("by") == "agent"},
            "note": "A stale canary means this machine may not see the latest writes: do not treat the store as authority until it syncs."}


def store_sync(ctx, direction):
    sync = ctx["store"]["sync"]
    if sync.get("by") == "agent":
        return {"direction": direction, "sync_required": True, "by": "agent",
                "note": "The agent syncs this store with its own connector, then reports the result."}
    argv = sync.get(direction)
    if not argv:
        return {"direction": direction, "skipped": f"no {direction} hook"}
    done = subprocess.run(argv, cwd=ctx["store_root"], capture_output=True, text=True)
    return {"direction": direction, "argv": argv, "exit_code": done.returncode,
            "stdout_tail": done.stdout[-2000:], "stderr_tail": done.stderr[-2000:]}


# ---------------------------------------------------------------------------
# features: one folder each, state replayed from one-file-per-event
# ---------------------------------------------------------------------------

def feature_dirs(ctx):
    base = ctx["areas"]["features"]
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and p.name.startswith("F-"))


def feature_dir(ctx, ref):
    matches = [p for p in feature_dirs(ctx) if p.name == ref] or [p for p in feature_dirs(ctx) if p.name.startswith(ref)]
    if len(matches) != 1:
        raise ConfigError(f"feature {ref!r}: {'no match' if not matches else 'ambiguous: ' + ', '.join(p.name for p in matches)}")
    return matches[0]


def write_event(ctx, fdir, event, now=None, rand=None):
    now = utcnow(now)
    event = {**event, "at": now.isoformat(timespec="microseconds"), "by": ctx["host"]}
    name = f"{now:%Y%m%dT%H%M%S%fZ}-{slugify(ctx['host'], 24)}-{rand or secrets.token_hex(2)}.json"
    return atomic_write(fdir / "events" / name, json.dumps(event, ensure_ascii=False, indent=2) + "\n", exclusive=True)


def read_events(fdir):
    events = []
    for path in sorted((fdir / "events").glob("*.json")):
        try:
            event = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ConfigError(f"unreadable event {path}: {exc}") from exc
        if not isinstance(event, dict):
            raise ConfigError(f"event {path} is not a JSON object")
        events.append(event)
    return events


def next_stage(kind, stage):
    flow = FLOWS.get(kind, FLOWS["feature"])
    if stage in flow:
        index = flow.index(stage)
        return flow[index + 1] if index + 1 < len(flow) else "done"
    later = [s for s in STAGES[STAGES.index(stage) + 1:] if s in flow]
    return later[0] if later else "done"


def replay(events):
    """Fold events into the feature's current state. Unknown types or stages are errors, not guesses."""
    state = {"id": None, "title": None, "kind": "feature", "source": None, "area": [], "reqs": [],
             "stage": None, "status": "active", "slices": {}, "decisions": [], "blocked_by": [],
             "notes": [], "metrics": {}, "seq": 0, "last_event_at": None}
    for event in events:
        kind = event.get("type")
        if kind not in EVENT_TYPES:
            raise ConfigError(f"unknown event type {kind!r}")
        if kind == "created":
            for key in ("id", "title", "kind", "source"):
                if event.get(key):
                    state[key] = event[key]
            state["area"], state["reqs"] = as_list(event.get("area")), as_list(event.get("reqs"))
            state["stage"] = "intake"
        elif kind == "stage":
            state["stage"] = stage_id(event.get("stage", ""))
        elif kind == "slice":
            entry = state["slices"].setdefault(event["slice"], {"status": "planned", "blocked_by": []})
            if event.get("status"):
                entry["status"] = event["status"]
            if "blocked_by" in event:
                entry["blocked_by"] = as_list(event["blocked_by"])
            if event.get("note"):
                entry["note"] = event["note"]
        elif kind == "blocked":
            state["blocked_by"] += [b for b in as_list(event.get("blocked_by")) if b not in state["blocked_by"]]
        elif kind == "unblocked":
            gone = as_list(event.get("blocked_by"))
            state["blocked_by"] = [b for b in state["blocked_by"] if gone and b not in gone]
        elif kind == "decision":
            state["decisions"] += [d for d in as_list(event.get("decision")) if d not in state["decisions"]]
        elif kind == "metric":
            for key, val in event.items():
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    state["metrics"][key] = state["metrics"].get(key, 0) + val
        elif kind in ("paused", "resumed", "abandoned", "done"):
            state["status"] = {"paused": "paused", "resumed": "active", "abandoned": "abandoned", "done": "done"}[kind]
        if event.get("note") and kind != "slice":
            state["notes"] = (state["notes"] + [f"{kind}: {event['note']}"])[-5:]
        state["seq"] += 1
        state["last_event_at"] = event.get("at")
    state["ready_slices"] = sorted(n for n, s in state["slices"].items() if s["status"] == "ready" and not s["blocked_by"])
    if state["status"] in ("done", "abandoned"):
        state["next"] = None
    elif state["status"] == "paused":
        state["next"] = "resume"
    elif state["stage"] is None:
        state["next"] = "intake"
    else:
        state["next"] = next_stage(state["kind"], state["stage"])
    return state


def brief_check(fdir):
    """Intake exit gate: the owner's words are recorded and every reference has an exact location."""
    path = fdir / BRIEF
    if not path.is_file():
        return [f"{BRIEF} is missing"]
    text = path.read_text(encoding="utf-8")
    problems = []
    if WORDS_PLACEHOLDER in text:
        problems.append("owner's words not recorded")
    refs = section(text, re.compile(r"inputs? and references|输入与参考", re.I))
    if refs is None:
        problems.append("no 'Inputs and references' section")
    else:
        for row in table_rows(refs)[1:]:
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if len(cells) < 2 or not cells[1] or re.search(r"<[^>]+>", cells[1]):
                problems.append(f"reference without an exact location: {cells[0] if cells else row}")
    return problems


def feature_new(ctx, title, slug=None, kind="feature", source="owner", area=None, reqs=None, words=None,
                references=None, writer=None, now=None, rand=None):
    if kind not in FLOWS:
        raise ConfigError(f"feature kind must be one of {sorted(FLOWS)}")
    now = utcnow(now)
    fid = new_id("F", slug or title, now, rand)
    fdir = ctx["areas"]["features"] / fid
    if fdir.exists():
        raise ConfigError(f"{fdir} already exists")
    for sub in ("events", "research", "reviews", "devlog", "report"):
        (fdir / sub).mkdir(parents=True, exist_ok=True)
    rows = []
    for ref in references or []:
        label, _, location = ref.partition("=")
        rows.append(f"| {label.strip()} | {location.strip()} | |")
    brief = render(template_text("brief.md"), {
        "id": fid, "title": title, "kind": kind, "source": source, "area": as_list(area), "reqs": as_list(reqs),
        "writer": writer or "", "date": f"{now:%Y-%m-%d}", "words": words or WORDS_PLACEHOLDER,
        "references": "\n".join(rows) or "| (none given by the owner) | - | |"})
    atomic_write(fdir / BRIEF, brief, exclusive=True)
    created = {"type": "created", "id": fid, "title": title, "kind": kind, "source": source,
               "area": as_list(area), "reqs": as_list(reqs)}
    if writer:
        created["writer"] = writer
    write_event(ctx, fdir, created, now, rand)
    return {"id": fid, "path": str(fdir), "brief": str(fdir / BRIEF), "next": next_stage(kind, "intake"),
            "brief_problems": brief_check(fdir)}


def feature_event(ctx, ref, kind, stage=None, slice=None, status=None, note=None, blocked_by=None,
                  decision=None, metrics=None, now=None, rand=None, force=False):
    fdir = feature_dir(ctx, ref)
    event = {"type": kind}
    for key, val in (("stage", stage and stage_id(stage)), ("slice", slice), ("status", status), ("note", note),
                     ("decision", as_list(decision) or None)):
        if val:
            event[key] = val
    if blocked_by is not None:
        event["blocked_by"] = as_list(blocked_by)
    event.update(metrics or {})
    if kind == "created" or kind not in EVENT_TYPES:
        raise ConfigError(f"event type must be one of {[t for t in EVENT_TYPES if t != 'created']}")
    if kind == "stage" and not stage:
        raise ConfigError("a stage event needs --stage")
    if kind == "slice" and not slice:
        raise ConfigError("a slice event needs --slice")
    before = replay(read_events(fdir))
    if kind == "stage" and before["stage"] == "intake" and event["stage"] != "intake" and not force:
        problems = brief_check(fdir)
        if problems:
            raise ConfigError(f"intake exit gate: {'; '.join(problems)} (fix {BRIEF}, or --force)")
    state = replay(read_events(fdir) + [event])  # validate before writing
    path = write_event(ctx, fdir, event, now, rand)
    return {"feature": fdir.name, "event": str(path), "stage": state["stage"], "status": state["status"],
            "next": state["next"], "ready_slices": state["ready_slices"]}


def feature_status(ctx, ref=None, write=True, now=None, force=False):
    """Replay events. With a feature, also refresh its feature.json cache (coordinator only)."""
    if ref is None:
        rows = []
        for fdir in feature_dirs(ctx):
            state = replay(read_events(fdir))
            rows.append({k: state[k] for k in ("id", "title", "kind", "stage", "status", "next", "ready_slices", "blocked_by")}
                        | {"id": state["id"] or fdir.name, "path": str(fdir)})
        return {"features": rows}
    fdir = feature_dir(ctx, ref)
    state = replay(read_events(fdir))
    state["id"] = state["id"] or fdir.name
    state["path"] = str(fdir)
    state["brief_problems"] = brief_check(fdir)
    # Reading state works on any host; only the feature writer (or store coordinator) refreshes the cache.
    state["cache_written"] = bool(write and is_feature_writer(ctx, fdir, force))
    if state["cache_written"]:
        cache = fdir / "feature.json"
        if cache.is_file():
            try:
                disk = json.loads(cache.read_text(encoding="utf-8")).get("seq", 0)
            except ValueError:
                disk = 0
            if disk > state["seq"]:
                raise ConfigError(f"{cache} has seq {disk} but only {state['seq']} events are visible here: "
                                  "the store has not finished syncing. Wait, then retry.")
        atomic_write(cache, json.dumps({**state, "writer": ctx["host"],
                                        "written_at": utcnow(now).isoformat(timespec="seconds")},
                                       ensure_ascii=False, indent=2) + "\n")
    return state


# ---------------------------------------------------------------------------
# collecting headed documents
# ---------------------------------------------------------------------------

def collect_docs(ctx, exclude_feature=None):
    """Every document with a front-matter `type` in the requirement, decision, architecture, research and
    feature areas, plus rows of `legacy-index.jsonl` (migration output, AI-tagged)."""
    docs = []
    for area in ("requirements", "decisions", "architecture", "research", "features"):
        base = ctx["areas"][area]
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.md")):
            parts = path.relative_to(base).parts
            if any(p.startswith(".") for p in parts) or (area == "features" and parts[0] == exclude_feature):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            meta, body = parse_front_matter(text)
            if not meta.get("type") or meta.get("generated_by") or meta["type"] in ("generated", "baseline"):
                continue
            docs.append({"id": str(meta.get("id") or rel(ctx, path)), "type": str(meta["type"]).lower(),
                         "status": str(meta.get("status") or "").lower(), "area": as_list(meta.get("area")),
                         "title": meta.get("title") or first_heading(body) or path.stem,
                         "path": rel(ctx, path), "zone": area, "meta": meta,
                         "feature": parts[0] if area == "features" else meta.get("feature"),
                         "status_source": meta.get("status_source"), "text": text[:20000].lower()})
    legacy = ctx["store_root"] / "legacy-index.jsonl"
    if legacy.is_file():
        for number, line in enumerate(legacy.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ConfigError(f"{legacy}:{number}: not JSON: {exc}") from exc
            if not isinstance(row, dict) or "path" not in row:
                raise ConfigError(f"{legacy}:{number}: each line must be an object with a path")
            docs.append({"id": str(row.get("id") or row["path"]), "type": str(row.get("type", "")).lower(),
                         "status": str(row.get("status", "")).lower(), "area": as_list(row.get("area")),
                         "title": row.get("title") or row["path"], "path": row["path"], "zone": "legacy",
                         "meta": row, "feature": None, "status_source": row.get("status_source", "ai"),
                         "text": str(row.get("summary", "")).lower()})
    return docs


def id_in(identifier, text):
    return re.search(r"(?<![\w-])" + re.escape(identifier) + r"(?![\w-])", text) is not None


# ---------------------------------------------------------------------------
# baseline: what a design must answer before review
# ---------------------------------------------------------------------------

def _truthy(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() not in ("", "false", "no", "0", "null", "~")
    return bool(val)


def baseline(ctx, ref, area=None, keywords=None, limit=None, now=None, write=True, force=False):
    fdir = feature_dir(ctx, ref)
    fid = fdir.name
    brief = parse_front_matter((fdir / BRIEF).read_text(encoding="utf-8"))[0] if (fdir / BRIEF).is_file() else {}
    areas = set(as_list(brief.get("area"))) | set(as_list(area))
    words = [k.lower() for k in as_list(brief.get("keywords")) + as_list(keywords)]
    explicit = set(as_list(brief.get("reqs"))) | set(as_list(brief.get("decisions")))
    no_baseline = _truthy(brief.get("no_baseline"))
    docs = collect_docs(ctx, exclude_feature=fid)
    superseded_ids = set()
    for d in docs:
        if d["zone"] == "decisions" and d["type"] in ("decision", "adr") and d["status"] == "accepted":
            superseded_ids.update(as_list(d["meta"].get("supersedes")))
    must, reference = [], []
    for doc in docs:
        if doc["status"] in RETIRED or doc["id"] in superseded_ids:
            continue
        if doc["zone"] == "decisions" and doc.get("feature") == fid and as_list(doc["meta"].get("supersedes")):
            continue
        area_hit = bool(areas & set(doc["area"]))
        named_in_brief = doc["id"] in explicit
        linked = named_in_brief or doc.get("feature") == fid
        keyword_hit = any(w in doc["text"] or w in doc["id"].lower() for w in words)
        authoritative = (doc["status"] in AUTHORITATIVE and doc["type"] in AUTH_TYPES and doc["status_source"] != "ai")
        if named_in_brief or ((area_hit or linked) and authoritative):
            must.append((0 if linked else 1, AUTH_TYPES.get(doc["type"], 9), doc))
        elif area_hit or linked or keyword_hit:
            reference.append(doc)
    must.sort(key=lambda t: (t[0], t[1], t[2]["id"]))
    limit = limit or ctx.get("baseline", {}).get("must_limit", 15)
    kept, overflow = [t[2] for t in must[:limit]], [t[2] for t in must[limit:]]
    protected = sorted(areas & set(ctx.get("protected_areas", [])))
    result = {"feature": fid, "area": sorted(areas), "must": [d["id"] for d in kept],
              "reference": [d["id"] for d in reference], "overflow": [d["id"] for d in overflow],
              "protected_hit": protected, "no_baseline": no_baseline,
              "written": bool(write and is_feature_writer(ctx, fdir, force))}
    if not kept and not no_baseline:
        result["warning"] = "Baseline must-answer list is empty (0 items). Check area/reqs/legacy-index or set `no_baseline: true` in 00-brief.md."
    if result["written"]:

        def table(rows):
            lines = ["| ID | Type | Status | Title | Path |", "|---|---|---|---|---|"]
            lines += [f"| {d['id']} | {d['type']} | {d['status'] or '-'}{' (ai)' if d['status_source'] == 'ai' else ''} | "
                      f"{str(d['title']).replace('|', '/')} | {d['path']} |" for d in rows]
            return "\n".join(lines) if rows else "_none_"
        body = (f"# Baseline for {fid}\n\nGenerated. Do not edit; rerun `devloop.py baseline {fid}`.\n\n"
                f"Areas: {', '.join(sorted(areas)) or '-'}. Protected areas hit: {', '.join(protected) or 'none'}.\n\n"
                "## Must answer\n\nEvery ID below needs a row in the design's *Conflicts and supersessions* table "
                "with a disposition: keep, extend, or supersede (a supersede names the new DEC).\n\n"
                f"{table(kept)}\n\n## Over the limit (triage: promote into the design table or explain)\n\n{table(overflow)}\n\n"
                f"## Reference (read when useful; not authority)\n\n{table(reference)}\n")
        meta = {"type": "baseline", "feature": fid, "area": sorted(areas), "must": result["must"],
                "overflow": result["overflow"], "generated_by": ctx["host"],
                "generated_at": utcnow(now).isoformat(timespec="seconds")}
        if no_baseline:
            meta["no_baseline"] = True
        result["path"] = str(atomic_write(fdir / "baseline.md", dump_front_matter(meta) + body))
    return result


def section(text, heading):
    """Text under the first heading matching `heading`, up to the next heading of the same or higher level."""
    lines, out, level = text.splitlines(), None, None
    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if match and out is not None and len(match.group(1)) <= level:
            break
        if out is not None:
            out.append(line)
        elif match and heading.search(match.group(2)):
            out, level = [], len(match.group(1))
    return None if out is None else "\n".join(out)


def table_rows(text):
    return [line for line in text.splitlines() if line.strip().startswith("|") and not re.fullmatch(r"[\s|:-]+", line)]


def cells_of(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def superseded_in(text):
    """IDs a design's conflict table marks as superseded (ID column only; disposition column only)."""
    found = set()
    block = section(text, CONFLICT_HEADING) or ""
    for row in table_rows(block):
        cells = cells_of(row)
        if len(cells) > 1 and SUPERSEDE.search(ID_TOKEN.sub(" ", cells[1])):
            found.update(ID_TOKEN.findall(cells[0]) or [cells[0]])
    return found


def baseline_check(ctx, ref):
    """Mechanical gate before design review: every must-answer ID has a disposed row in the design's table."""
    fdir = feature_dir(ctx, ref)
    base_file, design_file = fdir / "baseline.md", fdir / "design.md"
    if not base_file.is_file():
        raise ConfigError(f"{base_file} is missing: run `devloop.py baseline {fdir.name}` first")
    if not design_file.is_file():
        raise ConfigError(f"{design_file} is missing: write the design from templates/design.md")
    base_meta = parse_front_matter(base_file.read_text(encoding="utf-8"))[0]
    brief_meta = parse_front_matter((fdir / BRIEF).read_text(encoding="utf-8"))[0] if (fdir / BRIEF).is_file() else {}
    must = as_list(base_meta.get("must"))
    no_baseline = _truthy(base_meta.get("no_baseline")) or _truthy(brief_meta.get("no_baseline"))
    text = design_file.read_text(encoding="utf-8")
    block = section(text, CONFLICT_HEADING)
    result = {"feature": fdir.name, "must": must, "covered": [], "missing": [], "undisposed": [],
              "supersede_without_decision": [], "warnings": [], "errors": []}
    if not must and not no_baseline:
        result["errors"].append("baseline has 0 must-answer items; check area/reqs/legacy-index or set `no_baseline: true` in 00-brief.md")
    if no_baseline:
        result["no_baseline"] = True
    if block is None and must:
        result["errors"].append("design has no 'Conflicts and supersessions' (冲突与取代) section")
        result["missing"] = list(must)
    rows = table_rows(block or "")
    superseding = []
    feature_superseders = {d["id"] for d in collect_docs(ctx, exclude_feature=fdir.name)
                           if d["zone"] == "decisions" and d.get("feature") == fdir.name and as_list(d["meta"].get("supersedes"))}
    # Each row answers only the IDs in its first cell; the disposition is read only from the second cell,
    # and a supersede names its new DEC/CR in the second or third cell. Mentions elsewhere never count.
    parsed = [cells_of(r) for r in rows]
    for ident in must if block is not None else []:
        hits = [c for c in parsed if c and id_in(ident, c[0])]
        if not hits:
            result["missing"].append(ident)
            continue
        result["covered"].append(ident)
        cells = hits[0] + ["", ""]
        disposition = ID_TOKEN.sub(" ", cells[1])
        # The replacement must be a new DEC/CR, not another item this design is answering (unless it's a superseder created in this feature).
        others = [tok for tok in ID_TOKEN.findall(cells[1] + " " + cells[2])
                  if tok != ident and (tok not in must or tok in feature_superseders)]
        if not DISPOSITION.search(disposition):
            result["undisposed"].append(ident)
        elif SUPERSEDE.search(disposition):
            superseding.append(ident)
            if not [tok for tok in others if tok.startswith(("DEC-", "CR-"))]:
                result["supersede_without_decision"].append(ident)
    for ident in superseding:
        others = []
        for other in feature_dirs(ctx):
            if other == fdir or not (other / "design.md").is_file():
                continue
            if replay(read_events(other))["status"] in ("done", "abandoned"):
                continue
            if ident in superseded_in((other / "design.md").read_text(encoding="utf-8")):
                others.append(other.name)
        if others:
            result["warnings"].append({"id": ident, "also_superseded_by": others,
                                       "note": "Two active features supersede the same item: order them or merge the decisions."})
    result["ok"] = not (result["missing"] or result["undisposed"] or result["supersede_without_decision"] or result["errors"])
    return result


# ---------------------------------------------------------------------------
# decisions
# ---------------------------------------------------------------------------

def decision_add(ctx, title, decided_by="agent", stop=None, status=None, basis=None, area=None, feature=None,
                 reqs=None, supersedes=None, review_by=None, asked_where=None, asked_by=None, answered_by=None,
                 question=None, options=None, recommendation=None, decision=None, rationale=None,
                 source_url=None, slug=None, now=None, rand=None):
    """One decision, one new file. Never edits an older decision; the index derives superseded_by."""
    if decided_by not in ("owner", "agent"):
        raise ConfigError("decided_by must be owner or agent")
    stop = stop or ("hard" if decided_by == "owner" else "delegated")
    if stop not in STOPS:
        raise ConfigError(f"stop must be one of {STOPS}")
    if status is None:
        status = "accepted" if decided_by == "owner" or stop == "delegated" else ("proposed-default" if stop == "soft" else "proposed")
    if status not in DEC_STATUSES:
        raise ConfigError(f"status must be one of {DEC_STATUSES}")
    if stop == "hard" and status == "proposed":
        if answered_by is not None and answered_by.strip().lower() not in ("", "pending"):
            raise ConfigError("a proposed hard-stop decision cannot set answered_by before the owner answers (use 'pending' or leave empty)")
        resolved_answered_by = "pending" if answered_by is None else answered_by.strip()
    else:
        resolved_answered_by = answered_by if answered_by is not None else ("owner" if decided_by == "owner" else "agent")
    now = utcnow(now)
    did = new_id("DEC", slug or title, now, rand)
    values = {"id": did, "title": title, "status": status, "decided_by": decided_by, "stop": stop,
              "basis": basis or ("owner answer" if decided_by == "owner" else "recommendation"),
              "area": as_list(area), "feature": feature, "reqs": as_list(reqs), "supersedes": as_list(supersedes),
              "review_by": review_by, "asked_where": asked_where, "asked_by": asked_by or ctx["host"],
              "answered_by": resolved_answered_by,
              "date": f"{now:%Y-%m-%d}", "source_url": source_url,
              "question": question or "", "options": options or "", "recommendation": recommendation or "",
              "decision": decision or "", "rationale": rationale or ""}
    path = atomic_write(ctx["areas"]["decisions"] / f"{did}.md", render(template_text("DEC.md"), values), exclusive=True)
    return {"id": did, "path": str(path), "status": status, "stop": stop, "decided_by": decided_by}


def decision_index(ctx, now=None, force=False):
    guard_coordinator(ctx, force)
    now = utcnow(now)
    docs = [d for d in collect_docs(ctx) if d["zone"] == "decisions" and d["type"] in ("decision", "adr")]
    known = {d["id"] for d in docs}
    by_id = {d["id"]: d for d in docs}
    superseded_by, pending = {}, []
    for doc in docs:
        if doc["status"] == "revoked":
            continue
        for target in as_list(doc["meta"].get("supersedes")):
            if doc["status"] == "accepted":
                superseded_by.setdefault(target, []).append(doc["id"])
                continue
            # A proposal does not retire anything until it is accepted.
            old = by_id.get(target, {}).get("meta", {})
            pending.append({"target": target, "by": doc["id"], "status": doc["status"],
                            "overturns_owner_without_hard_stop": old.get("decided_by") == "owner" and doc["meta"].get("stop") != "hard"})
    def effective(doc):
        return "superseded" if doc["id"] in superseded_by else doc["status"]
    due = sorted(d["id"] for d in docs if d["meta"].get("review_by") and str(d["meta"]["review_by"]) <= f"{now:%Y-%m-%d}"
                 and effective(d) not in RETIRED)
    open_hard = sorted(d["id"] for d in docs if d["meta"].get("stop") == "hard" and d["status"] == "proposed")
    soft = sorted(d["id"] for d in docs if d["status"] == "proposed-default" and effective(d) not in RETIRED)
    contested = {k: v for k, v in superseded_by.items() if len(v) > 1}
    dangling = sorted(k for k in superseded_by if k not in known)

    def row(d):
        meta = d["meta"]
        return (f"| [{d['id']}]({os.path.relpath(ctx['store_root'] / d['path'], ctx['areas']['decisions']).replace(os.sep, '/')}) "
                f"| {effective(d)} | {meta.get('decided_by') or meta.get('level') or '-'} | {meta.get('stop') or '-'} "
                f"| {', '.join(d['area']) or '-'} | {meta.get('feature') or '-'} | {str(d['title']).replace('|', '/')} |")
    header = "| ID | Status | Decided by | Stop | Area | Feature | Title |\n|---|---|---|---|---|---|---|"
    ordered = sorted(docs, key=lambda d: d["id"], reverse=True)
    parts = [dump_front_matter(generated_header(ctx, now)),
             "# Decision index\n\nGenerated by `devloop.py decision index`. Do not edit; add a new DEC file instead.\n",
             "## Waiting on the owner (hard stop)\n", "\n".join(f"- {i}" for i in open_hard) or "_none_",
             "\n## Acting on the recommendation (owner may overturn)\n", "\n".join(f"- {i}" for i in soft) or "_none_",
             "\n## Due for review\n", "\n".join(f"- {i}" for i in due) or "_none_",
             "\n## Superseded\n", "\n".join(f"- {k} -> {', '.join(v)}" for k, v in sorted(superseded_by.items())) or "_none_",
             "\n## Pending supersession (not yet accepted)\n",
             "\n".join(f"- {p['target']} <- {p['by']} ({p['status']})" + (" **overturns an owner decision without a hard stop**" if p["overturns_owner_without_hard_stop"] else "")
                       for p in pending) or "_none_",
             "\n## Problems\n", "\n".join([f"- {k} is superseded by several decisions: {', '.join(v)}" for k, v in contested.items()]
                                          + [f"- supersedes unknown id {k}" for k in dangling]) or "_none_",
             "\n## All decisions\n", header, *[row(d) for d in ordered]]
    by_area = {}
    for d in ordered:
        for a in d["area"] or ["(none)"]:
            by_area.setdefault(a, []).append(d["id"])
    parts += ["\n## By area\n", *[f"- **{a}**: {', '.join(ids)}" for a, ids in sorted(by_area.items())]]
    path = atomic_write(ctx["areas"]["decisions"] / "INDEX.md", "\n".join(parts) + "\n")
    return {"path": str(path), "count": len(docs), "due": due, "open_hard": open_hard, "soft_defaults": soft,
            "superseded": sorted(superseded_by), "pending_supersession": pending, "contested": contested, "dangling": dangling}


# ---------------------------------------------------------------------------
# requirements trace
# ---------------------------------------------------------------------------

def manifest_paths(ctx):
    for area in ("requirements", "decisions", "features", "architecture"):
        base = ctx["areas"][area]
        if base.is_dir():
            for path in sorted(base.rglob("*.md")):
                if path.name not in GENERATED_NAMES and not any(p.startswith(".") for p in path.relative_to(base).parts):
                    yield path


def req_trace(ctx, now=None, force=False):
    """REQ -> US -> feature -> decision table, gaps, a refreshed PRD table of contents, and the list of
    documents changed since the last trace (only those need a model's drift judgment)."""
    guard_coordinator(ctx, force)
    now = utcnow(now)
    docs = collect_docs(ctx)
    reqs = {d["id"]: d for d in docs if d["type"] == "requirement"}
    stories = [d for d in docs if d["type"] == "story"]
    by_req = {r: {"stories": [], "features": [], "decisions": []} for r in reqs}
    unknown = []

    def link(target, kind, who):
        if target in by_req:
            if who not in by_req[target][kind]:
                by_req[target][kind].append(who)
        else:
            unknown.append({"from": who, "ref": target})
    for story in stories:
        for r in as_list(story["meta"].get("reqs")):
            link(r, "stories", story["id"])
    features_without = []
    for fdir in feature_dirs(ctx):
        state = replay(read_events(fdir))
        if state["status"] == "abandoned":
            continue
        refs = set(state["reqs"])
        for name in (BRIEF, "design.md", "plan.md"):
            if (fdir / name).is_file():
                refs |= set(as_list(parse_front_matter((fdir / name).read_text(encoding="utf-8"))[0].get("reqs")))
        for r in sorted(refs):
            link(r, "features", fdir.name)
        if not refs and state["kind"] == "feature":
            features_without.append(fdir.name)
    for d in docs:
        if d["type"] in ("decision", "adr"):
            for r in as_list(d["meta"].get("reqs")):
                link(r, "decisions", d["id"])
    must_without = sorted(r for r, d in reqs.items() if str(d["meta"].get("priority", "")).lower() == "must"
                          and d["status"] not in RETIRED and not by_req[r]["features"])
    stories_without = sorted(s["id"] for s in stories if not as_list(s["meta"].get("reqs")))
    rows = ["| REQ | Title | Priority | Status | Stories | Features | Decisions |", "|---|---|---|---|---|---|---|"]
    for r in sorted(reqs):
        d, links = reqs[r], by_req[r]
        rows.append(f"| {r} | {str(d['title']).replace('|', '/')} | {d['meta'].get('priority') or '-'} | {d['status'] or '-'} | "
                    f"{', '.join(links['stories']) or '-'} | {', '.join(links['features']) or '-'} | {', '.join(links['decisions']) or '-'} |")
    gaps = (["## Gaps\n", "Must requirements with no feature: " + (", ".join(must_without) or "none"),
             "\nFeatures with no requirement basis (possible drift): " + (", ".join(features_without) or "none"),
             "\nStories with no requirement: " + (", ".join(stories_without) or "none"),
             "\nReferences to unknown requirements: " + (", ".join(f"{u['from']} -> {u['ref']}" for u in unknown) or "none")])
    req_dir = ctx["areas"]["requirements"]
    atomic_write(req_dir / "TRACEABILITY.md", dump_front_matter(generated_header(ctx, now)) +
                 "# Traceability\n\nGenerated by `devloop.py req trace`. Do not edit.\n\n" + "\n".join(rows) + "\n\n" + "\n".join(gaps) + "\n")
    prd = req_dir / "PRD.md"
    toc_updated = False
    if prd.is_file():
        text = prd.read_text(encoding="utf-8")
        if TOC_START in text and TOC_END in text:
            toc = ["| REQ | Title | Priority | Status | Area |", "|---|---|---|---|---|"]
            toc += [f"| [{r}]({os.path.relpath(ctx['store_root'] / reqs[r]['path'], req_dir).replace(os.sep, '/')}) | "
                    f"{str(reqs[r]['title']).replace('|', '/')} | {reqs[r]['meta'].get('priority') or '-'} | "
                    f"{reqs[r]['status'] or '-'} | {', '.join(reqs[r]['area']) or '-'} |" for r in sorted(reqs)]
            new = text[:text.index(TOC_START) + len(TOC_START)] + "\n" + "\n".join(toc) + "\n" + text[text.index(TOC_END):]
            if new != text:
                atomic_write(prd, new)
            toc_updated = True
    manifest_file = req_dir / ".trace-manifest.json"
    try:
        old = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.is_file() else {}
    except ValueError:
        old = {}
    current = {rel(ctx, p): hashlib.sha256(p.read_bytes()).hexdigest() for p in manifest_paths(ctx)}
    changed = sorted(p for p, h in current.items() if old.get(p) != h)
    atomic_write(manifest_file, json.dumps(current, indent=1, sort_keys=True) + "\n")
    return {"path": str(req_dir / "TRACEABILITY.md"), "requirements": len(reqs), "stories": len(stories),
            "must_without_feature": must_without, "features_without_reqs": features_without,
            "stories_without_reqs": stories_without, "unknown_refs": unknown, "prd_toc_updated": toc_updated,
            "changed": changed, "removed": sorted(set(old) - set(current))}


# ---------------------------------------------------------------------------
# start-here
# ---------------------------------------------------------------------------

def start_here(ctx, now=None, force=False):
    guard_coordinator(ctx, force)
    now = utcnow(now)
    root = ctx["store_root"]

    def link(path):
        return os.path.relpath(path, root).replace(os.sep, "/")
    project = ctx.get("project") or {}
    name = project.get("name") or ctx["project_root"].name
    overview = link(ctx["areas"]["architecture"] / "OVERVIEW.md")
    prd = link(ctx["areas"]["requirements"] / "PRD.md")
    features = [f for f in feature_status(ctx)["features"] if f["status"] not in ("done", "abandoned")]
    decisions = [d for d in collect_docs(ctx) if d["zone"] == "decisions" and d["type"] in ("decision", "adr")]
    open_hard = [d for d in decisions if d["meta"].get("stop") == "hard" and d["status"] == "proposed"]
    recent = sorted(decisions, key=lambda d: (str(d["meta"].get("date") or ""), d["id"]), reverse=True)[:10]
    lines = [dump_front_matter(generated_header(ctx, now)),
             f"# {name}: start here\n", project.get("summary") or "_One sentence on what this project is (set `project.summary` in the config)._",
             "\nGenerated by `devloop.py start-here`. Do not edit; it is rebuilt at close-out.\n",
             "## Read these three first\n",
             f"1. `00-START-HERE.md` (this file)\n2. [{overview}]({overview}): what the system is now\n3. [{prd}]({prd}): the requirements table of contents\n",
             "## Reading order\n",
             "START-HERE -> the relevant REQ/US -> accepted decisions -> final designs and architecture -> "
             "research only when you need evidence. Research is evidence, never authority; only `final` designs "
             "and `accepted` decisions constrain implementation.\n",
             "## Where things are\n", "| Area | Path |", "|---|---|"]
    lines += [f"| {area} | [{link(path)}/]({link(path)}/) |" for area, path in ctx["areas"].items()]
    lines += ["\n## Features in progress\n"]
    lines += (["| Feature | Stage | Status | Next | Ready slices |", "|---|---|---|---|---|"] +
              [f"| [{f['id']}]({link(Path(f['path']))}/) {f['title'] or ''} | {f['stage']} | {f['status']} | {f['next'] or '-'} | "
               f"{', '.join(f['ready_slices']) or '-'} |" for f in features]) if features else ["_none_"]
    lines += ["\n## Waiting on the owner\n"]
    lines += [f"- [{d['id']}]({d['path']}) {d['title']}" for d in open_hard] or ["_none_"]
    lines += ["\n## Recent decisions\n"]
    lines += [f"- [{d['id']}]({d['path']}) {d['status']} ({d['meta'].get('decided_by') or '-'}): {d['title']}" for d in recent] or ["_none_"]
    lines += ["\n## Health\n", "Run `devloop.py store check` before trusting a synced store on this machine."]
    path = atomic_write(root / "00-START-HERE.md", "\n".join(lines) + "\n")
    return {"path": str(path), "features": len(features), "decisions": len(decisions), "waiting_on_owner": len(open_hard)}



# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------

def listing(values):
    out = []
    for value in values or []:
        out += [v.strip() for v in value.split(",") if v.strip()]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cmds = parser.add_subparsers(dest="command", required=True, metavar="command")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project", default=os.getcwd(), help="Project root (default: current directory)")
    common.add_argument("--config", help="Explicit config file (highest file layer)")
    common.add_argument("--memory", action="append", help="Agent memory or instruction file holding a ```dev-loop``` JSON block (repeatable)")
    common.add_argument("--set", action="append", default=[], metavar="KEY=JSON", help="This turn's instruction for one key (highest layer)")
    common.add_argument("--force", action="store_true", help="Write generated files even off the coordinator host")

    def add(name, help_text, parent=cmds):
        return parent.add_parser(name, parents=[common], help=help_text, description=help_text)

    add("resolve", "Print the effective configuration, where each key came from, and conflicts between layers; never writes")
    val = cmds.add_parser("validate", help="Validate one config file", description="Validate one config file")
    val.add_argument("path")
    init = cmds.add_parser("init", help="Create a config at an explicit path; never overwrites", description="Create a config at an explicit path; never overwrites")
    init.add_argument("--output", required=True)
    init.add_argument("--scope", default="project")
    init.add_argument("--version", type=int, choices=(1, 2), default=2)
    dis = add("discover", "List installed skills/CLIs relevant to workflow stages; read-only")
    dis.add_argument("--root", action="append", help="Skill root to scan (repeatable); default: standard locations")
    sc = add("scaffold", "v1: create the docs/decisions, plans, register layout; never overwrites files")
    sc.add_argument("--dry-run", action="store_true")
    pf = add("preflight", "Cheap board check for the patrol; prints wake=true only when the orchestrator is needed")
    pf.add_argument("--state", help="File holding the previous digest (outside the repo, e.g. the scratch root)")
    pf.add_argument("--stale-hours", type=float, default=1.0)
    idocs = add("init-docs", "Create the v2 docs store (areas, READMEs, PRD and OVERVIEW seeds, TASKS.md); never overwrites")
    idocs.add_argument("--dry-run", action="store_true")

    feat = cmds.add_parser("feature", help="Feature folders: new, status, event", description="Feature folders whose state is replayed from one-file-per-event")
    fcmds = feat.add_subparsers(dest="action", required=True, metavar="action")
    fnew = add("new", "Create 50-Features/F-<date>-<slug>-<rand>/ with 00-brief.md and a created event", fcmds)
    fnew.add_argument("--title", required=True)
    fnew.add_argument("--slug")
    fnew.add_argument("--kind", choices=sorted(FLOWS), default="feature", help="bug/patch take the fast path")
    fnew.add_argument("--source", default="owner", help="owner | external-design | reference-repo | ...")
    fnew.add_argument("--area", action="append", help="Area tags (comma list or repeat)")
    fnew.add_argument("--reqs", action="append", help="Requirement IDs this feature serves")
    fnew.add_argument("--words", help="The owner's words, verbatim or excerpted")
    fnew.add_argument("--ref", action="append", default=[], metavar="WHAT=LOCATION", help="A reference and its exact location (repeatable)")
    fnew.add_argument("--writer", help="Single writer host for this feature's folder (defaults to store coordinator)")
    fst = add("status", "Replay events; with a feature id also refresh its feature.json cache", fcmds)
    fst.add_argument("feature", nargs="?", help="Feature id or unique prefix; omit to list all")
    fst.add_argument("--no-write", action="store_true", help="Do not refresh feature.json")
    fev = add("event", "Append one event file (stage, slice, blocked, decision, paused, done, ...)", fcmds)
    fev.add_argument("feature")
    fev.add_argument("--type", required=True, choices=[t for t in EVENT_TYPES if t != "created"])
    fev.add_argument("--stage", help="Stage id or alias (for --type stage)")
    fev.add_argument("--slice", help="Slice name (for --type slice)")
    fev.add_argument("--status", help="Slice status: planned | ready | running | merged | dropped")
    fev.add_argument("--blocked-by", action="append", help="DEC ids or reasons (comma list or repeat)")
    fev.add_argument("--decision", action="append", help="DEC ids to link")
    fev.add_argument("--note")
    fev.add_argument("--metric", action="append", default=[], metavar="NAME=NUMBER", help="tokens=..., minutes=...")

    base = add("baseline", "baseline <feature>: write the must-answer pack; baseline check <feature>: verify the design answers it (exit 1 if not)")
    base.add_argument("target", metavar="[check] feature")
    base.add_argument("feature_arg", nargs="?", metavar="feature")
    base.add_argument("--area", action="append", help="Extra area tags")
    base.add_argument("--keyword", action="append", help="Keywords for the reference tier")
    base.add_argument("--limit", type=int, help="Must-answer limit (default config baseline.must_limit or 15)")

    dec = cmds.add_parser("decision", help="Decisions: add, index", description="One decision per file; a generated index")
    dcmds = dec.add_subparsers(dest="action", required=True, metavar="action")
    dadd = add("add", "Write a new DEC-<date>-<slug>-<rand>.md; never edits an older one", dcmds)
    dadd.add_argument("--title", required=True)
    dadd.add_argument("--decided-by", choices=("owner", "agent"), default="agent")
    dadd.add_argument("--stop", choices=STOPS, help="hard: wait for the owner; soft: act on the recommendation, owner may overturn; delegated: record only")
    dadd.add_argument("--status", choices=DEC_STATUSES)
    dadd.add_argument("--basis", help="Why: owner answer, recommendation, policy, ...")
    dadd.add_argument("--area", action="append")
    dadd.add_argument("--feature")
    dadd.add_argument("--reqs", action="append")
    dadd.add_argument("--supersedes", action="append")
    dadd.add_argument("--review-by", help="YYYY-MM-DD")
    for flag in ("--asked-where", "--asked-by", "--answered-by", "--question", "--options", "--recommendation",
                 "--decision", "--rationale", "--source-url", "--slug"):
        dadd.add_argument(flag)
    add("index", "Regenerate 20-Decisions/INDEX.md (coordinator only)", dcmds)

    req = cmds.add_parser("req", help="Requirements: trace", description="Requirement traceability")
    rcmds = req.add_subparsers(dest="action", required=True, metavar="action")
    add("trace", "Regenerate TRACEABILITY.md and the PRD table of contents; list gaps and changed documents", rcmds)
    add("start-here", "Regenerate 00-START-HERE.md: three must-read files, reading order, features, decisions")
    st = cmds.add_parser("store", help="Docs store: check, pull, push", description="The docs store: one local path plus pull/push hooks")
    scmds = st.add_subparsers(dest="action", required=True, metavar="action")
    chk = add("check", "Where each area resolves, read/write access, conflict copies, SYNC-CANARY age (exit 1 if unhealthy)", scmds)
    chk.add_argument("--write-canary", action="store_true", help="Write SYNC-CANARY.json (coordinator only)")
    add("pull", "Run the store's pull hook (argv) in the store root", scmds)
    add("push", "Run the store's push hook (argv) in the store root", scmds)

    if sys.argv[1:2] == ["baseline"]:
        args = base.parse_intermixed_args(sys.argv[2:])
        args.command = "baseline"
    else:
        args = parser.parse_args()
    try:
        overrides = {}
        for item in getattr(args, "set", []) or []:
            key, _, raw = item.partition("=")
            try:
                overrides[key] = json.loads(raw)
            except ValueError:
                overrides[key] = raw
        code = 0
        if args.command == "validate":
            load(expanded(args.path))
            result = {"valid": True, "config": str(expanded(args.path))}
        elif args.command == "init":
            result = initialize(args.output, args.scope, args.version)
        else:
            ctx = context(args.project, args.config, memory=args.memory, overrides=overrides)
            force = args.force
            if args.command == "resolve":
                result = {k: (str(v) if isinstance(v, Path) else v) for k, v in resolve(args.project, args.config, memory=args.memory, overrides=overrides).items()}
            elif args.command == "discover":
                result = discover(args.project, roots=args.root)
            elif args.command == "preflight":
                result = preflight(args.project, ctx["layout"], args.state, args.stale_hours, features=feature_status(ctx)["features"])
            elif args.command == "scaffold":
                result = scaffold(args.project, ctx["layout"], Path(__file__).resolve().parents[1] / "templates", args.dry_run)
            elif args.command == "init-docs":
                result = init_docs(ctx, Path(__file__).resolve().parents[1] / "templates", args.dry_run)
            elif args.command == "feature" and args.action == "new":
                result = feature_new(ctx, args.title, args.slug, args.kind, args.source, listing(args.area),
                                     listing(args.reqs), args.words, args.ref, args.writer)
            elif args.command == "feature" and args.action == "status":
                result = feature_status(ctx, args.feature, write=not args.no_write, force=force)
            elif args.command == "feature":
                metrics = {}
                for item in args.metric:
                    name, _, number = item.partition("=")
                    try:
                        metrics[name] = float(number)
                    except ValueError as exc:
                        raise ConfigError(f"--metric {item!r}: expected NAME=NUMBER") from exc
                result = feature_event(ctx, args.feature, args.type, args.stage, args.slice, args.status, args.note,
                                       listing(args.blocked_by) if args.blocked_by else None, listing(args.decision),
                                       metrics, force=force)
            elif args.command == "baseline":
                target = [args.target] + ([args.feature_arg] if args.feature_arg else [])
                if target[0] == "check":
                    if len(target) != 2:
                        raise ConfigError("usage: baseline check <feature>")
                    result = baseline_check(ctx, target[1])
                    code = 0 if result["ok"] else 1
                else:
                    if len(target) != 1:
                        raise ConfigError("usage: baseline <feature>")
                    result = baseline(ctx, target[0], listing(args.area), listing(args.keyword), args.limit, force=force)
            elif args.command == "decision" and args.action == "add":
                result = decision_add(ctx, args.title, args.decided_by, args.stop, args.status, args.basis, listing(args.area),
                                      args.feature, listing(args.reqs), listing(args.supersedes), args.review_by,
                                      args.asked_where, args.asked_by, args.answered_by, args.question, args.options,
                                      args.recommendation, args.decision, args.rationale, args.source_url, args.slug)
            elif args.command == "decision":
                result = decision_index(ctx, force=force)
            elif args.command == "req":
                result = req_trace(ctx, force=force)
            elif args.command == "start-here":
                result = start_here(ctx, force=force)
            elif args.command == "store" and args.action == "check":
                result = store_check(ctx, args.write_canary, force=force)
                code = 0 if result["ok"] else 1
            else:
                result = store_sync(ctx, args.action)
                code = 1 if result.get("exit_code") not in (None, 0) else 0
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return code
    except ConfigError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
