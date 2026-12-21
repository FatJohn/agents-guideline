"""Synthetic, local-only cases for graph-explore."""
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/graph-explore.py"
SPEC = importlib.util.spec_from_file_location("explore", SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def git(root, *args):
    subprocess.run(["git", "-C", root, "-c", "user.name=fixture", "-c",
                    "user.email=test@example.org", "-c", "core.hooksPath=/dev/null", *args],
                   check=True, capture_output=True)


@unittest.skipUnless(os.name == "posix", "POSIX prototype")
class GraphTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "group"
        self.base = self.root / "orders"
        self.peer = self.root / "stock"
        for repo in (self.base, self.peer):
            repo.mkdir(parents=True)
            git(repo, "init", "-q")
            (repo / "app.py").write_text("original")
            git(repo, "add", ".")
            git(repo, "commit", "-qm", "fixture")
        self.topic = self.home / "topic"
        git(self.base, "worktree", "add", "--detach", str(self.topic))
        (self.topic / "app.py").write_text("branch")
        self.graph = self.root / "workspace/graphify-out/graph.json"
        self.graph.parent.mkdir(parents=True)
        self.graph.write_text("{}")
        self.config = self.home / "registry.json"
        self.project = dict(root=str(self.root), graph="workspace/graphify-out/graph.json",
                            repos=["orders", "stock"], read={"stock": str(self.peer)})
        self.save()

    def save(self):
        self.config.write_text(json.dumps({"projects": [self.project]}))

    def run_probe(self, cwd=None):
        output = subprocess.check_output(
            [sys.executable, "-I", str(SCRIPT), "--registry", str(self.config), "cancel_order"],
            cwd=cwd or self.topic)
        self.assertLessEqual(len(output), 4096)
        return json.loads(output)

    def test_no_registration_no_query(self):
        with patch.object(probe, "query", side_effect=AssertionError):
            for path in (self.home, self.home / "unknown"):
                path.mkdir(exist_ok=True)
                self.assertEqual(probe.explore(self.config, path, "test")["status"], "unregistered")
            with patch.object(probe, "git", side_effect=AssertionError):
                self.assertEqual(probe.explore(self.home / "missing", self.base, "x")["status"],
                                 "unregistered")

    def test_single_repo_and_unregistered_clone(self):
        spec = dict(root=str(self.base), repos=["."])
        for tree in (self.topic, self.base):
            selection = probe.select([spec], tree)
            self.assertEqual(probe.map_file("app.py", selection)["path"], str(tree / "app.py"))
        git(self.home, "clone", "-q", str(self.base), "clone")
        self.assertIsNone(probe.select([spec], self.home / "clone"))
        self.assertIsNone(probe.select([spec, spec], self.topic))
        self.assertEqual(probe.select([self.project], self.root)[1], self.root)

    def test_active_tree_and_explicit_peer(self):
        selection = probe.select([self.project], self.topic)
        self.assertEqual(probe.map_file("orders/app.py", selection)["path"], str(self.topic / "app.py"))
        self.assertEqual(probe.map_file("stock/app.py", selection)["path"], str(self.peer / "app.py"))
        self.project["read"]["stock"] = str(self.base)
        self.assertIsNone(probe.map_file("stock/app.py", selection))
        self.project["read"].clear()
        self.assertIsNone(probe.map_file("stock/app.py", selection))
        (self.topic / "app.py").unlink()
        with self.assertRaises(FileNotFoundError):
            probe.map_file("orders/app.py", selection)

    def test_reject_escape_exclusions_and_nested_checkout(self):
        sel = probe.select([self.project], self.topic)
        for source in ("../app.py", "/abs", "C:/x", "orders/.git/x", "orders/../stock/app.py"):
            with self.assertRaises(ValueError):
                probe.map_file(source, sel)
        (self.topic / "link").symlink_to(self.base / "app.py")
        with self.assertRaises(ValueError):
            probe.map_file("orders/link", sel)
        self.project["exclude"] = ["orders/app.py"]
        self.assertIsNone(probe.map_file("orders/app.py", sel))
        self.assertIsNone(probe.map_file("orders/vendor/x", sel))
        git(self.topic, "init", "-q", "nested")
        (self.topic / "nested/x").write_text("other")
        self.assertIsNone(probe.map_file("orders/nested/x", sel))
        self.assertIsNone(probe.select([self.project], self.topic / "nested"))

    def test_missing_stale_corrupt(self):
        flag = self.graph.parent / "needs_update"
        flag.touch()
        with patch.object(probe, "query", side_effect=AssertionError):
            self.assertEqual(probe.explore(self.config, self.topic, "x")["status"], "fallback")
        flag.unlink()
        self.graph.unlink()
        self.assertEqual(self.run_probe()["status"], "fallback")
        self.config.write_text("{")
        self.assertEqual(self.run_probe()["status"], "fallback")

    def test_real_graphify(self):
        try:
            version = importlib.metadata.version("graphifyy")
        except importlib.metadata.PackageNotFoundError:
            self.skipTest("no Graphify")
        if version != "0.9.105":
            self.skipTest("version not validated")
        nodes = [dict(id=k, label=k, source_file=f, source_location="L1", file_type="code")
                 for k, f in [("cancel_order", "orders/app.py"), ("release_hold", "stock/app.py")]]
        graph = dict(directed=False, multigraph=False, graph={}, nodes=nodes,
                     links=[dict(source="cancel_order", target="release_hold",
                                 relation="calls", confidence="EXTRACTED")])
        self.graph.write_text(json.dumps(graph))
        before = self.graph.read_bytes()
        found = self.run_probe()
        self.assertEqual(found["status"], "verify_source")
        self.assertEqual({c["path"] for c in found["candidates"]},
                         {str(self.topic / "app.py"), str(self.peer / "app.py")})
        self.assertEqual(self.graph.read_bytes(), before)
        self.assertEqual(list(self.graph.parent.iterdir()), [self.graph])
        nodes[1]["label"] = "cancel_order"
        self.graph.write_text(json.dumps(graph))
        self.assertEqual(self.run_probe()["status"], "ambiguous")
        self.graph.write_text("invalid")
        self.assertEqual(self.run_probe()["status"], "fallback")
