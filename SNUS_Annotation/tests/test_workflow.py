"""Non-GUI integration tests with separate local stores and real TCP handoffs.

No user images, credentials or external HTTP requests are used. Run with
python -B tests/test_workflow.py from the V6 source distribution.
"""
import json
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
from PyQt5.QtCore import QCoreApplication
from PyQt5.QtGui import QImageReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import gpt_assist
import lan
from image_folder import scan_folder
from snus_workflow import A, B, C, DONE, Workflow


HOSTS = ("127.0.0.1", "127.0.0.2", "127.0.0.3")
NAMES = ("初标甲", "独立乙", "审核丙")
TEST_KEY = "local-test-only-never-post"
MOCK_RESULT = {
    "missing_information": {"objects": "未设置护栏", "attributes": "无", "relationships": "无"},
    "caption": "平台边缘没有防护栏。",
    "model": "gpt-4o",
    "request_ids": ["mock_first", "mock_second"],
    "prompt_version": "offline-test",
}


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        block = patch("requests.sessions.Session.send", side_effect=AssertionError("HTTP forbidden"))
        self.http = block.start()
        self.addCleanup(block.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "中文目录"
        self.json_path = self.root / "已审结果.json"
        self.paths = ["作业/现场.png", "场景/现场.png", "道路/现场.png"]
        for n, relative in enumerate(self.paths):
            path = self.folder / relative
            path.parent.mkdir(parents=True)
            Image.new("RGB", (80 + n, 48), (20, 128 + n, 60)).save(path)
        (self.folder / "损坏.jpg").write_bytes(b"invalid image")
        self.samples, skipped = scan_folder(self.folder)
        self.assertEqual([s.relative for s in self.samples], self.paths)
        self.assertEqual([e[0] for e in skipped], ["损坏.jpg"])
        with socket.socket() as sock:
            sock.bind((HOSTS[B], 0))
            self.port = sock.getsockname()[1]
        self.code = lan.generate_code()
        self.nodes = [None, None, None]
        self.errors = []
        self.addCleanup(self.close_all)
        self.c = self.start_role(C)
        self.b = self.start_role(B)
        self.a = self.start_role(A)
        self.a.load_folder(self.folder, self.samples, skipped)
        self.await_all()

    def close_all(self):
        for node in self.nodes:
            if node is not None:
                node.close()
        self.app.processEvents()
        self.http.assert_not_called()

    def start_role(self, role, resume=False):
        output = self.json_path if role == C and not resume else None
        station = Workflow(role, NAMES[role], HOSTS[role],
                           HOSTS[role + 1] if role < C else "", self.port, self.code,
                           self.root / ("station" + str(role)), key=TEST_KEY, output=output)
        station.write_failed.connect(self.errors.append)
        self.nodes[role] = station
        station.start()
        return station

    def wait(self, predicate, seconds=10):
        end = time.monotonic() + seconds
        while not predicate():
            self.app.processEvents()
            time.sleep(0.01)
            if time.monotonic() > end:
                self.fail("Timeout. " + repr([(s.role, s.notice, list(s.online)) for s in self.nodes]))

    def await_all(self):
        self.wait(lambda: all(s.ready for s in self.nodes))

    def submit(self, station, index, text):
        j = station.jobs[index]
        j.texts[station.role] = text
        self.assertFalse(station.send(station.role, index), "Checks are mandatory")
        j.checks[station.role] = [True] * 3
        self.assertTrue(station.send(station.role, index))
        self.wait(lambda: not j.sending)
        self.assertEqual(j.owner, DONE, j.error)

    def finish(self, j, skip=False):
        j.stage = "review"
        j.skipped = skip
        index = self.c.index[j.uid]
        if not skip:
            self.assertFalse(self.c.send(C, index), "Final review checks are mandatory")
            j.final_checks = [True] * 3
        self.assertTrue(self.c.send(C, index))
        self.assertEqual(j.owner, DONE, j.error)

    def test_pipeline_manual_assisted_and_skipped(self):
        a, b, c = self.nodes
        self.assertEqual((a.key, b.key), ("", ""))
        note_a = "工人没有系安全绳。"
        note_b = "脚手架外没有护栏。"
        with patch.object(a.net, "send", wraps=a.net.send) as sent:
            self.submit(a, 0, note_a)
            packet = sent.call_args.args[1]
        self.assertNotIn(note_a, json.dumps(packet, ensure_ascii=False))
        self.assertNotIn(note_a, json.dumps(b.jobs[0].data(), ensure_ascii=False))
        self.assertFalse(note_a.encode() in (b.db.path / "queue.sqlite3").read_bytes())
        self.assertEqual(b.jobs[0].texts, ["", ""])
        self.assertEqual(b.jobs[0].sample.path.read_bytes(), self.samples[0].path.read_bytes())
        self.assertFalse(QImageReader(str(b.jobs[0].sample.path)).read().isNull())
        self.assertEqual(c.jobs, [])

        # Simulate an acknowledgment lost after a durable receipt. The retry
        # uses the identical task in a fresh transport envelope.
        result = []
        a.net.finished.connect(lambda ident, error: result.append((ident, error)))
        a.net.send("repeat-1", packet)
        self.wait(lambda: bool(result))
        self.assertEqual(result, [("repeat-1", "")])
        self.assertEqual(len(b.jobs), 1)
        self.submit(a, 1, "画面中没有安全标志。")
        self.submit(b, 0, note_b)
        self.assertEqual([a.queue(A), b.queue(B), c.queue(C)], [[2], [1], [0]])
        first = c.jobs[0]
        self.assertEqual(first.texts, [note_a, note_b])
        self.assertCountEqual(first.anonymous_texts(), [note_a, note_b])
        self.assertFalse(c.ask_model(first))
        first.final = note_a + note_b
        first.initial_picks.append(dict(slot=first.order.index("A") + 1, sentence=note_a))
        c.lock(first)
        self.assertEqual(first.locked, note_a + note_b)
        with patch.object(gpt_assist, "suggest", return_value=MOCK_RESULT) as suggest:
            self.assertTrue(c.ask_model(first))
            self.wait(lambda: not first.in_api)
            suggest.assert_called_once_with(first.sample.path, TEST_KEY)
        self.assertEqual(first.stage, "compose", first.error)
        self.assertCountEqual(first.anonymous_texts(), [note_a, note_b, MOCK_RESULT["caption"]])
        self.assertFalse(c.ask_model(first))
        first.picks.append(dict(slot=first.order.index("GPT-4o") + 1, sentence=MOCK_RESULT["caption"]))
        first.final = note_a + MOCK_RESULT["caption"]
        self.finish(first)
        self.assertEqual(first.model_preview()[1], MOCK_RESULT["caption"])

        self.submit(b, 1, "场地未设置警示牌。")
        second = c.jobs[1]
        second.final = second.texts[1]
        c.lock(second)
        c.manual(second)
        self.assertEqual(second.final, second.locked)
        self.finish(second)
        self.submit(a, 2, "")
        self.submit(b, 2, "")
        third = c.jobs[2]
        c.lock(third)
        c.manual(third)
        self.finish(third, skip=True)
        self.assertTrue(all(s.all_done for s in self.nodes))

        raw_json = self.json_path.read_text(encoding="utf-8")
        self.assertNotIn(TEST_KEY, raw_json)
        self.assertNotIn(self.code, raw_json)
        saved = json.loads(raw_json)
        self.assertEqual(saved["metadata"]["accepted_count"], 2)
        self.assertEqual(saved["metadata"]["skipped_count"], 1)
        rows = saved["samples"]
        self.assertEqual([r["image_path"] for r in rows], self.paths)
        self.assertEqual(len({r["task_id"] for r in rows}), 3)
        self.assertEqual(rows[0]["roles"], dict(zip("ABC", NAMES)))
        self.assertEqual(rows[0]["human_insertions"][0]["source"], "A")
        self.assertEqual(rows[0]["selected_sentences"][0]["source"], "GPT-4o")
        self.assertEqual(rows[0]["human_draft"], note_a + note_b)
        self.assertEqual(rows[0]["final_caption"], first.final)
        self.assertEqual(rows[0]["gpt4o"], MOCK_RESULT)
        self.assertIsNone(rows[1]["gpt4o"])
        self.assertEqual(rows[2]["final_caption"], "")
        self.assertEqual(self.errors, [])

    def test_restart_drafts_api_failure_duplicate_and_safe_save(self):
        a, b, c = self.nodes
        self.submit(a, 0, "缺少护栏。")
        b.jobs[0].texts[B] = "工人未佩戴头盔。"
        b.touch(b.jobs[0])
        b.close()
        self.wait(lambda: not a.ready and not c.ready)
        self.assertFalse(a.send(A, 1))
        self.b = b = self.start_role(B, resume=True)
        self.await_all()
        self.assertEqual(b.jobs[0].texts, ["", "工人未佩戴头盔。"])
        with patch.object(b.net, "send", wraps=b.net.send) as sent:
            self.submit(b, 0, b.jobs[0].texts[B])
            packet = sent.call_args.args[1]
        j = c.jobs[0]
        j.final = "工人未佩戴头盔。"
        c.lock(j)
        locked_at = j.locked_at
        c.close()
        self.wait(lambda: not a.ready and not b.ready)
        self.c = c = self.start_role(C, resume=True)
        self.await_all()
        j = c.jobs[0]
        self.assertEqual((j.locked, j.locked_at), ("工人未佩戴头盔。", locked_at))
        with patch.object(gpt_assist, "suggest", side_effect=gpt_assist.AssistError("测试超时")):
            self.assertTrue(c.ask_model(j))
            self.wait(lambda: not j.in_api)
        self.assertEqual((j.error, j.stage), ("测试超时", "prepare"))
        c.manual(j)
        self.finish(j)
        first_save = self.json_path.read_bytes()
        c.close()
        self.wait(lambda: not a.ready)
        self.c = c = self.start_role(C, resume=True)
        self.await_all()
        self.assertEqual(c.saved, [0])
        self.assertEqual(c.queue(C), [])
        self.assertEqual(c.jobs[0].final, j.locked)
        self.assertEqual(c.jobs[0].order, j.order)
        received = []
        b.net.finished.connect(lambda ident, error: received.append((ident, error)))
        b.net.send("duplicate-saved", packet)
        self.wait(lambda: bool(received))
        self.assertEqual(received, [("duplicate-saved", "")])
        self.assertEqual((len(c.jobs), c.queue(C)), (1, []))
        self.assertEqual(first_save, self.json_path.read_bytes())

        self.submit(a, 1, "没有围栏。")
        self.submit(b, 1, "场地没有护栏。")
        second = c.jobs[1]
        second.final = second.texts[0]
        c.lock(second)
        c.manual(second)
        second.stage = "review"
        second.final_checks = [True] * 3
        # An unrelated editor has changed the destination since the last save.
        changed = first_save + b"\n"
        self.json_path.write_bytes(changed)
        c.send(C, 1)
        self.assertTrue(self.errors)
        self.assertEqual(second.owner, C)
        self.assertEqual(changed, self.json_path.read_bytes())
        c.set_output(self.root / "另存.json")
        self.assertTrue(c.send(C, 1))
        self.assertEqual(second.owner, DONE)
        self.assertEqual(changed, self.json_path.read_bytes())
        self.assertEqual(len(json.loads(c.output.path.read_text(encoding="utf-8"))["samples"]), 2)

    def test_recover_json_after_interruption_before_local_commit(self):
        a, b, c = self.nodes
        self.submit(a, 0, "未设置安全标志。")
        self.submit(b, 0, "没有安全标志。")
        job = c.jobs[0]
        job.final = job.texts[A]
        c.lock(job)
        c.manual(job)
        job.stage = "review"
        job.final_checks = [True] * 3
        # Interrupt after replacing the destination JSON but before recording
        # the successful save in SQLite. The next launch must reconcile both.
        with patch.object(c.db, "set", side_effect=InterruptedError("simulated outage")):
            c.send(C, 0)
        self.assertTrue(self.json_path.is_file())
        contents = self.json_path.read_bytes()
        c.close()
        self.wait(lambda: not a.ready)
        c = self.start_role(C, resume=True)
        self.await_all()
        self.assertEqual(c.queue(C), [])
        self.assertEqual(c.saved, [0])
        self.assertEqual(c.jobs[0].owner, DONE)
        self.assertEqual(c.records, json.loads(contents)["samples"])
        self.assertEqual(self.json_path.read_bytes(), contents)


if __name__ == "__main__":
    unittest.main(verbosity=2)
