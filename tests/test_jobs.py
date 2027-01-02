import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, closing, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "service"))
import approval_id
import jobs
import pack
import scope_lock
import worker


class JobTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.q = jobs.Queue(self.home)
        self.addCleanup(self.close)

    def close(self):
        self.q.db.close()
        self.q.lock.close()

    def test_registered_milestone_lookup(self):
        head = "a" * 40
        bundle = self.home / "source.bundle"
        bundle.write_bytes(b"fixture")
        spec = {"state": {"slug": "demo"}, "head": head, "action": "implement",
                "bundle_sha256": scope_lock.digest(bundle)}

        def register(model):
            manifest = self.home / "manifest"
            manifest.write_text(json.dumps(spec | {"model": model}))
            key = scope_lock.digest(manifest)
            manifest.rename(self.home / (key + ".json"))
            (self.home / (key + ".bundle")).write_bytes(bundle.read_bytes())
            return key

        key = register("first")
        lookup = approval_id.lookup
        partial = self.home / ("f"*64 + ".json")
        partial.write_bytes(b'{"private":"incomplete')
        with redirect_stderr(StringIO()) as warnings:
            self.assertEqual(lookup(self.home, "demo", head, "implement"), key)
        self.assertIn("malformed", warnings.getvalue())
        self.assertNotIn("private", warnings.getvalue())
        partial.unlink()
        with patch.object(Path, "read_bytes", side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError, "unreadable"):
                lookup(self.home, "demo", head, "implement")
        self.assertEqual(lookup(self.home, "demo", head, "implement"), key)
        for args in [("demo", head, "inspect"), ("other", head, "implement"), ("demo", "b"*40, "implement")]:
            with self.assertRaisesRegex(ValueError, "no matching"):
                lookup(self.home, *args)
        (self.home / (key + ".bundle")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "bundle mismatch"):
            lookup(self.home, "demo", head, "implement")
        register("second")
        with self.assertRaisesRegex(ValueError, "multiple"):
            lookup(self.home, "demo", head, "implement")
        (self.home / (key + ".json")).rename(self.home / ("0"*64 + ".json"))
        with self.assertRaisesRegex(ValueError, "approval mismatch"):
            lookup(self.home, "demo", head, "implement")

    def test_issue_socket_limit(self):
        from io import BytesIO
        from types import SimpleNamespace

        self.enterContext(patch.object(jobs.assistant, "ENABLED", self.home / "owner"))
        data = {"op":"describe", "nonce":"c"*32, "brief":"🚀"*4000, "project":"a/b",
                "goal":"Plan", "seconds":60}
        def submit(line):
            handler = SimpleNamespace(server=SimpleNamespace(jobs=self.q), rfile=BytesIO(line), wfile=BytesIO())
            jobs.Handler.handle(handler)
            return json.loads(handler.wfile.getvalue())
        line = json.dumps(data).encode() + b"\n"
        self.assertIn("error", submit(b" "*49152 + line))
        self.assertEqual(submit(line)["state"], "queued")

    def test_issue_sources(self):
        import investigation as inv

        self.enterContext(patch.object(inv, "ROOT", self.home / "investigation"))
        self.enterContext(patch.object(inv, "OWNER", os.getuid()))
        self.enterContext(patch.object(jobs.assistant, "ENABLED", self.home / "owner"))
        root = self.home / "investigation-goose-owner"
        (root / "control").mkdir(parents=True)
        hashes = {}
        for path in inv.PROFILES[inv.GOOSE]:
            (root / path).write_text("runtime")
            hashes[path] = inv.digest(b"runtime")
        manifest = {"repo": inv.GOOSE, "revision": "a"*40, "files": hashes}
        (root / "manifest.json").write_text(json.dumps(manifest))
        for path in [*root.rglob("*"), root]:
            path.chmod(0o500 if path.is_dir() else 0o400)
            self.addCleanup(path.chmod, 0o700)
        profile = self.q.request({"op":"investigation", "repo":inv.GOOSE})
        self.assertEqual(profile["files"], sorted(hashes))
        for goal in ("Plan", "Review", "Investigate"):
            data = {"op":"describe", "nonce":str(len(goal) % 10)*32, "brief":"runtime", "project":inv.GOOSE,
                    "goal":goal, "seconds":60, "source":profile["token"]}
            with self.assertRaises(ValueError):
                self.q.request(data | {"project":inv.REPO})
            self.assertEqual(self.q.request(data)["state"], "queued")
            self.assertIn("git-receipt:1-1", inv.evidence(data))
        with self.assertRaises(ValueError):
            self.q.request({"op":"investigation", "repo":"other/repo"})

    def test_investigation_checkout(self):
        import investigation

        repo = self.home / "repo"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args])

        git("init", "-q")
        git("remote", "add", "origin", "https://github.com/oleg-koval/factory.git")
        (repo / "service").mkdir()
        for name in investigation.FILES:
            (repo / "service" / name).write_text("raise RuntimeError('never run')\n")
        target = repo / "service/jobs.py"
        index = "CREATE UNIQUE INDEX one_active ON jobs(state) WHERE state='running';"
        schema = f"-- queue_limit = 3\nCREATE TABLE jobs (id INTEGER PRIMARY KEY, state TEXT);\n{index}\n"
        target.write_text(schema)
        with closing(sqlite3.connect(":memory:")) as db, db:
            db.executescript(schema + "INSERT INTO jobs(state) VALUES ('queued'), ('queued'), ('queued');")
            db.execute("UPDATE jobs SET state='running' WHERE id=1")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE jobs SET state='running' WHERE id=2")
            self.assertEqual(dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state")),
                             {"queued": 2, "running": 1})
            db.execute("UPDATE jobs SET state='done' WHERE id=1")
            db.execute("UPDATE jobs SET state='running' WHERE id=2")
        (repo / ".env").write_text("excluded")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.com", "commit", "-qm", "test: source")
        target.write_text("dirty")
        root = self.home / "checkout"
        with chdir(repo):
            investigation.export(root)
        self.assertFalse((root / ".env").exists())
        self.enterContext(patch.object(investigation, "ROOT", root))
        self.enterContext(patch.object(investigation, "OWNER", os.getuid()))
        self.enterContext(patch.object(jobs.assistant, "ENABLED", self.home / "owner"))
        self.assertEqual(self.q.request({"op":"investigation"}), {})
        for path in [*root.rglob("*"),root]:
            path.chmod(0o500 if path.is_dir() else 0o400)
            self.addCleanup(path.chmod,0o700)
        profile = self.q.request({"op":"investigation"})
        self.assertEqual(profile["revision"], git("rev-parse","HEAD").decode().strip())
        data = {"op":"describe", "nonce":"a"*32, "brief":"What statement defines one_active? (private)",
                "project":investigation.REPO, "goal":"Investigate", "seconds":60, "source":profile["token"]}
        for change in ({"brief":"a"*4001}, {"goal":"Fix"}, {"project":"owner/other"}, {"path":"../other"}, {"source":"0"*32}):
            with self.assertRaises(ValueError):
                self.q.request(data | change)

        good = f"The index is declared by `{index}`"
        bad = f"The index is declared by `{index}` (service/jobs.py:2)."
        def stored_answer(nonce, reply):
            result = self.q.request(data | {"nonce": nonce * 32})
            taken = self.q.take()
            output = StringIO()
            with (patch.object(self.q, "take", side_effect=[taken, StopIteration]),
                  patch("pilot.generate", return_value=reply) as generate,
                  redirect_stdout(output), redirect_stderr(output), self.assertRaises(StopIteration)):
                self.q.work(None)
            self.assertEqual(json.loads(output.getvalue()), {"id": taken[0], "task": "assistant", "state": "succeeded"})
            prompt = generate.call_args.args[2]
            self.assertIn(index, prompt)
            self.assertIn("queue_limit = 3", prompt)
            self.assertIn("S1 (service/jobs.py)", prompt)
            self.assertNotIn("service/jobs.py:1-3", prompt)
            self.assertIn("Queue capacity is not execution concurrency", generate.call_args.kwargs["system"])
            self.assertNotIn("dirty", prompt)
            self.assertNotIn("excluded", prompt)
            self.assertNotIn(data["brief"], output.getvalue())
            self.assertNotIn(index, output.getvalue())
            answer = self.q.request({"op":"answer", "number":result["number"]})
            self.assertEqual(answer["sources"], ["service/jobs.py:1-3"])
            self.assertEqual(answer["revision"], profile["revision"])
            self.assertNotIn("source", answer)
            return answer["answer"]

        rejected = stored_answer("a", json.dumps({"answer": bad, "sources": ["S1"]}))
        self.assertNotIn("service/jobs.py:2", rejected)
        self.assertNotIn(good, rejected)
        self.assertIn("Could not verify", rejected)
        self.assertNotIn("service/jobs.py:1-3", rejected)
        supported = stored_answer("c", json.dumps({"answer": good, "sources": ["S1"]}))
        self.assertEqual(supported, f"{good}\n\nSources: service/jobs.py:1-3.")
        unknown = stored_answer("d", json.dumps({"answer": good, "sources": ["S9"]}))
        self.assertNotIn(good, unknown)
        self.assertNotIn("S9", unknown)
        self.assertEqual(self.q.request(data)["state"], "succeeded")

        empty = self.q.request(data | {"nonce": "e" * 32, "brief": "nonexistentterm"})
        key, _ = self.q.take()
        with patch("pilot.generate") as generate:
            outcome = jobs.assistant.run(self.q, key)
            generate.assert_not_called()
        with self.q.db:
            self.q.transition(key, outcome)
        answer = self.q.request({"op": "answer", "number": empty["number"]})
        self.assertEqual(answer["sources"], [])
        self.assertIn("No matching source lines", answer["answer"])

        self.q.request(data | {"nonce":"b"*32})
        key, _ = self.q.take()
        path = root / "service/jobs.py"
        path.chmod(0o600)
        path.write_text("changed")
        path.chmod(0o400)
        with patch("pilot.generate") as generate:
            self.assertEqual(jobs.assistant.run(self.q,key),"blocked")
            generate.assert_not_called()
        (root / "service").chmod(0o700)
        path.unlink()
        path.symlink_to(target)
        (root / "service").chmod(0o500)
        self.assertEqual(investigation.profile(),{})

    def test_investigation_rejects_empty_refs_and_inline_pinpoints(self):
        import investigation as inv

        refs = {"S1": "service/jobs.py:71-84", "S2": "git-receipt:1-14"}
        for text, ids in (
            ("The queue capacity is three.", []),
            ("See service/jobs.py (L71–L74).", ["S1"]),
            ("See service/jobs.py (999–1000).", ["S1"]),
            ("See `service/jobs.py` (999).", ["S1"]),
            ("See git-receipt (999–1000).", ["S2"]),
            ("See git-receipt (999).", ["S2"]),
            ("See [job code](/blob/main/service/jobs.py#L71-L74).", ["S1"]),
            ("See `service/jobs.py`:71–74.", ["S1"]),
        ):
            with self.subTest(text=text):
                rendered = inv.format_answer(json.dumps({"answer": text, "sources": ids}), refs)
                self.assertIn("Could not verify", rendered)
                self.assertNotIn(text, rendered)
        prose = "The supported values are integers (999–1000)."
        rendered = inv.format_answer(json.dumps({"answer": prose, "sources": ["S1"]}), refs)
        self.assertEqual(rendered, f"{prose}\n\nSources: service/jobs.py:71-84.")

    def test_factory_investigation_answers_running_limit_from_source_only(self):
        import investigation as inv

        self.enterContext(patch.object(jobs.assistant, "ENABLED", self.home / "owner"))
        profile = {"token": "a" * 32, "revision": "b" * 40}
        self.assertFalse(inv.queue_concurrency({"project": inv.REPO, "brief": "What is the Factory queue’s job limit?"}))
        index = "CREATE UNIQUE INDEX IF NOT EXISTS one_active ON jobs(state) WHERE state='running';"
        reply = json.dumps({"answer": "Three jobs can run concurrently.", "sources": ["S1"]})
        for nonce, question, constraint, expected in (
            ("a", "How many Factory jobs can be running?", index, "at most one"),
            ("b", "Can Factory workers run jobs in parallel?", "", "Cannot determine"),
            ("c", "What is the Factory queue's concurrency limit?", "-- " + index, "Cannot determine"),
            ("d", "What is the Factory queue’s running job limit?", "", "Cannot determine"),
        ):
            with self.subTest(question=question):
                # Many matching chunks must not crowd the constraint out of the evidence budget.
                code = "-- jobs can run queued workers in parallel\n" * 84 + constraint + "\n"
                files = {"service/jobs.py": code, "service/assistant.py": index}
                with (patch.object(inv, "checkout", return_value=(profile, files)),
                      patch("pilot.generate", return_value=reply) as generate):
                    result = self.q.request({"op": "describe", "nonce": nonce * 32, "brief": question,
                                             "project": inv.REPO, "goal": "Investigate", "seconds": 60,
                                             "source": profile["token"]})
                    key, _ = self.q.take()
                    with self.q.db:
                        self.q.transition(key, jobs.assistant.run(self.q, key))
                    answer = self.q.request({"op": "answer", "number": result["number"]})
                self.assertFalse(generate.called, "direct concurrency inquiries must not invoke generation")
                self.assertIn(expected, answer["answer"])
                self.assertNotIn("Three jobs can run concurrently", answer["answer"])
                if nonce == "a":
                    self.assertIn("service/jobs.py:85-85", answer["answer"])
                    self.assertIn("service/jobs.py:85-85", answer["sources"])

    def test_source_ranges_count_physical_lf_lines(self):
        import investigation as inv

        text = "# same\fphysical\u2028line\n" * 13 + "# exactterm\n# following\n"
        data = {"project": inv.REPO, "source": "pinned", "brief": "exactterm"}
        with patch.object(inv, "checkout", return_value=({"token": "pinned"}, {"service/jobs.py": text})):
            self.assertEqual(inv.evidence(data), {"service/jobs.py:1-14": text.split("# following")[0].removesuffix("\n")})

    def test_private_answer(self):
        data = {"op":"describe", "nonce":"a"*32, "brief":"Compare two designs", "project":"",
                "goal":"Review", "seconds":60}
        read = {"op":"answer", "number":1}
        flag = self.home / "enabled"
        self.enterContext(patch.object(jobs.assistant, "ENABLED", flag))
        with self.assertRaises(ValueError):
            self.q.request(data)
        flag.touch()
        for change in ({"seconds":1}, {"brief":" "}, {"model":"hosted"}, {"goal":"Execute"}):
            with self.assertRaises(ValueError):
                self.q.request(data | change)
        result = self.q.request(data)
        self.assertEqual(self.q.request(data), result)
        self.assertEqual(result["number"], 1)
        with self.assertRaises(ValueError):
            self.q.request(data | {"brief":"different"})
        key, task = self.q.take()
        self.assertEqual(task, "assistant")
        with patch("pilot.generate", return_value="Private reply") as generate:
            outcome = jobs.assistant.run(self.q, key)
            self.assertIn(data["brief"], generate.call_args.args[2])
        with self.assertRaises(ValueError):
            self.q.request(read)
        with self.q.db:
            self.q.transition(key, outcome)
        self.assertEqual(self.q.request(read)["answer"], "Private reply")
        self.assertNotIn(data["brief"], json.dumps(self.q.request({"op":"get","id":key})))
        for ch in "bcd":
            self.q.request(data | {"nonce":ch*32})
        with self.assertRaises(ValueError):
            self.q.request(data | {"nonce":"e"*32})
        key, _ = self.q.take()
        with patch("pilot.generate", side_effect=subprocess.TimeoutExpired("pi",60)):
            self.assertEqual(jobs.assistant.run(self.q,key), "timeout")
        flag.unlink()
        self.assertEqual(jobs.assistant.run(self.q,key), "blocked")

    def test_source_change_blocks_before_any_github_write(self):
        import pilot
        import publish_docs

        self.enterContext(patch.object(pilot, "ENABLED", self.home / "owner"))
        key = "docs-" + "a" * 32
        self.q.request({"op": "submit", "id": key, "task": "pilot",
                        "instruction": "Clarify the preflight command."})
        with self.q.db:
            self.q.db.execute("UPDATE jobs SET state='succeeded' WHERE id=?", (key,))
            self.q.db.execute("UPDATE pilots SET stage='Verified',base='old',addition='text' WHERE id=?", (key,))
        files = [{"object": {"sha": "base"}}, {"type": "file", "content": "bmV3"}]
        with (patch.object(sys, "argv", ["publisher", "publish-one"]),
              patch("publish_docs.subprocess.run"),
              patch("publish_docs.relay", side_effect=self.q.request),
              patch("publish_docs.github", side_effect=files) as github):
            publish_docs.main()
        self.assertEqual(github.call_count, 2)
        self.assertEqual(self.q.request({"op": "get", "id": key})["state"], "blocked")
        self.assertFalse(self.q.request({"op": "claim-docs"}))
        with self.assertRaises(ValueError):
            self.q.request({"op": "published", "id": key, "pr": 1})
        retry = self.q.request({"op": "retry", "number": 1, "id": "docs-" + "b" * 32})
        self.assertEqual(retry["state"], "queued")

    def test_code_response(self):
        from regression import normalize

        fenced = "```python\nexcept (json.JSONDecodeError, ValueError):\n```"
        self.assertEqual(normalize(fenced), "except ValueError:")
        for bad in (fenced + " more", fenced.replace(":\n", ":\n    pass\n"), "except Exception:", None):
            with self.assertRaises(ValueError):
                normalize(bad)

    def test_code_pilot(self):
        import base64
        import hashlib
        import pilot
        import publish_docs
        import regression as r

        # A tiny frozen repository keeps this regression valid after the real repair lands.
        files = {
            r.SOURCE: b"""import json
def read_state(path):
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return ("corrupt", {})
def read_progress(path):
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return ("corrupt", {})
""",
            r.TEST: b"""import runpy, tempfile, unittest
from pathlib import Path
API = runpy.run_path("scripts/status.py")
class StatusTests(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "data"
            p.write_text("{}")
            self.assertEqual(API["read_state"](p), {})
if __name__ == "__main__":
    unittest.main()
""",
        }
        self.enterContext(patch.object(r, "ROOT", self.home))
        self.enterContext(patch.object(r, "PINS", {k: hashlib.sha256(v).hexdigest() for k,v in files.items()}))
        for path, content in files.items():
            (self.home / path).parent.mkdir()
            (self.home / path).write_bytes(content)
        self.enterContext(patch.object(pilot, "ENABLED", self.home / "owner"))
        request = {"op": "submit-code", "id": "code-" + "a" * 32}
        with self.assertRaises(ValueError):
            self.q.request(request)
        self.enterContext(patch.object(r, "ENABLED", self.home / "owner"))
        with self.assertRaises(ValueError):
            self.q.request(request | {"instruction": "unreviewed"})
        self.q.request(request)
        self.q.request(request)
        with self.assertRaises(ValueError):
            self.q.request(request | {"id": "code-" + "b" * 32})
        key, _ = self.q.take()
        with patch.object(pilot, "generate", return_value="except ValueError:"):
            result = pilot.run(self.q, key)
        self.assertEqual(result, "succeeded")
        with self.q.db:
            self.q.transition(key, result)
        item = self.q.request({"op": "claim-docs"})
        self.assertEqual(item["id"], key)
        self.assertEqual((self.home / r.SOURCE).read_bytes(), files[r.SOURCE])
        calls = [{"object":{"sha":"base"}}] + [
            {"type":"file", "content":base64.b64encode(v).decode()} for v in files.values()]
        for bad in ["except TypeError:", "except ValueError: exec('bad')"]:
            with patch("publish_docs.github", side_effect=calls) as gh, self.assertRaises(ValueError):
                publish_docs.publish(item | {"addition": bad})
            self.assertEqual(gh.call_count, len(calls))
        with patch("publish_docs.github", side_effect=calls) as gh, self.assertRaises(r.SourceChanged):
            publish_docs.publish(item | {"base":"wrong"})
        for index in range(1, len(calls)):
            changed = calls.copy()
            changed[index] = {"type": "file", "content": base64.b64encode(b"changed").decode()}
            with (patch("publish_docs.github", side_effect=changed) as gh,
                  patch.object(r, "suite") as suite, self.assertRaises(r.SourceChanged)):
                publish_docs.publish(item)
            suite.assert_not_called()
            self.assertTrue(all(len(call.args) == 1 for call in gh.call_args_list))
        calls.extend([{"tree":{"sha":"parent"}}, {"sha":"tree"}, {"sha":"head"},
                      {"total_commits":1,"files":[{"filename":r.SOURCE,"status":"modified","deletions":2},
                                                  {"filename":r.TEST,"status":"modified","deletions":0}]},
                      {}, {"draft":True,"head":{"sha":"head"},"number":123}])
        with patch("publish_docs.github", side_effect=calls) as gh:
            self.assertEqual(publish_docs.publish(item), 123)
            self.assertTrue(gh.call_args.kwargs["draft"])
            self.assertEqual([x["path"] for x in gh.call_args_list[-5].kwargs["tree"]], [r.SOURCE,r.TEST])

    def test_pilot(self):
        import pilot
        from publish_docs import publish
        data = {"op":"submit","id":"docs-"+"a"*32,"task":"pilot",
                "instruction":"Clarify how Proof differs from Preflight."}
        with patch.object(pilot,"ENABLED",self.home/"disabled"), self.assertRaises(ValueError):
            self.q.request(data)
        self.enterContext(patch.object(pilot,"ENABLED",self.home/"owner"))
        for bad in [{"task":"shell"},{"id":"other"},{"branch":"other"},{"instruction":"https://bad"}]:
            with self.assertRaises(ValueError):
                self.q.request(data | bad)
        self.q.request(data)
        self.q.request(data)
        with self.assertRaises(ValueError):
            self.q.request(data | {"instruction":"Another instruction."})
        key,_ = self.q.take()
        with patch.object(pilot,"generate",return_value="Use preflight before checking the queue."):
            outcome=pilot.run(self.q,key)
        self.assertEqual(outcome,"succeeded")
        with self.q.db:
            self.q.transition(key,outcome)
        get = {"op":"get","id":key}
        self.q.request({"op":"pause","number":1})
        self.assertTrue(self.q.request(get)["hold"])
        self.assertFalse(self.q.request({"op":"claim-docs"}))
        self.q.request({"op":"resume","number":1})
        with ThreadPoolExecutor(4) as pool:
            claims=list(pool.map(self.q.request,[{"op":"claim-docs"}]*4))
        self.assertEqual(sum(bool(x) for x in claims),1)
        item=next(x for x in claims if x)
        with self.assertRaises(ValueError):
            self.q.request({"op":"cancel","number":1})
        import base64
        calls=[{"object":{"sha":"base"}},{"type":"file","sha":"file",
                "content":base64.b64encode(pilot.SOURCE.read_bytes()).decode()}, {},
               {"commit":{"sha":"head"}},{"total_commits":1,"files":[{"filename":pilot.FILE,"deletions":0,"additions":2}]},
               {"draft":True,"head":{"sha":"head"},"number":123}]
        with patch("publish_docs.github",side_effect=calls) as gh:
            self.assertEqual(publish(item),123)
            self.assertTrue(gh.call_args.kwargs["draft"])
        self.assertEqual(self.q.request(get)["stage"],"Publishing")
        self.q.request({"op":"published","id":key,"pr":123})
        self.assertEqual(self.q.request(get)["pr"],123)
        self.assertNotIn("instruction",self.q.request(get))
        self.assertFalse(self.q.request({"op":"claim-docs"}))
        with self.assertRaises(ValueError):
            pilot.apply(pilot.SOURCE.read_text(),"Proof runs terminal gate examples, consuming tokens.")

    def test_cancel_and_retry(self):
        import pilot
        self.enterContext(patch.object(pilot,"ENABLED",self.home/"owner"))
        data = {"op":"submit","id":"docs-"+"a"*32,"task":"pilot",
                "instruction":"Add a note about preflight."}
        self.q.request(data)
        self.q.request({"op":"cancel","number":1})
        retry={"op":"retry","number":1,"id":"docs-"+"b"*32}
        self.q.request(retry)
        self.q.request(retry)
        self.assertEqual(self.q.take(),(retry["id"],"pilot"))
        self.q.request({"op":"cancel","number":2})
        self.assertEqual(pilot.run(self.q,retry["id"]),"blocked")
        self.assertFalse(self.q.request({"op":"claim-docs"}))

    def test_duplicates_conflicts_and_restart(self):
        cmd = {"op": "submit", "task": "proof", "id": "one"}
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(self.q.request, [cmd] * 8))
        self.assertEqual(self.q.request({"op": "health"})["counts"], {"queued": 1})
        for change in [
            {"task": "preflight"},
            {"id": "../else"},
            {"task": "implement", "id": "missing"},
            {"command": "foo"},
            {"task": "shell"},
        ]:
            with self.assertRaises(ValueError):
                self.q.request(cmd | change)
        with self.assertRaises(BlockingIOError):
            jobs.Queue(self.home)
        self.q.request(cmd | {"id": "two"})
        self.assertEqual(self.q.take(), ("one", "proof"))
        with self.assertRaises(sqlite3.IntegrityError), self.q.db:
            self.q.transition("two", "running")
        self.close()
        self.q = jobs.Queue(self.home)
        history = self.q.request(cmd)["events"]
        self.assertEqual([e["state"] for e in history], ["queued", "running", "interrupted"])
        self.assertEqual(self.q.take(), ("two", "proof"))
        with self.q.db:
            self.q.transition("two", "succeeded")
        self.assertEqual(self.q.request({"op": "get", "id": "two"})["state"], "succeeded")

    def test_approval_names_reserved_without_breaking_legacy_replay(self):
        key = "a" * 64
        cmd = {"op": "submit", "id": key, "task": "proof"}
        for task in ("proof", "preflight"):
            with self.assertRaisesRegex(ValueError, "reserved"):
                self.q.request(cmd | {"task": task})
        with self.q.db:
            self.q.db.execute("INSERT INTO jobs VALUES (?, 'proof', 'succeeded', 1, 2, 3)", (key,))
        self.assertEqual(self.q.request(cmd)["state"], "succeeded")
        self.assertEqual(self.q.request({"op": "get", "id": key})["state"], "succeeded")
        self.assertEqual(self.q.request(cmd | {"id": key[:-1]})["state"], "queued")

    def test_missing_credential_does_not_consume_approval(self):
        manifest = self.home / "approval.json"
        manifest.write_text('{"action":"implement","model":"fixture","state":{},"agent-plan.md":"test"}')
        key = scope_lock.digest(manifest)
        request = {"op": "submit", "id": key, "task": "implement"}
        with (
            patch.object(jobs, "approval", return_value=manifest),
            patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.home)),
        ):
            with self.assertRaisesRegex(ValueError, "model not configured"):
                self.q.request(request)
            (self.home / "openai").write_text("fixture")
            with self.assertRaisesRegex(ValueError, "model not configured"):
                self.q.request(request)
            (self.home / "policy").write_text(
                json.dumps(
                    {
                        "model": "fixture",
                        "cap_microusd": 1100,
                        "context_tokens": 1000,
                        "max_output_tokens": 50,
                        "input_microusd": 1,
                        "output_microusd": 2,
                    }
                )
            )
            self.assertEqual(self.q.request(request)["state"], "queued")
            self.assertTrue(self.q.request({"op": "health"})["model_configured"])

    def test_registered_worktree(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.home)
        self.enterContext(patch.dict(os.environ, FACTORY_ZEROSHOT_MODEL=""))
        subprocess.run(["git", "init", "-qb", "main"], check=True)
        Path(".gitignore").write_text(".factory/\n")
        subprocess.run(["git", "add", ".gitignore"], check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-qm",
                "test: fixture",
            ],
            check=True,
        )
        subprocess.run(["git", "worktree", "add", "-qb", "pilot", "source"], check=True)
        os.chdir("source")
        run = Path(".factory/demo")
        run.mkdir(parents=True)
        plan = "M1: slice\n  risk: low\n  tracer: AC-1\n  checkpoint: target: none; demo: local\n"
        (run / "human-plan.md").write_text("## Milestones\n" + plan + "Flag key: none\n")
        (run / "agent-plan.md").write_text("## Invariants\nnone\n" + plan)
        scope_lock.seal(run)
        state = {
            "slug": "demo",
            "source": "text",
            "input": "demo",
            "depth": "light",
            "phase": "3",
            "next": "4",
            "milestone": "M1",
            "bindings_file": "roles.json",
            "contract_version": 2,
            "terminal": None,
            "loops": {"reproduce": 0, "plan_equivalence": 0, "fixer": {}},
            "milestones": [],
            "isolation": {"mode": "worktree", "worktree": str(Path.cwd()), "branch": "pilot"},
            "budget": {"sessions_used": 0, "sessions_max": 2, "leaves_used": 0, "leaves_max": 10},
        }
        state["class"] = "feature"
        (run / "state.json").write_text(json.dumps(state))
        (run / "receipts.md").write_text("M1 demo verified\n")
        out = self.home / "pack"
        pin = scope_lock.digest(run / "scope-lock.json")
        state["budget"]["leaves_max"] = 2
        (run / "state.json").write_text(json.dumps(state | {"depth": "deep"}))
        with self.assertRaises(ValueError):
            pack.pack("demo", pin, out)
        (run / "state.json").write_text(json.dumps(state))
        key = pack.pack("demo", scope_lock.digest(run / "scope-lock.json"), out)
        manifest = out / (key + ".json")
        bundle = out / (key + ".bundle")
        with patch.object(jobs, "approval", return_value=manifest):
            with self.assertRaisesRegex(ValueError, "approval mismatch"):
                self.q.request({"op": "submit", "id": key, "task": "implement"})
            original = manifest.read_bytes()
            manifest.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "approval mismatch"):
                self.q.request({"op": "submit", "id": key, "task": "inspect"})
            manifest.write_bytes(original)
            self.q.request({"op": "submit", "id": key, "task": "inspect"})
        self.assertEqual(
            self.q.db.execute("SELECT route FROM job_routes WHERE job_id=?", (key,)).fetchone()[0],
            "direct-pi",
        )
        os.chdir(out)
        spec = json.loads(manifest.read_text())
        with self.assertRaises(ValueError):
            worker.prepare(spec | {"bundle_sha256": "wrong"}, bundle)
        self.assertEqual(worker.prepare(spec, bundle), ("demo", "direct-pi"))
        self.assertEqual((run / "receipts.md").read_text(), "M1 demo verified\n")

    def test_state_size_uses_utf8(self):
        state = {"slug": "demo", "input": "é" * 1000}
        self.assertLess(len(worker.job_state(state, "/job/work", "a" * 40)), 4096)
        with self.assertRaisesRegex(ValueError, "too large"):
            worker.job_state(state | {"input": "é" * 2100}, "/job/work", "a" * 40)


if __name__ == "__main__":
    unittest.main()
