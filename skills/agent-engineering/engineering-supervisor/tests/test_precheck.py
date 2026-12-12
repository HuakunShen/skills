"""Automated unit tests for engineering-supervisor precheck & analyze CLI."""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("precheck", ROOT / "scripts" / "precheck.py")
precheck = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = precheck
SPEC.loader.exec_module(precheck)

NOW = dt.datetime(2026, 12, 12, 12, 0, 0, tzinfo=dt.timezone.utc)
NOW_ISO = NOW.isoformat()


def iso_hours_ago(hours: float) -> str:
    return (NOW - dt.timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def epoch_ms_hours_ago(hours: float) -> int:
    return int((NOW - dt.timedelta(hours=hours)).timestamp() * 1000)


SAMPLE_NORTH_STAR = """---
type: north-star
id: NS-demo
project: "Demo Project"
bot: "Demo Dev"
repo: "HuakunShen/demo"
main_branch: "main"
updated_at: "2026-12-12"
p0_items: [10, 20]
frozen_streams:
  - "item306-overdefense-netns-shim-localization"
  - "legacy-bridge-new-features"
thresholds:
  approved_unmerged_hours: 24
  max_dispatches_per_item: 8
  max_review_rounds: 3
  max_abandoned_worktrees: 5
  zero_deliverable_hours: 48
  max_sidequest_worker_ratio: 0.4
---

# Demo Project North Star
"""


def healthy_snapshot() -> dict:
    return {
        "open_items": [
            {
                "number": 10,
                "title": "P0 core deliverable",
                "status": "in_progress",
                "updatedAt": epoch_ms_hours_ago(1),
                "lastActivityAt": epoch_ms_hours_ago(1),
                "links": [
                    {
                        "kind": "dispatch",
                        "ref": "ctx_p0_1",
                        "title": "Implement P0 slice",
                        "state": "working",
                        "startedAt": epoch_ms_hours_ago(1),
                    },
                    {
                        "kind": "pr",
                        "ref": "HuakunShen/demo#101",
                        "pr": {"number": 101, "state": "open", "review": None},
                    },
                ],
            }
        ],
        "closed_items": [
            {
                "number": 9,
                "title": "Previous closed item",
                "status": "done",
                "closedAt": epoch_ms_hours_ago(5),
                "links": [],
            }
        ],
        "item_counts": {"in_progress": 1, "needs_you": 0, "waiting": 0, "done": 1},
        "work": [
            {
                "dispatchId": "ctx_p0_1",
                "title": "Implement P0 slice (Item 10)",
                "state": "working",
                "server": "ufo",
                "startedAt": epoch_ms_hours_ago(1),
            }
        ],
        "worktrees": [
            {
                "hostId": "local",
                "projectId": "github:huakunshen/demo",
                "path": "/dev/demo",
                "branch": "refs/heads/main",
                "isMainWorktree": True,
                "isArchived": False,
                "workspaceStatus": "in-progress",
                "linkedItems": [],
            },
            {
                "hostId": "ufo",
                "projectId": "github:huakunshen/demo",
                "path": "/ws/demo/item10-p0",
                "branch": "refs/heads/feat/item10-p0",
                "isMainWorktree": False,
                "isArchived": False,
                "workspaceStatus": "in-progress",
                "linkedItems": [{"number": 10}],
            },
        ],
        "open_prs": [
            {
                "number": 101,
                "title": "feat: P0 slice",
                "isDraft": False,
                "reviewDecision": "",
                "createdAt": iso_hours_ago(4),
                "updatedAt": iso_hours_ago(1),
                "headRefName": "feat/item10-p0",
                "url": "https://github.com/HuakunShen/demo/pull/101",
                "reviews": [],
            }
        ],
        "merged_prs": [
            {
                "number": 99,
                "title": "feat: yesterday deliverable",
                "mergedAt": iso_hours_ago(10),
                "headRefName": "feat/item9",
                "url": "https://github.com/HuakunShen/demo/pull/99",
            }
        ],
        "composition_root_checks": [],
        "data_sources": {
            "orca_open_items": {"status": "OK"},
            "orca_closed_items": {"status": "OK"},
            "orca_work": {"status": "OK"},
            "orca_worktrees": {"status": "OK"},
            "gh_open_prs": {"status": "OK"},
            "gh_merged_prs": {"status": "OK"},
            "composition_root_guards": {"status": "SKIPPED"},
        },
    }


class FrontmatterAndConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_template_frontmatter_parses_cleanly(self) -> None:
        tpl_path = ROOT / "templates" / "00-NORTH-STAR.md"
        anchor = precheck.load_north_star(tpl_path)
        self.assertEqual(anchor["main_branch"], "main")
        self.assertEqual(anchor["thresholds"]["approved_unmerged_hours"], 24)
        self.assertEqual(anchor["thresholds"]["max_dispatches_per_item"], 8)
        self.assertEqual(anchor["thresholds"]["max_sidequest_worker_ratio"], 0.4)

    def test_nested_list_of_dicts_and_comments_parse(self) -> None:
        p = self.root / "00-NORTH-STAR.md"
        p.write_text(
            """---
project: "Monolith App" # trailing comment
bot: "App Dev"
repo: "org/app"
main_branch: "v2"
p0_items: [1, 2, 3]
frozen_streams:
  - "old-stream"
thresholds:
  approved_unmerged_hours: 12
composition_root_guards:
  - path: "src/root.ts"
    base_ref: "origin/v2"
    pattern: "registerAction\\("
    max_added_matches: 0
---
Body
""",
            encoding="utf-8",
        )
        anchor = precheck.load_north_star(p)
        self.assertEqual(anchor["project"], "Monolith App")
        self.assertEqual(anchor["p0_items"], [1, 2, 3])
        self.assertEqual(anchor["thresholds"]["approved_unmerged_hours"], 12)
        self.assertEqual(len(anchor["composition_root_guards"]), 1)
        self.assertEqual(anchor["composition_root_guards"][0]["path"], "src/root.ts")
        self.assertEqual(anchor["composition_root_guards"][0]["max_added_matches"], 0)

    def test_invalid_frontmatter_exits_2_with_json_error(self) -> None:
        bad = self.root / "00-NORTH-STAR.md"
        bad.write_text("# No frontmatter here\n", encoding="utf-8")
        code, out, err = precheck.run_cli(["--precheck", str(bad)])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        payload = json.loads(err)
        self.assertFalse(payload["ok"])
        self.assertIn("frontmatter", payload["error"])


class ThresholdTriggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.anchor_path = self.root / "00-NORTH-STAR.md"
        self.anchor_path.write_text(SAMPLE_NORTH_STAR, encoding="utf-8")
        self.anchor = precheck.load_north_star(self.anchor_path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_healthy_project_exits_1_in_precheck_and_0_in_analyze(self) -> None:
        fix = self.root / "healthy.json"
        fix.write_text(json.dumps(healthy_snapshot()), encoding="utf-8")

        code, out, err = precheck.run_cli(["--precheck", str(self.anchor_path), "--fixture", str(fix), "--now", NOW_ISO])
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        parsed = json.loads(out)
        self.assertEqual(parsed["status"], "HEALTHY")
        self.assertEqual(parsed["total_anomalies"], 0)

        # --quiet-healthy emits empty stdout on exit 1
        code_q, out_q, _ = precheck.run_cli(
            ["--precheck", "--quiet-healthy", str(self.anchor_path), "--fixture", str(fix), "--now", NOW_ISO]
        )
        self.assertEqual(code_q, 1)
        self.assertEqual(out_q, "")

        # --analyze and --report exit 0 with Markdown report
        for flag in ("--analyze", "--report"):
            code_a, out_a, err_a = precheck.run_cli([flag, str(self.anchor_path), "--fixture", str(fix), "--now", NOW_ISO])
            self.assertEqual(code_a, 0)
            self.assertEqual(err_a, "")
            self.assertIn("# Engineering Supervisor Report — HEALTHY", out_a)
            self.assertIn("Demo Project", out_a)

    def test_approved_unmerged_pr_trigger_and_negative_controls(self) -> None:
        snap = healthy_snapshot()
        snap["open_prs"] = [
            # Draft > 24h: MUST NOT trigger
            {
                "number": 201,
                "title": "draft PR",
                "isDraft": True,
                "reviewDecision": "APPROVED",
                "createdAt": iso_hours_ago(40),
                "updatedAt": iso_hours_ago(30),
                "headRefName": "feat/draft",
                "reviews": [],
            },
            # Approved < 24h: MUST NOT trigger
            {
                "number": 202,
                "title": "fresh approved PR",
                "isDraft": False,
                "reviewDecision": "APPROVED",
                "createdAt": iso_hours_ago(12),
                "updatedAt": iso_hours_ago(6),
                "headRefName": "feat/fresh",
                "reviews": [{"state": "APPROVED", "author": {"login": "rev1"}, "submittedAt": iso_hours_ago(6)}],
            },
            # Approved then CHANGES_REQUESTED: MUST NOT trigger
            {
                "number": 203,
                "title": "re-requested changes",
                "isDraft": False,
                "reviewDecision": "",
                "createdAt": iso_hours_ago(60),
                "updatedAt": iso_hours_ago(30),
                "headRefName": "feat/rework",
                "reviews": [
                    {"state": "APPROVED", "author": {"login": "rev1"}, "submittedAt": iso_hours_ago(40)},
                    {"state": "CHANGES_REQUESTED", "author": {"login": "rev1"}, "submittedAt": iso_hours_ago(30)},
                ],
            },
        ]
        ev_clean = precheck.evaluate_project(self.anchor, snap, now=NOW)
        self.assertEqual(ev_clean["anomaly_count"], 0)

        # Add a non-draft PR approved 30h ago -> MUST trigger
        snap["open_prs"].append(
            {
                "number": 204,
                "title": "stuck approved PR",
                "isDraft": False,
                "reviewDecision": "APPROVED",
                "createdAt": iso_hours_ago(50),
                "updatedAt": iso_hours_ago(30),
                "headRefName": "feat/stuck",
                "url": "https://github.com/HuakunShen/demo/pull/204",
                "reviews": [{"state": "APPROVED", "author": {"login": "rev1"}, "submittedAt": iso_hours_ago(30)}],
            }
        )
        ev = precheck.evaluate_project(self.anchor, snap, now=NOW)
        codes = [a["code"] for a in ev["anomalies"]]
        self.assertIn("approved_unmerged_pr", codes)
        hit = next(a for a in ev["anomalies"] if a["code"] == "approved_unmerged_pr")
        self.assertEqual([i["pr"] for i in hit["items"]], [204])
        self.assertEqual(hit["measured"], 30.0)

    def test_runaway_item_dispatches_and_review_rounds_ignore_dormant_waiting(self) -> None:
        snap = healthy_snapshot()
        # Dormant waiting item (last dispatch 96h ago) with 12 dispatches -> MUST NOT trigger red-line
        snap["open_items"].append(
            {
                "number": 77,
                "title": "Old dormant waiting item",
                "status": "waiting",
                "updatedAt": epoch_ms_hours_ago(96),
                "links": [
                    {
                        "kind": "dispatch",
                        "ref": f"ctx_old_{i}",
                        "title": "Hydrogen review round" if i < 5 else "work",
                        "state": "completed",
                        "startedAt": epoch_ms_hours_ago(96 + i),
                    }
                    for i in range(12)
                ],
            }
        )
        ev_dormant = precheck.evaluate_project(self.anchor, snap, now=NOW)
        self.assertEqual(ev_dormant["anomaly_count"], 0)
        self.assertEqual(ev_dormant["metrics"]["dormant_high_churn_items_count"], 1)

        # Recently paused needs_you/waiting item (even if last dispatch was 4h ago) + long-running
        # multi-slice epic (12 total dispatches, only 2 within 48h) -> MUST NOT wake Layer 1
        snap["open_items"].extend([
            {
                "number": 78,
                "title": "Recently paused needs_you item",
                "status": "needs_you",
                "updatedAt": epoch_ms_hours_ago(4),
                "links": [
                    {
                        "kind": "dispatch",
                        "ref": f"ctx_ny_{i}",
                        "title": "Hydrogen review round" if i < 5 else "work",
                        "state": "completed",
                        "startedAt": epoch_ms_hours_ago(4 + i),
                    }
                    for i in range(12)
                ],
            },
            {
                "number": 79,
                "title": "Long-running multi-slice epic",
                "status": "in_progress",
                "updatedAt": epoch_ms_hours_ago(2),
                "lastActivityAt": epoch_ms_hours_ago(2),
                "links": [
                    {
                        "kind": "dispatch",
                        "ref": f"ctx_epic_{i}",
                        "title": "Hydrogen review" if i >= 8 else f"Slice {i}",
                        "state": "completed",
                        "startedAt": epoch_ms_hours_ago(2 + i * 24),
                    }
                    for i in range(12)
                ],
            },
        ])
        ev_windowed = precheck.evaluate_project(self.anchor, snap, now=NOW)
        self.assertEqual(ev_windowed["anomaly_count"], 0)
        self.assertEqual(ev_windowed["metrics"]["dormant_high_churn_items_count"], 3)

        # Active in_progress item with 9 dispatches & 4 review dispatches -> MUST trigger both
        snap["open_items"].append(
            {
                "number": 88,
                "title": "Actively churning item",
                "status": "in_progress",
                "updatedAt": epoch_ms_hours_ago(1),
                "lastActivityAt": epoch_ms_hours_ago(1),
                "links": [
                    {
                        "kind": "dispatch",
                        "ref": f"ctx_hot_{i}",
                        "title": "Independent Hydrogen review" if i < 4 else f"Fix attempt {i}",
                        "state": "working" if i == 0 else "completed",
                        "startedAt": epoch_ms_hours_ago(1 + i),
                    }
                    for i in range(9)
                ],
            }
        )
        ev_hot = precheck.evaluate_project(self.anchor, snap, now=NOW)
        codes = {a["code"] for a in ev_hot["anomalies"]}
        self.assertIn("runaway_item_dispatches", codes)
        self.assertIn("runaway_review_rounds", codes)

    def test_abandoned_worktrees_trigger_and_repo_filter(self) -> None:
        snap = healthy_snapshot()
        # Add 6 abandoned worktrees (> limit 5): 3 by merged branch, 3 by closed item ref
        for i in range(3):
            snap["merged_prs"].append(
                {
                    "number": 300 + i,
                    "title": f"merged {i}",
                    "mergedAt": iso_hours_ago(5),
                    "headRefName": f"feat/merged-{i}",
                }
            )
            snap["worktrees"].append(
                {
                    "_environment": "ufo",
                    "hostId": "local",
                    "projectId": "github:huakunshen/demo",
                    "path": f"/ws/demo/merged-{i}",
                    "branch": f"refs/heads/feat/merged-{i}",
                    "isMainWorktree": False,
                    "isArchived": False,
                    "workspaceStatus": "in-progress",
                    "linkedItems": [],
                }
            )
        for i in range(3):
            snap["closed_items"].append({"number": 500 + i, "status": "done", "closedAt": iso_hours_ago(10), "links": []})
            snap["worktrees"].append(
                {
                    "_environment": "MBP",
                    "hostId": "local",
                    "projectId": "github:huakunshen/demo",
                    "path": f"/ws/demo/item{500 + i}-old",
                    "branch": f"refs/heads/fix/item{500 + i}",
                    "isMainWorktree": False,
                    "isArchived": False,
                    "workspaceStatus": "in-progress",
                    "linkedItems": [{"number": 500 + i}],
                }
            )

        ev = precheck.evaluate_project(self.anchor, snap, now=NOW)
        hit = next((a for a in ev["anomalies"] if a["code"] == "abandoned_worktrees"), None)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["measured"], 6)
        hosts = {item["host"] for item in hit["items"]}
        self.assertEqual(hosts, {"ufo", "MBP"})

        # Exact repo filter must not match similarly prefixed repo names
        self.assertFalse(
            precheck._matches_repo_worktree(
                {"projectId": "github:huakunshen/demo-ext-other", "path": "/dev/demo-ext-other"},
                "HuakunShen/demo",
            )
        )

    def test_zero_deliverable_hours_and_sidequest_and_frozen_stream(self) -> None:
        snap = healthy_snapshot()
        snap["merged_prs"] = [
            {
                "number": 90,
                "title": "old merge",
                "mergedAt": iso_hours_ago(72),
                "headRefName": "feat/old",
            }
        ]
        snap["closed_items"] = []
        snap["work"] = [
            {"dispatchId": "ctx_p0_1", "title": "Item 10 P0 work", "state": "working", "server": "ufo", "startedAt": iso_hours_ago(1)},
            {"dispatchId": "ctx_sq_1", "title": "Random refactor", "state": "working", "server": "ufo", "startedAt": iso_hours_ago(1)},
            {
                "dispatchId": "ctx_sq_2",
                "title": "Tweak item306 netns shim",
                "state": "working",
                "server": "MBP",
                "startedAt": iso_hours_ago(1),
            },
        ]
        ev = precheck.evaluate_project(self.anchor, snap, now=NOW)
        codes = {a["code"] for a in ev["anomalies"]}
        self.assertIn("zero_deliverable_hours", codes)
        self.assertIn("sidequest_worker_ratio", codes)
        self.assertIn("frozen_stream_violation", codes)

        # CLI --precheck must exit 0 and write --out atomically
        fix = self.root / "anom.json"
        out_file = self.root / "out" / "anomalies.json"
        fix.write_text(json.dumps(snap), encoding="utf-8")
        code, stdout, stderr = precheck.run_cli(
            ["--precheck", str(self.anchor_path), "--fixture", str(fix), "--now", NOW_ISO, "--out", str(out_file)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(stderr, "")
        self.assertTrue(out_file.is_file())
        self.assertEqual(json.loads(out_file.read_text(encoding="utf-8"))["total_anomalies"], 3)
        self.assertEqual(json.loads(stdout)["status"], "ANOMALY")

    def test_stalled_workers_and_needs_you_pileup(self) -> None:
        snap = healthy_snapshot()
        snap["work"].append(
            {
                "dispatchId": "ctx_quota",
                "title": "Item 20 quota blocked",
                "state": "quota_blocked",
                "server": "ufo",
                "startedAt": iso_hours_ago(2),
            }
        )
        snap["open_items"].append(
            {
                "number": 20,
                "title": "Idle in-progress P0",
                "status": "in_progress",
                "lastActivityAt": epoch_ms_hours_ago(30),
                "updatedAt": epoch_ms_hours_ago(30),
                "links": [],
            }
        )
        snap["open_items"].append(
            {
                "number": 21,
                "title": "Aged needs-you question",
                "status": "needs_you",
                "updatedAt": epoch_ms_hours_ago(80),
                "links": [],
            }
        )
        ev = precheck.evaluate_project(self.anchor, snap, now=NOW)
        codes = {a["code"] for a in ev["anomalies"]}
        self.assertIn("stalled_or_quota_workers", codes)
        self.assertIn("stalled_in_progress_items", codes)
        self.assertIn("needs_you_pileup", codes)


class GracefulDegradationAndGitGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_unreachable_clis_mark_unknown_without_crashing_or_false_alarm(self) -> None:
        anchor_path = self.root / "00-NORTH-STAR.md"
        anchor_path.write_text(SAMPLE_NORTH_STAR, encoding="utf-8")

        def failing_runner(argv, timeout, cwd):
            return precheck.CommandResult(False, 127, "", "", f"command not found: {argv[0]}")

        code, out, err = precheck.run_cli(
            ["--precheck", str(anchor_path), "--now", NOW_ISO],
            runner=failing_runner,
        )
        # Must NOT crash and must NOT false-alarm (exits 1 = healthy/no-wake)
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        report = json.loads(out)
        self.assertEqual(report["total_anomalies"], 0)
        proj = report["projects"][0]
        self.assertIn("orca_open_items", proj["unknown_sources"])
        self.assertIn("gh_open_prs", proj["unknown_sources"])
        self.assertEqual(proj["data_sources"]["orca_worktrees"]["status"], "UNKNOWN")

    def test_remote_host_failure_keeps_local_worktrees_intact(self) -> None:
        anchor_path = self.root / "00-NORTH-STAR.md"
        anchor_path.write_text(SAMPLE_NORTH_STAR, encoding="utf-8")

        def mock_runner(argv, timeout, cwd):
            cmd = " ".join(argv)
            if "orca bot item list" in cmd:
                return precheck.CommandResult(True, 0, json.dumps({"ok": True, "result": {"items": [], "counts": {}}}), "")
            if "orca bot work list" in cmd:
                return precheck.CommandResult(True, 0, json.dumps({"ok": True, "result": {"items": []}}), "")
            if "orca worktree list" in cmd and "--environment ufo" in cmd:
                return precheck.CommandResult(False, 124, "", "", "timeout after 8.0s")
            if "orca worktree list" in cmd:
                payload = {
                    "ok": True,
                    "result": {
                        "worktrees": [
                            {
                                "hostId": "local",
                                "projectId": "github:huakunshen/demo",
                                "path": "/dev/demo",
                                "branch": "refs/heads/main",
                                "isMainWorktree": True,
                                "isArchived": False,
                            }
                        ],
                        "hostScope": {
                            "hostIds": ["local"],
                            "omittedHostSelectors": [{"hostId": "rt:1", "selector": "--environment ufo"}],
                        },
                    },
                }
                return precheck.CommandResult(True, 0, json.dumps(payload), "")
            if "gh pr list" in cmd:
                return precheck.CommandResult(True, 0, "[]", "")
            return precheck.CommandResult(False, 1, "", "", "unexpected")

        code, out, _ = precheck.run_cli(["--analyze", "--json", str(anchor_path), "--now", NOW_ISO], runner=mock_runner)
        self.assertEqual(code, 0)
        proj = json.loads(out)["projects"][0]
        self.assertEqual(proj["data_sources"]["orca_worktrees"]["status"], "OK")
        self.assertIn("UNKNOWN", proj["data_sources"]["orca_worktrees"]["remote_hosts"]["ufo"])

    def test_cross_bot_work_fallback_uses_worktree_ps(self) -> None:
        anchor_path = self.root / "00-NORTH-STAR.md"
        anchor_path.write_text(SAMPLE_NORTH_STAR, encoding="utf-8")

        def mock_runner(argv, timeout, cwd):
            cmd = " ".join(argv)
            if "bot item list" in cmd:
                return precheck.CommandResult(True, 0, json.dumps({"ok": True, "result": {"items": [], "counts": {}}}), "")
            if "bot work list" in cmd:
                return precheck.CommandResult(
                    True, 0, json.dumps({"ok": False, "error": {"code": "invalid_argument", "message": "A bot can reach only its own work."}}), ""
                )
            if "worktree list" in cmd:
                return precheck.CommandResult(True, 0, json.dumps({"ok": True, "result": {"worktrees": []}}), "")
            if "worktree ps" in cmd:
                payload = {
                    "ok": True,
                    "result": {
                        "worktrees": [
                            {
                                "bot": "Demo Dev",
                                "botHome": True,
                                "status": "working",
                                "path": "/bots/demo-dev",
                                "agents": [{"state": "working", "taskTitle": "Home chat"}],
                            },
                            {
                                "bot": "Demo Dev",
                                "botHome": False,
                                "worktreeInstanceId": "wt-1",
                                "hostId": "local",
                                "status": "working",
                                "path": "/ws/demo/item10",
                                "linkedItems": [{"number": 10}],
                                "agents": [
                                    {
                                        "orcaSessionId": "sess-1",
                                        "state": "working",
                                        "taskTitle": "Build P0 feature",
                                        "stateStartedAt": epoch_ms_hours_ago(1),
                                    }
                                ],
                            },
                        ]
                    },
                }
                return precheck.CommandResult(True, 0, json.dumps(payload), "")
            if "gh pr list" in cmd:
                return precheck.CommandResult(True, 0, "[]", "")
            return precheck.CommandResult(False, 1, "", "", "unexpected")

        code, out, _ = precheck.run_cli(["--analyze", "--json", str(anchor_path), "--now", NOW_ISO], runner=mock_runner)
        self.assertEqual(code, 0)
        proj = json.loads(out)["projects"][0]
        self.assertEqual(proj["data_sources"]["orca_work"]["status"], "OK")
        self.assertIn("worktree ps fallback", proj["data_sources"]["orca_work"]["detail"])
        self.assertEqual(proj["metrics"]["live_workers_count"], 1)
        self.assertEqual(proj["metrics"]["p0_live_workers_count"], 1)

    def test_composition_root_bloat_against_real_temp_git_repo(self) -> None:
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
        comp = repo / "src" / "root.ts"
        comp.parent.mkdir(parents=True)
        comp.write_text("export function boot() {\n  registerAction('ping');\n}\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

        # Create feature branch adding a new handler to the frozen monolith
        subprocess.run(["git", "checkout", "-b", "feat/bloat"], cwd=repo, check=True, capture_output=True)
        comp.write_text(
            "export function boot() {\n  registerAction('ping');\n  registerAction('extra');\n}\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add extra handler"], cwd=repo, check=True, capture_output=True)

        anchor_path = self.root / "00-NORTH-STAR.md"
        anchor_path.write_text(
            f"""---
project: "Monolith"
repo: "org/monolith"
main_branch: "main"
local_repo_path: "{repo}"
composition_root_guards:
  - path: "src/root.ts"
    base_ref: "main"
    pattern: "registerAction\\\\("
    max_added_matches: 0
---
""",
            encoding="utf-8",
        )

        # Only let git commands run live; return empty for gh
        def hybrid_runner(argv, timeout, cwd):
            if argv[0] == "git":
                return precheck.default_command_runner(argv, timeout, cwd)
            if argv[0] == "gh":
                return precheck.CommandResult(True, 0, "[]", "")
            return precheck.CommandResult(False, 127, "", "", "stubbed")

        code, out, _ = precheck.run_cli(["--precheck", str(anchor_path), "--now", NOW_ISO], runner=hybrid_runner)
        self.assertEqual(code, 0)
        proj = json.loads(out)["projects"][0]
        codes = [a["code"] for a in proj["anomalies"]]
        self.assertIn("composition_root_bloat", codes)
        hit = next(a for a in proj["anomalies"] if a["code"] == "composition_root_bloat")
        self.assertEqual(hit["measured"], 1)

    def test_scan_dir_discovers_multiple_projects(self) -> None:
        proj_a = self.root / "projects" / "Alpha"
        proj_b = self.root / "projects" / "Beta"
        proj_a.mkdir(parents=True)
        proj_b.mkdir(parents=True)
        (proj_a / "00-NORTH-STAR.md").write_text(
            SAMPLE_NORTH_STAR.replace("Demo Project", "Alpha").replace("NS-demo", "NS-alpha"), encoding="utf-8"
        )
        (proj_b / "00-NORTH-STAR.md").write_text(
            SAMPLE_NORTH_STAR.replace("Demo Project", "Beta").replace("NS-demo", "NS-beta"), encoding="utf-8"
        )

        bad_beta = healthy_snapshot()
        bad_beta["open_prs"][0]["reviewDecision"] = "APPROVED"
        bad_beta["open_prs"][0]["updatedAt"] = iso_hours_ago(36)
        fixture = self.root / "multi.json"
        fixture.write_text(
            json.dumps({"projects": {"Alpha": healthy_snapshot(), "Beta": bad_beta}}),
            encoding="utf-8",
        )

        code, out, _ = precheck.run_cli(
            ["--precheck", "--scan-dir", str(self.root / "projects"), "--fixture", str(fixture), "--now", NOW_ISO]
        )
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(len(report["projects"]), 2)
        by_name = {p["project"]: p["status"] for p in report["projects"]}
        self.assertEqual(by_name, {"Alpha": "HEALTHY", "Beta": "ANOMALY"})

    def test_subprocess_real_exit_codes_0_1_2(self) -> None:
        script = str(ROOT / "scripts" / "precheck.py")
        anchor_path = self.root / "00-NORTH-STAR.md"
        anchor_path.write_text(SAMPLE_NORTH_STAR, encoding="utf-8")

        healthy_fix = self.root / "healthy.json"
        healthy_fix.write_text(json.dumps(healthy_snapshot()), encoding="utf-8")

        bad_snap = healthy_snapshot()
        bad_snap["open_prs"][0]["reviewDecision"] = "APPROVED"
        bad_snap["open_prs"][0]["updatedAt"] = iso_hours_ago(30)
        bad_fix = self.root / "bad.json"
        bad_fix.write_text(json.dumps(bad_snap), encoding="utf-8")

        # 1. Healthy --precheck -> exit 1 (0 tokens in Orca)
        p1 = subprocess.run(
            [sys.executable, script, "--precheck", str(anchor_path), "--fixture", str(healthy_fix), "--now", NOW_ISO],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p1.returncode, 1)
        self.assertEqual(json.loads(p1.stdout)["status"], "HEALTHY")

        # 2. Anomalous --precheck -> exit 0 (wakes Orca LLM)
        p0 = subprocess.run(
            [sys.executable, script, "--precheck", str(anchor_path), "--fixture", str(bad_fix), "--now", NOW_ISO],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p0.returncode, 0)
        self.assertEqual(json.loads(p0.stdout)["total_anomalies"], 1)

        # 3. Manual --analyze (healthy) -> exit 0 with Markdown
        pa = subprocess.run(
            [sys.executable, script, "--analyze", str(anchor_path), "--fixture", str(healthy_fix), "--now", NOW_ISO],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(pa.returncode, 0)
        self.assertIn("# Engineering Supervisor Report — HEALTHY", pa.stdout)

        # 4. Missing file -> exit 2 with JSON error on stderr
        p2 = subprocess.run(
            [sys.executable, script, "--precheck", str(self.root / "does-not-exist.md")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p2.returncode, 2)
        self.assertFalse(json.loads(p2.stderr)["ok"])


if __name__ == "__main__":
    unittest.main()
