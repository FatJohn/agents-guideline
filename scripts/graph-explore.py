#!/usr/bin/env python3
"""Opt-in local Graphify query probe. No discovery outside the user's registry."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from collections import Counter


def absolute(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("absolute path required")
    return path.resolve(strict=True)


def parts(value, *, graph=False):
    if not isinstance(value, str) or any(c in value for c in "\\:\r\n\0"):
        raise ValueError("unsafe path")
    if not value.isprintable():
        raise ValueError("control character")
    names = value.split("/")
    if any(n in ("", ".", "..") or n.casefold() in
           (".git", ".worktrees", ".orca", ".claude") for n in names):
        raise ValueError("unsafe component")
    if not graph and "graphify-out" in names:
        raise ValueError("output path")
    return names


def child(root, names):
    path = root.joinpath(*names)
    # Reject aliases even when they lead back inside the tree.
    if path.resolve(strict=True) != path:
        raise ValueError("alias")
    return path


def git(path, *args):
    return subprocess.run(
        ["git", "-C", str(path), *args], check=True, capture_output=True,
        text=True, timeout=3, env={k: v for k, v in os.environ.items()
                                  if not k.startswith("GIT_")}
    ).stdout.rstrip("\n")


def identity(path):
    root, common = git(path, "rev-parse", "--path-format=absolute",
                       "--show-toplevel", "--git-common-dir").splitlines()
    root = absolute(root)
    listed = git(root, "worktree", "list", "--porcelain", "-z").split("\0")
    if "worktree " + str(root) not in listed:
        raise ValueError("unknown worktree")
    return root, absolute(common)


def select(projects, cwd):
    matches = []
    try:
        current, common = identity(cwd)
    except subprocess.CalledProcessError:
        current = common = None
    for spec in projects:
        root = absolute(spec["root"])
        if cwd == root and "." not in spec["repos"] and current is None:
            matches.append((spec, root, None, None))
            continue
        if common is None or not common.is_relative_to(root):
            continue
        for key in spec["repos"]:
            base = root if key == "." else child(root, parts(key))
            if base == common.parent and identity(base) == (base, common):
                matches.append((spec, root, key, current))
    return matches[0] if len(matches) == 1 else None


def map_file(source, selection):
    spec, root, active, current = selection
    names = parts(source)
    if any(s.casefold() in ("vendor", "node_modules") or s.startswith(".")
           for s in names):
        return None
    keys = [k for k in spec["repos"] if k == "." or source.startswith(k + "/")]
    folded = source.casefold()
    if any(folded == prefix or folded.startswith(prefix + "/")
           for prefix in (p.rstrip("/").casefold() for p in spec.get("exclude", []))):
        return None
    if not keys:
        return None
    key = max(keys, key=lambda k: 0 if k == "." else len(k))
    base = root if key == "." else child(root, parts(key))
    if key == active:
        tree = current
    elif key in spec.get("read", {}):
        tree = absolute(spec["read"][key])
    else:
        return None
    canonical, common = identity(base)
    if canonical != base or identity(tree) != (tree, common):
        return None
    path = child(tree, names if key == "." else names[len(parts(key)):])
    if not path.is_file() or identity(path.parent)[0] != tree:
        return None
    return {"repo": key, "path": str(path), "head": git(tree, "rev-parse", "HEAD")}


def worker(graph, term):
    # Use the same renderer as query, without CLI startup, query logs or stamps.
    from importlib.metadata import version
    if version("graphifyy") != "0.9.105":
        return {"status": "unsupported_version"}
    from graphify.paths import consumed_graph_rows
    from graphify.serve import _QUERY_NO_MATCH, _is_ambiguity_refusal, _query_graph_text
    from networkx.readwrite import json_graph

    raw = graph.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    corpus = json.loads(raw)
    del raw
    valid = Counter((n["label"], n["source_file"]) for n in corpus["nodes"]
                    if isinstance(n.get("source_file"), str) and isinstance(n.get("label"), str))
    rows = consumed_graph_rows(corpus)
    network = json_graph.node_link_graph(rows, edges="links")
    result = _query_graph_text(network, term, depth=1, token_budget=400)
    reply = {"graph_sha256": digest, "status": "fallback", "files": []}
    if _is_ambiguity_refusal(result):
        reply["status"] = "ambiguous"
        # Return only exact-name locations. Do not guess which node to traverse.
        reply["files"] = [src for label, src in valid if label.casefold() == term.casefold()][:12]
    elif result == _QUERY_NO_MATCH:
        reply["status"] = "no_match"
    else:
        pairs = re.findall(r"^NODE ([^\r\n]+?) \[src=([^\r\n]+?) loc=", result, re.M)
        files = (src for label, src in pairs if valid[label, src] == 1)
        reply["files"] = list(dict.fromkeys(files))[:12]
    return reply


def query(graph, term):
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c",
         "import runpy,sys,json,pathlib; worker=runpy.run_path(sys.argv[1])['worker']; "
         "print(json.dumps(worker(pathlib.Path(sys.argv[2]), sys.argv[3])))",
         str(Path(__file__).resolve()), str(graph), term],
        cwd="/", env=dict(HOME="/dev/null", PATH=os.defpath,
                          GRAPHIFY_QUERY_LOG_DISABLE="1", GRAPHIFY_BACKEND="none"),
        capture_output=True, text=True, timeout=8, check=True, stdin=subprocess.DEVNULL)
    return json.loads(result.stdout)


def explore(config, cwd, term):
    if not config.is_file():
        return {"status": "unregistered"}
    if os.name != "posix" or not re.fullmatch(r"[\w.][\w. /-]{0,119}", term):
        return {"status": "fallback"}
    registry = json.loads(config.read_text(encoding="utf-8"))
    selection = select(registry["projects"], cwd)
    if not selection:
        return {"status": "unregistered"}
    spec, root, _, _ = selection
    graph = child(root, parts(spec["graph"], graph=True))
    if graph.name != "graph.json" or not graph.is_file() or (graph.parent / "needs_update").exists():
        return {"status": "fallback"}
    answer = query(graph, term)
    files = answer.pop("files", [])
    answer.update(freshness="unknown", candidates=[])
    for src in files:
        try:
            item = map_file(src, selection)
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
        if item:
            if answer["status"] != "ambiguous":
                answer["status"] = "verify_source"
            answer["candidates"].append(item)
            if len(answer["candidates"]) == 6:
                break
    return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbol")
    parser.add_argument("--registry", type=Path,
                        default=Path.home() / ".config/agent-graphs/projects.json")
    args = parser.parse_args()
    try:
        result = explore(args.registry, Path.cwd().resolve(), args.symbol)
        output = json.dumps(result, ensure_ascii=False)
        if len(output.encode()) > 4096:
            raise ValueError("oversize")
        print(output)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
            RuntimeError, subprocess.SubprocessError):
        print('{"status":"fallback"}')


if __name__ == "__main__":
    main()
