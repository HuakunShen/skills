"""Behavior checks for the v2 commands: docs store, features, baseline, decisions, trace, start-here."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "devloop.py"
SPEC = importlib.util.spec_from_file_location("devloop", SCRIPT)
devloop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(devloop)

NOW = dt.datetime(2026, 12, 6, 12, 0, 0, tzinfo=dt.timezone.utc)


class V2Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.project = self.root / "proj"
        self.project.mkdir()
        self.env = {"DEV_LOOP_HOST": "hosta"}

    def tearDown(self):
        self.temp.cleanup()

    def config(self, body, where=None):
        path = where or self.project / ".dev-loop/config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 2, **body}))
        return path

    def ctx(self):
        return devloop.context(self.project, env=self.env, home=self.home)

    def init(self):
        ctx = self.ctx()
        devloop.init_docs(ctx, ROOT / "templates")
        return ctx

    def write_doc(self, path, meta, body="body\n"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(devloop.dump_front_matter(meta) + body, encoding="utf-8")
        return path


class ConfigV2Tests(V2Base):
    def test_v1_config_still_loads_and_old_stage_ids_alias(self):
        path = self.project / ".dev-loop/config.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"version": 1, "layout": {"plans": "specs"},
                                    "stage_tools": {"slice": {"name": "x"}},
                                    "instruction_sources": [{"id": "r", "kind": "text", "text": "t",
                                                             "applies_to": ["intent", "reflect", "design"]}]}))
        result = devloop.resolve(self.project, env=self.env, home=self.home)
        self.assertEqual(result["layout"]["plans"], "specs")
        self.assertIn("plan", result["stage_tools"])
        self.assertEqual(sorted(k for k, v in result["sources_by_stage"].items() if v), ["design", "intake", "patrol"])
        self.assertEqual(result["store"]["root"], str((self.project / "docs").resolve()))

    def test_v2_keys_accepted_and_bad_ones_rejected(self):
        good = self.config({"store": {"root": "notes", "areas": {"decisions": "dec"}, "sync": {"pull": None, "push": None, "by": "script"}},
                            "tracker": {"kind": "file", "uri": "TASKS.md"}, "protected_areas": ["security"]})
        devloop.load(good)
        for bad in ({"store": {"areas": {"nonsense": "x"}}}, {"store": {"sync": {"push": "git push"}}},
                    {"store": {"sync": {"by": "robot"}}}, {"version": 3}):
            path = self.root / "bad.json"
            path.write_text(json.dumps({"version": 2, **bad}))
            with self.assertRaises(devloop.ConfigError):
                devloop.load(path)

    def test_resolve_reports_origin_and_conflicts(self):
        self.config({"language": "en", "tracker": {"kind": "github_issues", "uri": "o/r"}},
                    where=self.home / ".config/dev-loop/config.json")
        self.config({"language": "zh", "asker": {"kind": "chat"}})
        result = self.ctx()
        self.assertEqual(result["language"], "en")
        self.assertTrue(result["origins"]["language"].startswith("user:"))
        self.assertTrue(result["origins"]["tracker"].startswith("user:"))
        self.assertTrue(result["origins"]["asker"].startswith("project:"))
        self.assertEqual(result["origins"]["store"], "default")
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["key"], "language")
        self.assertEqual([v["value"] for v in conflict["values"]], ["en", "zh"])

    def test_memory_is_highest_persistent_layer(self):
        mem = self.root / "MEMORY.md"
        mem.write_text("notes\n```dev-loop\n{\"language\": \"fr\", \"constraints\": [\"be brief\"], \"bogus\": 1}\n```\n")
        self.config({"language": "zh", "instruction_sources": [{"id": "mem", "kind": "memory", "uri": str(mem)}]})
        result = self.ctx()
        self.assertEqual(result["language"], "fr")
        self.assertEqual(result["constraints"], ["be brief"])
        self.assertEqual(result["origins"]["language"], "memory:mem")
        self.assertEqual([c["key"] for c in result["conflicts"]], ["language"])
        self.assertEqual([i["key"] for i in result["memory"]["ignored"]], ["bogus"])

    def test_memory_flag_and_turn_overrides(self):
        mem = self.root / "CLAUDE.md"
        mem.write_text("```dev-loop\n{\"store\": {\"root\": \"notes\"}}\n```\n")
        self.config({"store": {"root": "docs"}})
        result = devloop.context(self.project, env=self.env, home=self.home, memory=[str(mem)])
        self.assertEqual(result["store_root"], (self.project / "notes").resolve())
        result = devloop.context(self.project, env=self.env, home=self.home, memory=[str(mem)], overrides={"language": "de"})
        self.assertEqual(result["origins"]["language"], "turn")
        self.assertEqual(result["language"], "de")

    def test_reviewer_adapters_validate(self):
        devloop.load(self.config({"review": {"reviewers": [
            {"id": "web", "kind": "web-chat", "source_doc": "40-Research/reviewer-sessions.md"},
            {"id": "codex", "kind": "cli", "command": ["codex", "exec", "-"]},
            {"id": "sub", "kind": "subagent"}]}}))
        with self.assertRaises(devloop.ConfigError):
            devloop.load(self.config({"review": {"reviewers": [{"id": "x", "kind": "fax"}]}}))
        with self.assertRaises(devloop.ConfigError):
            devloop.load(self.config({"review": {"reviewers": [{"id": "x", "kind": "cli", "command": "codex exec"}]}}))

    def test_paths_by_host_and_aliases(self):
        self.config({"store": {"root": "docs", "paths_by_host": {"laptop": str(self.root / "drive")},
                               "host_aliases": {"hosta": "laptop"}}})
        ctx = self.ctx()
        self.assertEqual(ctx["store"]["host"], "laptop")
        self.assertEqual(ctx["areas"]["decisions"], (self.root / "drive" / "20-Decisions").resolve())


class ExampleConfigTests(unittest.TestCase):
    def test_every_example_config_validates_and_profiles_have_no_personal_data(self):
        for path in sorted((ROOT / "examples").rglob("*.json")):
            devloop.load(path)
        for path in (ROOT / "examples/profiles").glob("*.json"):
            text = path.read_text()
            for needle in ("/Users/", "/home/", "@gmail", "C:/Users"):
                self.assertNotIn(needle, text, path)


class InitDocsTests(V2Base):
    def test_init_docs_creates_layout_and_never_overwrites(self):
        ctx = self.ctx()
        first = devloop.init_docs(ctx, ROOT / "templates")
        docs = self.project / "docs"
        for name in ("README.md", "10-Requirements/README.md", "10-Requirements/PRD.md", "20-Decisions/README.md",
                     "30-Architecture/OVERVIEW.md", "40-Research/README.md", "50-Features/README.md",
                     "60-Reports/README.md", "80-Inbox/README.md", "90-Archive/README.md"):
            self.assertTrue((docs / name).is_file(), name)
        self.assertTrue((self.project / "TASKS.md").is_file())
        text = (docs / "README.md").read_text()
        self.assertNotIn("/Users/", text)
        (docs / "README.md").write_text("mine")
        second = devloop.init_docs(ctx, ROOT / "templates")
        self.assertEqual((docs / "README.md").read_text(), "mine")
        self.assertFalse([a for a in second["actions"] if "write" in a or "mkdir" in a])
        self.assertTrue(first["actions"])

    def test_init_docs_dry_run_writes_nothing(self):
        devloop.init_docs(self.ctx(), ROOT / "templates", dry_run=True)
        self.assertEqual([p for p in self.project.iterdir() if p.name != ".dev-loop"], [])


class StorageTests(V2Base):
    def test_ids_are_date_slug_random(self):
        fid = devloop.new_id("DEC", "Token revocation: 30 days!", NOW, "a1b2")
        self.assertEqual(fid, "DEC-20261206-token-revocation-30-days-a1b2")
        self.assertRegex(devloop.new_id("F", "x", NOW), r"^F-20261206-x-[0-9a-f]{4}$")

    def test_front_matter_round_trip(self):
        meta = {"type": "decision", "id": "DEC-1", "area": ["security", "pairing"], "supersedes": [], "review_by": None}
        parsed, body = devloop.parse_front_matter(devloop.dump_front_matter(meta) + "## Q\n")
        self.assertEqual(parsed, meta)
        self.assertEqual(body, "## Q\n")
        block, _ = devloop.parse_front_matter("---\ntype: x  # comment\nreqs:\n  - REQ-A-1\n  - REQ-A-2\n---\nb")
        self.assertEqual(block, {"type": "x", "reqs": ["REQ-A-1", "REQ-A-2"]})

    def test_atomic_exclusive_write_refuses_existing(self):
        path = self.root / "a.md"
        devloop.atomic_write(path, "one", exclusive=True)
        with self.assertRaises(devloop.ConfigError):
            devloop.atomic_write(path, "two", exclusive=True)
        devloop.atomic_write(path, "three")
        self.assertEqual(path.read_text(), "three")
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_file()), ["a.md"])

    def test_store_check_reports_areas_conflicts_and_canary(self):
        ctx = self.init()
        (ctx["areas"]["decisions"] / "DEC-x (1).md").write_text("dup")
        (ctx["areas"]["features"] / "notes conflicted copy.md").write_text("dup")
        result = devloop.store_check(ctx, now=NOW)
        self.assertTrue(result["areas"]["decisions"]["writable"])
        self.assertEqual(len(result["conflict_copies"]), 2)
        self.assertEqual(result["canary"]["state"], "missing")
        self.assertFalse(result["ok"])
        devloop.store_check(ctx, write_canary=True, now=NOW)
        later = devloop.store_check(ctx, now=NOW + dt.timedelta(minutes=30))
        self.assertEqual(later["canary"]["state"], "stale")
        fresh = devloop.store_check(ctx, now=NOW + dt.timedelta(minutes=5))
        self.assertEqual(fresh["canary"]["state"], "fresh")

    def test_store_sync_runs_argv_hook_in_root(self):
        self.config({"store": {"sync": {"pull": [sys.executable, "-c", "open('pulled','w').write('y')"], "push": None, "by": "script"}}})
        ctx = self.init()
        result = devloop.store_sync(ctx, "pull")
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue((ctx["store_root"] / "pulled").is_file())
        self.assertEqual(devloop.store_sync(ctx, "push")["skipped"], "no push hook")

    def test_generated_files_refused_off_coordinator(self):
        self.config({"coordinator": "otherhost"})
        ctx = self.init()
        with self.assertRaises(devloop.ConfigError):
            devloop.start_here(ctx, now=NOW)


class FeatureTests(V2Base):
    def test_feature_new_creates_dir_events_and_status_replays(self):
        ctx = self.init()
        made = devloop.feature_new(ctx, "Pointer speed by physical size", area=["input"], words="make it feel the same", now=NOW, rand="abcd")
        fid = made["id"]
        self.assertEqual(fid, "F-20261206-pointer-speed-by-physical-size-abcd")
        fdir = ctx["areas"]["features"] / fid
        self.assertTrue((fdir / "00-brief.md").is_file())
        self.assertIn("make it feel the same", (fdir / "00-brief.md").read_text())
        self.assertEqual(made["brief_problems"], [])
        self.assertEqual(len(list((fdir / "events").glob("*.json"))), 1)
        devloop.feature_event(ctx, fid, "stage", stage="slice", now=NOW + dt.timedelta(seconds=1), rand="0001")
        devloop.feature_event(ctx, fid, "slice", slice="s1", status="ready", now=NOW + dt.timedelta(seconds=2), rand="0002")
        devloop.feature_event(ctx, fid, "slice", slice="s2", status="ready", blocked_by=["DEC-x"], now=NOW + dt.timedelta(seconds=3), rand="0003")
        state = devloop.feature_status(ctx, fid)
        self.assertEqual(state["stage"], "plan")
        self.assertEqual(state["seq"], 4)
        self.assertEqual(state["ready_slices"], ["s1"])
        cache = json.loads((fdir / "feature.json").read_text())
        self.assertEqual(cache["seq"], 4)
        self.assertEqual(cache["writer"], "hosta")

    def test_intake_gate_needs_words_and_reference_locations(self):
        ctx = self.init()
        bare = devloop.feature_new(ctx, "bare", now=NOW, rand="0001")
        self.assertEqual(bare["brief_problems"], ["owner's words not recorded"])
        with self.assertRaises(devloop.ConfigError):
            devloop.feature_event(ctx, bare["id"], "stage", stage="design", now=NOW, rand="0002")
        refs = devloop.feature_new(ctx, "refs", words="copy oink", references=["oink repo=https://example.com/oink@abc", "design pack="],
                                   now=NOW, rand="0003")
        self.assertEqual(refs["brief_problems"], ["reference without an exact location: design pack"])
        good = devloop.feature_new(ctx, "good", words="w", references=["chat=https://chat.example/c/1"], now=NOW, rand="0004")
        self.assertEqual(good["brief_problems"], [])
        devloop.feature_event(ctx, good["id"], "stage", stage="design", now=NOW, rand="0005")
        devloop.feature_event(ctx, bare["id"], "stage", stage="design", now=NOW, rand="0006", force=True)

    def test_status_refuses_to_overwrite_newer_cache(self):
        ctx = self.init()
        fid = devloop.feature_new(ctx, "x", now=NOW, rand="0000")["id"]
        cache = ctx["areas"]["features"] / fid / "feature.json"
        cache.write_text(json.dumps({"seq": 9}))
        with self.assertRaises(devloop.ConfigError):
            devloop.feature_status(ctx, fid)
        self.assertEqual(devloop.feature_status(ctx, fid, write=False)["seq"], 1)

    def test_replay_lifecycle_and_next_step(self):
        events = [{"type": "created", "id": "F-1", "title": "t", "kind": "bug", "at": "1"},
                  {"type": "stage", "stage": "implement", "at": "2"}]
        state = devloop.replay(events)
        self.assertEqual(state["next"], "verify")
        state = devloop.replay(events + [{"type": "paused", "note": "quota", "at": "3"}])
        self.assertEqual(state["status"], "paused")
        state = devloop.replay(events + [{"type": "abandoned", "note": "dropped", "at": "3"}])
        self.assertEqual(state["status"], "abandoned")
        self.assertIsNone(state["next"])
        with self.assertRaises(devloop.ConfigError):
            devloop.replay(events + [{"type": "stage", "stage": "nope", "at": "4"}])

    def test_status_lists_all_features(self):
        ctx = self.init()
        devloop.feature_new(ctx, "one", now=NOW, rand="0001")
        devloop.feature_new(ctx, "two", now=NOW, rand="0002")
        listing = devloop.feature_status(ctx)
        self.assertEqual(len(listing["features"]), 2)


class DecisionTests(V2Base):
    def test_decision_add_and_index(self):
        ctx = self.init()
        one = devloop.decision_add(ctx, "Token revocation window", decided_by="owner", stop="hard", status="accepted",
                                   area=["security"], question="How long?", decision="30 days", now=NOW, rand="aaaa")
        two = devloop.decision_add(ctx, "Revocation window v2", decided_by="owner", stop="hard", status="accepted",
                                   area=["security"], supersedes=[one["id"]], review_by="2026-12-01", now=NOW, rand="bbbb")
        meta, body = devloop.parse_front_matter(Path(two["path"]).read_text())
        self.assertEqual(meta["supersedes"], [one["id"]])
        self.assertEqual(meta["decided_by"], "owner")
        soft = devloop.decision_add(ctx, "Default timeout", stop="soft", basis="recommendation", now=NOW, rand="cccc")
        soft_meta, _ = devloop.parse_front_matter(Path(soft["path"]).read_text())
        self.assertEqual((soft_meta["decided_by"], soft_meta["status"], soft_meta["basis"]), ("agent", "proposed-default", "recommendation"))
        self.assertIn("## Question", body)
        index = devloop.decision_index(ctx, now=NOW)
        text = (ctx["areas"]["decisions"] / "INDEX.md").read_text()
        self.assertIn(two["id"], text)
        self.assertEqual(index["due"], [two["id"]])
        self.assertIn(one["id"], index["superseded"])
        self.assertIn("generated_by: hosta", text)

    def test_awkward_titles_survive_front_matter(self):
        ctx = self.init()
        for title in ("[draft] Pairing: QR # 2", "Fix #12: \"quoted\""):
            made = devloop.decision_add(ctx, title, now=NOW)
            text = Path(made["path"]).read_text()
            meta, _ = devloop.parse_front_matter(text)
            self.assertEqual(meta["title"], title)
            self.assertNotRegex(text, r"[ \t]+\n")

    def test_decision_rejects_bad_level(self):
        ctx = self.init()
        with self.assertRaises(devloop.ConfigError):
            devloop.decision_add(ctx, "x", decided_by="boss", now=NOW)
        with self.assertRaises(devloop.ConfigError):
            devloop.decision_add(ctx, "x", stop="maybe", now=NOW)


class BaselineTests(V2Base):
    def seed(self):
        ctx = self.init()
        self.dec = devloop.decision_add(ctx, "Pairing uses QR", decided_by="owner", stop="hard", status="accepted",
                                        area=["pairing"], now=NOW, rand="1111")["id"]
        devloop.decision_add(ctx, "Draft idea", decided_by="agent", status="proposed", area=["pairing"], now=NOW, rand="2222")
        self.write_doc(ctx["areas"]["requirements"] / "reqs" / "REQ-PAIR-001.md",
                       {"type": "requirement", "id": "REQ-PAIR-001", "status": "accepted", "priority": "must", "area": ["pairing"]})
        self.write_doc(ctx["areas"]["research"] / "pairing-survey.md",
                       {"type": "research", "id": "RES-pairing", "status": "draft", "area": ["pairing"]})
        self.write_doc(ctx["areas"]["requirements"] / "reqs" / "REQ-UI-001.md",
                       {"type": "requirement", "id": "REQ-UI-001", "status": "accepted", "area": ["ui"]})
        (ctx["store_root"] / "legacy-index.jsonl").write_text(json.dumps(
            {"path": "old/adr-7.md", "id": "ADR-0007", "type": "adr", "status": "final", "status_source": "ai", "area": ["pairing"]}) + "\n")
        self.fid = devloop.feature_new(ctx, "Pair over LAN", area=["pairing"], now=NOW, rand="ffff")["id"]
        return ctx

    def test_baseline_tiers(self):
        ctx = self.seed()
        result = devloop.baseline(ctx, self.fid, now=NOW)
        self.assertEqual(sorted(result["must"]), sorted([self.dec, "REQ-PAIR-001"]))
        self.assertIn("RES-pairing", result["reference"])
        self.assertIn("ADR-0007", result["reference"])
        self.assertNotIn("REQ-UI-001", result["must"] + result["reference"])
        self.assertIn("pairing", result["protected_hit"])
        meta, _ = devloop.parse_front_matter((ctx["areas"]["features"] / self.fid / "baseline.md").read_text())
        self.assertEqual(sorted(meta["must"]), sorted(result["must"]))

    def test_baseline_limit_moves_overflow(self):
        ctx = self.seed()
        result = devloop.baseline(ctx, self.fid, limit=1, now=NOW)
        self.assertEqual(len(result["must"]), 1)
        self.assertEqual(len(result["overflow"]), 1)

    def design(self, ctx, rows):
        table = "| ID | Disposition | Reason |\n|---|---|---|\n" + "".join(f"| {r} |\n" for r in rows)
        path = ctx["areas"]["features"] / self.fid / "design.md"
        path.write_text(f"---\ntype: design\nstatus: draft\n---\n# D\n\n## Conflicts and supersessions\n\n{table}\n## Slices\n| {self.dec} | keep | mentioned outside the table |\n")

    def test_baseline_check_passes_when_covered(self):
        ctx = self.seed()
        devloop.baseline(ctx, self.fid, now=NOW)
        self.design(ctx, [f"{self.dec} | keep | still true", "REQ-PAIR-001 | extend | adds LAN"])
        result = devloop.baseline_check(ctx, self.fid)
        self.assertTrue(result["ok"], result)

    def test_baseline_check_negative_control(self):
        ctx = self.seed()
        devloop.baseline(ctx, self.fid, now=NOW)
        self.design(ctx, ["REQ-PAIR-001 | extend | adds LAN"])
        result = devloop.baseline_check(ctx, self.fid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing"], [self.dec])

    def test_supersede_needs_new_decision_and_undisposed_rows_fail(self):
        ctx = self.seed()
        devloop.baseline(ctx, self.fid, now=NOW)
        self.design(ctx, [f"{self.dec} | supersede | QR too slow", "REQ-PAIR-001 | ? | hmm"])
        result = devloop.baseline_check(ctx, self.fid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["supersede_without_decision"], [self.dec])
        self.assertEqual(result["undisposed"], ["REQ-PAIR-001"])
        self.design(ctx, [f"{self.dec} | supersede by DEC-20261206-lan-pair-9999 | QR too slow", "REQ-PAIR-001 | keep | ok"])
        self.assertTrue(devloop.baseline_check(ctx, self.fid)["ok"])

    def test_two_features_superseding_same_decision_warn(self):
        ctx = self.seed()
        devloop.baseline(ctx, self.fid, now=NOW)
        self.design(ctx, [f"{self.dec} | supersede by DEC-20261206-a-0001 | r", "REQ-PAIR-001 | keep | ok"])
        other = devloop.feature_new(ctx, "Other", area=["pairing"], now=NOW, rand="eeee")["id"]
        (ctx["areas"]["features"] / other / "design.md").write_text(
            f"# O\n## 冲突与取代\n| {self.dec} | 取代 DEC-20261206-b-0002 | r |\n")
        result = devloop.baseline_check(ctx, self.fid)
        self.assertTrue(result["ok"])
        self.assertEqual(result["warnings"][0]["also_superseded_by"], [other])

    def test_baseline_check_without_baseline_errors(self):
        ctx = self.seed()
        with self.assertRaises(devloop.ConfigError):
            devloop.baseline_check(ctx, self.fid)


class TraceAndStartHereTests(V2Base):
    def test_req_trace_gaps_toc_and_manifest(self):
        ctx = self.init()
        reqs = ctx["areas"]["requirements"]
        self.write_doc(reqs / "reqs" / "REQ-A-001.md", {"type": "requirement", "id": "REQ-A-001", "status": "accepted", "priority": "must", "title": "Fast"})
        self.write_doc(reqs / "reqs" / "REQ-A-002.md", {"type": "requirement", "id": "REQ-A-002", "status": "accepted", "priority": "must", "title": "Safe"})
        self.write_doc(reqs / "stories" / "US-001.md", {"type": "story", "id": "US-001", "status": "accepted", "reqs": ["REQ-A-001"]})
        fid = devloop.feature_new(ctx, "speed", reqs=["REQ-A-001"], now=NOW, rand="0101")["id"]
        lost = devloop.feature_new(ctx, "no basis", now=NOW, rand="0202")["id"]
        result = devloop.req_trace(ctx, now=NOW)
        self.assertEqual(result["must_without_feature"], ["REQ-A-002"])
        self.assertEqual(result["features_without_reqs"], [lost])
        text = (reqs / "TRACEABILITY.md").read_text()
        self.assertIn(fid, text)
        prd = (reqs / "PRD.md").read_text()
        self.assertIn("REQ-A-002", prd)
        self.assertGreaterEqual(len(result["changed"]), 3)
        self.assertEqual(devloop.req_trace(ctx, now=NOW)["changed"], [])

    def test_start_here_lists_reading_order_features_and_decisions(self):
        ctx = self.init()
        fid = devloop.feature_new(ctx, "speed", now=NOW, rand="0101")["id"]
        dec = devloop.decision_add(ctx, "Ask daily", decided_by="owner", stop="hard", status="proposed", now=NOW, rand="0303")["id"]
        devloop.start_here(ctx, now=NOW)
        text = (ctx["store_root"] / "00-START-HERE.md").read_text()
        for needle in (fid, dec, "30-Architecture/OVERVIEW.md", "10-Requirements/PRD.md", "Reading order"):
            self.assertIn(needle, text)


class CliTests(V2Base):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), "DEV_LOOP_HOST": "hosta"})

    def test_every_command_has_help(self):
        commands = [[], ["resolve"], ["validate"], ["init"], ["discover"], ["scaffold"], ["preflight"], ["init-docs"],
                    ["feature"], ["feature", "new"], ["feature", "status"], ["feature", "event"], ["baseline"],
                    ["decision"], ["decision", "add"], ["decision", "index"], ["req"], ["req", "trace"],
                    ["start-here"], ["store"], ["store", "check"], ["store", "pull"], ["store", "push"]]
        for cmd in commands:
            done = self.run_cli(*cmd, "--help")
            self.assertEqual(done.returncode, 0, (cmd, done.stderr))
            self.assertIn("usage", done.stdout)

    def test_cli_end_to_end_with_failing_check(self):
        p = ["--project", str(self.project)]
        self.assertEqual(self.run_cli("init-docs", *p).returncode, 0)
        dec = json.loads(self.run_cli("decision", "add", *p, "--title", "QR pairing", "--decided-by", "owner", "--stop", "hard",
                                      "--status", "accepted", "--area", "pairing").stdout)["id"]
        fid = json.loads(self.run_cli("feature", "new", *p, "--title", "LAN pair", "--area", "pairing").stdout)["id"]
        self.assertEqual(self.run_cli("baseline", *p, fid).returncode, 0)
        design = self.project / "docs/50-Features" / fid / "design.md"
        design.write_text("# D\n## Conflicts and supersessions\n| ID | Disposition |\n|---|---|\n")
        failed = self.run_cli("baseline", *p, "check", fid)
        self.assertEqual(failed.returncode, 1)
        self.assertIn(dec, json.loads(failed.stdout)["missing"])
        design.write_text(f"# D\n## Conflicts and supersessions\n| {dec} | keep |\n")
        self.assertEqual(self.run_cli("baseline", *p, "check", fid).returncode, 0)
        self.assertEqual(self.run_cli("start-here", *p).returncode, 0)
        resolved = json.loads(self.run_cli("resolve", *p).stdout)
        self.assertIn("origins", resolved)


if __name__ == "__main__":
    unittest.main()


class ReviewFixTests(V2Base):
    """Regressions from the 2026-12-06 implementation review (P1-1, P2-1..P2-6, P3-1, P3-2, P3-6)."""

    def two_decisions(self):
        ctx = self.init()
        a = devloop.decision_add(ctx, "A", decided_by="owner", stop="hard", status="accepted", area=["pairing"], now=NOW, rand="aaaa")["id"]
        b = devloop.decision_add(ctx, "B", decided_by="owner", stop="hard", status="accepted", area=["pairing"], now=NOW, rand="bbbb")["id"]
        fid = devloop.feature_new(ctx, "F", area=["pairing"], words="w", now=NOW, rand="ffff")["id"]
        devloop.baseline(ctx, fid, now=NOW)
        return ctx, a, b, fid

    def design(self, ctx, fid, rows):
        table = "| ID | Disposition | Reason |\n|---|---|---|\n" + "".join(f"| {r} |\n" for r in rows)
        (ctx["areas"]["features"] / fid / "design.md").write_text(f"# D\n## Conflicts and supersessions\n{table}")

    def test_id_mentioned_in_another_row_is_not_covered(self):
        ctx, a, b, fid = self.two_decisions()
        self.design(ctx, fid, [f"{b} | supersede by {a} | merged"])
        result = devloop.baseline_check(ctx, fid)
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing"], [a])
        self.assertEqual(result["supersede_without_decision"], [b])

    def test_reason_column_words_do_not_set_disposition(self):
        ctx, a, b, fid = self.two_decisions()
        self.design(ctx, fid, [f"{a} | keep | not superseded by anything newer", f"{b} | extend | keep it"])
        self.assertTrue(devloop.baseline_check(ctx, fid)["ok"])
        self.design(ctx, fid, [f"{a} | n/a | we will keep it", f"{b} | extend | x"])
        self.assertEqual(devloop.baseline_check(ctx, fid)["undisposed"], [a])

    def test_bom_header_is_read_and_headerless_files_reported(self):
        ctx = self.init()
        path = ctx["areas"]["decisions"] / "DEC-20261206-bom-0001.md"
        path.write_text("﻿" + devloop.dump_front_matter({"type": "decision", "id": "DEC-20261206-bom-0001",
                                                              "status": "accepted", "area": ["pairing"]}), encoding="utf-8")
        (ctx["areas"]["decisions"] / "broken.md").write_text("---\ntitle: no type\n---\nx")
        fid = devloop.feature_new(ctx, "F", area=["pairing"], words="w", now=NOW, rand="ffff")["id"]
        self.assertIn("DEC-20261206-bom-0001", devloop.baseline(ctx, fid, now=NOW)["must"])
        self.assertEqual(devloop.store_check(ctx, now=NOW)["headerless"], ["20-Decisions/broken.md"])

    def test_status_is_read_only_off_coordinator(self):
        self.config({"coordinator": "otherhost"})
        ctx = self.init()
        fid = devloop.feature_new(ctx, "F", words="w", now=NOW, rand="0001")["id"]
        state = devloop.feature_status(ctx, fid)
        self.assertFalse(state["cache_written"])
        self.assertFalse((ctx["areas"]["features"] / fid / "feature.json").exists())
        result = devloop.baseline(ctx, fid, now=NOW)
        self.assertFalse(result["written"])

    def test_proposed_superseder_does_not_retire_owner_decision(self):
        ctx = self.init()
        owner = devloop.decision_add(ctx, "Owner rule", decided_by="owner", status="accepted", now=NOW, rand="0001")["id"]
        devloop.decision_add(ctx, "Agent idea", stop="soft", supersedes=[owner], now=NOW, rand="0002")
        index = devloop.decision_index(ctx, now=NOW)
        self.assertNotIn(owner, index["superseded"])
        self.assertEqual(index["pending_supersession"][0]["target"], owner)
        self.assertTrue(index["pending_supersession"][0]["overturns_owner_without_hard_stop"])

    def test_turn_override_is_not_a_conflict_and_bad_store_override_fails(self):
        self.config({"language": "zh"})
        result = devloop.context(self.project, env=self.env, home=self.home, overrides={"language": "en"})
        self.assertEqual(result["conflicts"], [])
        with self.assertRaises(devloop.ConfigError):
            devloop.context(self.project, env=self.env, home=self.home, overrides={"store": {"sync": {"pull": "git pull"}}})
        with self.assertRaises(devloop.ConfigError):
            devloop.context(self.project, env=self.env, home=self.home, overrides={"store": "notjson"})

    def test_unknown_keys_are_reported(self):
        self.config({"stroe": {}, "bogus_key": 1})
        self.assertEqual(self.ctx()["unknown_keys"], ["bogus_key", "stroe"])

    def test_free_text_memory_mentions_are_flagged(self):
        mem = self.root / "MEMORY.md"
        mem.write_text("- when using dev-loop, ask questions in Slack\n- unrelated\n- dev-loop reports in zh\n")
        result = devloop.context(self.project, env=self.env, home=self.home, memory=[str(mem)])
        self.assertEqual(result["memory"]["sources"][0]["free_text_mentions"], 2)

    def test_feature_new_creates_reviews_dir(self):
        ctx = self.init()
        fid = devloop.feature_new(ctx, "F", words="w", now=NOW, rand="0001")["id"]
        self.assertTrue((ctx["areas"]["features"] / fid / "reviews").is_dir())

    def test_bad_inputs_give_json_errors_not_tracebacks(self):
        ctx = self.init()
        fid = devloop.feature_new(ctx, "F", words="w", now=NOW, rand="0001")["id"]
        (ctx["areas"]["features"] / fid / "events" / "99999999T000000000000Z-x-0000.json").write_text("[1, 2]")
        with self.assertRaises(devloop.ConfigError):
            devloop.feature_status(ctx, fid, write=False)
        (ctx["store_root"] / "legacy-index.jsonl").write_text("{not json\n")
        with self.assertRaises(devloop.ConfigError):
            devloop.collect_docs(ctx)

    def test_cli_errors_exit_2_with_json(self):
        p = ["--project", str(self.project)]
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True,
                                        env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), "DEV_LOOP_HOST": "hosta"})
        run("init-docs", *p)
        fid = json.loads(run("feature", "new", *p, "--title", "F", "--words", "w").stdout)["id"]
        for args in (("feature", "event", *p, fid, "--type", "metric", "--metric", "tokens=abc"),
                     ("resolve", *p, "--set", "store=notjson")):
            done = run(*args)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn("error", json.loads(done.stderr))
            self.assertNotIn("Traceback", done.stderr)


class PilotFixRegressionTests(V2Base):
    def test_empty_baseline_fails_unless_no_baseline_declared(self):
        ctx = self.init()
        fid = devloop.feature_new(ctx, "Empty", area=["fresh"], words="w", now=NOW, rand="1001")["id"]
        base = devloop.baseline(ctx, fid, now=NOW)
        self.assertEqual(base["must"], [])
        self.assertIn("warning", base)
        (ctx["areas"]["features"] / fid / "design.md").write_text("# D\n## Conflicts and supersessions\n| ID | Disposition | Reason |\n|---|---|---|\n")
        check = devloop.baseline_check(ctx, fid)
        self.assertFalse(check["ok"])
        self.assertTrue(any("0 must-answer" in e for e in check["errors"]))

        brief_path = ctx["areas"]["features"] / fid / "00-brief.md"
        brief_path.write_text(brief_path.read_text().replace("no_baseline: false", "no_baseline: true"))
        check_ok = devloop.baseline_check(ctx, fid)
        self.assertTrue(check_ok["ok"], check_ok)
        self.assertTrue(check_ok["no_baseline"])

    def test_brief_named_non_accepted_req_enters_must(self):
        ctx = self.init()
        reqs = ctx["areas"]["requirements"]
        self.write_doc(reqs / "REQ-FLOW-013.md", {"type": "requirement", "id": "REQ-FLOW-013", "status": "draft", "area": ["flow"]})
        self.write_doc(reqs / "REQ-FLOW-099.md", {"type": "requirement", "id": "REQ-FLOW-099", "status": "draft", "area": ["flow"]})
        fid = devloop.feature_new(ctx, "Flow", area=["flow"], reqs=["REQ-FLOW-013"], words="w", now=NOW, rand="1002")["id"]
        base = devloop.baseline(ctx, fid, now=NOW)
        self.assertIn("REQ-FLOW-013", base["must"])
        self.assertNotIn("REQ-FLOW-099", base["must"])
        self.assertIn("REQ-FLOW-099", base["reference"])

    def test_same_feature_superseder_and_superseded_dec_in_baseline(self):
        ctx = self.init()
        old = devloop.decision_add(ctx, "Old rule", decided_by="owner", stop="hard", status="accepted",
                                   area=["pairing"], now=NOW, rand="2001")["id"]
        fid = devloop.feature_new(ctx, "New pair", area=["pairing"], words="w", now=NOW, rand="2002")["id"]
        devloop.baseline(ctx, fid, now=NOW)
        # Placeholder ID in P4 passes baseline check
        design = ctx["areas"]["features"] / fid / "design.md"
        design.write_text(f"# D\n## Conflicts and supersessions\n| ID | Disposition | Reason |\n|---|---|---|\n"
                          f"| {old} | supersede by DEC-PENDING-new-rule | replaced |\n")
        self.assertTrue(devloop.baseline_check(ctx, fid)["ok"])
        # Accepted superseder created in the same feature does not false-fail baseline check
        new = devloop.decision_add(ctx, "New rule", decided_by="owner", stop="hard", status="accepted",
                                   area=["pairing"], feature=fid, supersedes=[old], now=NOW, rand="2003")["id"]
        design.write_text(f"# D\n## Conflicts and supersessions\n| ID | Disposition | Reason |\n|---|---|---|\n"
                          f"| {old} | supersede by {new} | replaced |\n")
        self.assertTrue(devloop.baseline_check(ctx, fid)["ok"])
        # Re-running baseline excludes both the superseded old DEC and the feature's own superseder
        (ctx["areas"]["features"] / fid / "00-brief.md").write_text(
            (ctx["areas"]["features"] / fid / "00-brief.md").read_text().replace("no_baseline: false", "no_baseline: true"))
        rebased = devloop.baseline(ctx, fid, now=NOW)
        self.assertNotIn(old, rebased["must"])
        self.assertNotIn(new, rebased["must"])

    def test_hard_stop_proposed_decision_answered_by_pending_and_validated(self):
        ctx = self.init()
        hard = devloop.decision_add(ctx, "Wire break", stop="hard", area=["wire-protocol"], now=NOW, rand="3001")
        meta, _ = devloop.parse_front_matter(Path(hard["path"]).read_text())
        self.assertEqual(meta["status"], "proposed")
        self.assertEqual(meta["answered_by"], "pending")
        with self.assertRaises(devloop.ConfigError):
            devloop.decision_add(ctx, "Bad", stop="hard", status="proposed", answered_by="agent", now=NOW, rand="3002")
        empty = devloop.decision_add(ctx, "Empty answered_by", stop="hard", status="proposed", answered_by="", now=NOW, rand="3003")
        meta2, _ = devloop.parse_front_matter(Path(empty["path"]).read_text())
        self.assertIsNone(meta2["answered_by"])

    def test_user_config_projects_override_and_top_level_store_warning(self):
        self.config({"store": {"root": str(self.root / "global-store")},
                     "projects": {self.project.name: {"store": {"root": str(self.root / "repo-store")}}}},
                    where=self.home / ".config/dev-loop/config.json")
        res_match = devloop.resolve(self.project, env=self.env, home=self.home)
        self.assertEqual(res_match["store"]["root"], str((self.root / "repo-store").resolve()))
        self.assertEqual(res_match["warnings"], [])

        other_proj = self.root / "other-proj"
        other_proj.mkdir()
        res_other = devloop.resolve(other_proj, env=self.env, home=self.home)
        self.assertEqual(res_other["store"]["root"], str((self.root / "global-store").resolve()))
        self.assertTrue(any("top-level 'store'" in w for w in res_other["warnings"]))

    def test_feature_writer_allows_feature_writes_off_store_coordinator(self):
        self.config({"coordinator": "hosta", "store": {"root": "docs"}})
        ctx_a = self.ctx()
        devloop.init_docs(ctx_a, ROOT / "templates")
        fid = devloop.feature_new(ctx_a, "Delegated", area=["ui"], writer="hostb", words="w", now=NOW, rand="4001")["id"]
        ctx_b = devloop.context(self.project, env={**self.env, "DEV_LOOP_HOST": "hostb"}, home=self.home)
        status_b = devloop.feature_status(ctx_b, fid, now=NOW)
        self.assertTrue(status_b["cache_written"])
        self.assertTrue((ctx_b["areas"]["features"] / fid / "feature.json").is_file())
        base_b = devloop.baseline(ctx_b, fid, now=NOW)
        self.assertTrue(base_b["written"])
        with self.assertRaises(devloop.ConfigError):
            devloop.decision_index(ctx_b, now=NOW)

    def test_baseline_check_cli_accepts_options_in_any_order(self):
        run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True,
                                        env={"PATH": "/usr/bin:/bin", "HOME": str(self.home), "DEV_LOOP_HOST": "hosta"})
        p = ["--project", str(self.project)]
        run("init-docs", *p)
        fid = json.loads(run("feature", "new", *p, "--title", "F", "--area", "pairing", "--words", "w").stdout)["id"]
        dec = json.loads(run("decision", "add", *p, "--title", "D", "--decided-by", "owner", "--area", "pairing").stdout)["id"]
        run("baseline", *p, fid)
        (self.project / "docs/50-Features" / fid / "design.md").write_text(
            f"# D\n## Conflicts and supersessions\n| ID | Disposition | Reason |\n|---|---|---|\n| {dec} | keep | ok |\n")
        for args in (("baseline", "check", *p, fid),
                     ("baseline", *p, "check", fid),
                     ("baseline", "check", fid, *p)):
            done = run(*args)
            self.assertEqual(done.returncode, 0, f"{args}: {done.stderr} {done.stdout}")
