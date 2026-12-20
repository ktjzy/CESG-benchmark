"""Socket-level tests. Bind only to loopback and never contact an API."""
import os
import socket
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import lan

app = QApplication.instance() or QApplication([])
HOSTS = ("127.0.0.1", "127.0.0.2", "127.0.0.3")


def pump(seconds=0.1):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.008)


def wait(predicate, seconds=8):
    deadline = time.monotonic() + seconds
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for network state")
        pump(0.03)


def unused_port():
    with socket.socket() as sock:
        sock.bind((HOSTS[1], 0))
        return sock.getsockname()[1]


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.port = unused_port()
        self.code = lan.generate_code()
        self.nodes = [None] * 3
        self.table, self.notes = [{}, {}, {}], ["", "", ""]
        self.finished, self.received = [], []

    def launch(self, role, code=None):
        node = self.nodes[role] = lan.Lan(role, HOSTS[role],
            HOSTS[role + 1] if role < 2 else "", self.port, code or self.code)

        def update(table, note):
            self.table[role], self.notes[role] = table, note
        node.status.connect(update)
        node.finished.connect(lambda token, error: self.finished.append((role, token, error)))
        node.received.connect(lambda token, msg: self.received.append((role, token, msg)))
        node.publish({"name": "标注员 " + "ABC"[role]})
        node.start()
        return node

    def tearDown(self):
        for node in self.nodes:
            if node:
                node.stop()
        pump(0.12)

    def ready(self):
        return all(set(t) == {0, 1, 2} for t in self.table)

    def test_invalid_code(self):
        self.assertTrue(lan.valid_code(self.code))
        for candidate in ("", None, self.code + " ", "错" * 44, "x" * 44, self.code[:-1]):
            self.assertFalse(lan.valid_code(candidate))

    def test_three_way(self):
        a = self.launch(0)
        b = self.launch(1)
        wait(lambda: set(self.table[0]) == {0, 1})
        a.send("too-early", {})
        wait(lambda: self.finished)
        self.assertTrue(self.finished[-1][2])
        self.assertFalse(self.received)
        c = self.launch(2)
        wait(self.ready)
        self.assertTrue(all(self.table[0] == t for t in self.table))
        c.publish({"name": "终审员", "public": "test-public"})
        wait(lambda: self.table[0][2].get("public") == "test-public")
        payload = {"path": "图像/测试.png", "raw": "z" * (2 * 1024 * 1024)}
        a.send("a1", payload)
        wait(lambda: self.received)
        self.assertTrue(self.received[-1] == (1, "a1", payload))
        self.assertFalse(any(t == "a1" for _, t, _ in self.finished))
        b.acknowledge("a1")
        wait(lambda: self.finished[-1][1] == "a1")
        self.assertEqual(self.finished[-1], (0, "a1", ""))
        b.send("b1", {"text":"人工标注"})
        wait(lambda: self.received[-1][1] == "b1")
        self.assertEqual(self.received[-1], (2, "b1", {"text":"人工标注"}))
        c.acknowledge("b1", "文件写入失败")
        wait(lambda: self.finished[-1][1] == "b1")
        self.assertEqual(self.finished[-1], (1, "b1", "文件写入失败"))
        b.send("b2", payload)
        wait(lambda: self.received[-1][1] == "b2")
        c.acknowledge("b2")
        wait(lambda: self.finished[-1][1] == "b2")
        self.assertEqual(self.finished[-1], (1, "b2", ""))

    def test_bad_code_reconnect_and_interrupted_delivery(self):
        c = self.launch(2)
        b = self.launch(1)
        bad = self.launch(0, lan.generate_code())
        wait(lambda: "连接码" in self.notes[0] and set(self.table[1]) == {1, 2})
        self.assertEqual(set(self.table[0]), {0})
        self.assertNotIn(0, self.table[2])
        bad.stop()
        a = self.launch(0)
        wait(self.ready)
        a.send("a2", {"example": 2})
        wait(lambda: self.received)
        b.stop()
        wait(lambda: self.finished and set(self.table[0]) == {0} and set(self.table[2]) == {2})
        self.assertTrue(self.finished[-1][2])
        self.table[1] = {}
        b = self.launch(1)
        wait(self.ready)
        a.send("a3", {"example": 3})
        wait(lambda: self.received[-1][1] == "a3")
        b.acknowledge("a3")
        wait(lambda: self.finished[-1] == (0, "a3", ""))
        c.stop()
        wait(lambda: set(self.table[0]) == {0, 1})
        self.table[2] = {}
        self.launch(2)
        wait(self.ready)

    def test_size_limit_and_timeout(self):
        c, b, a = (self.launch(i) for i in (2, 1, 0))
        wait(self.ready)
        with self.assertRaises(ValueError):
            c.publish({"oversized": "x" * lan.MAX_META})
        with patch.object(lan, "MAX_FRAME", 4096):
            a.send("oversized", {"raw": "z" * 4096})
            wait(lambda: self.finished)
            self.assertTrue(self.finished[-1][2])
            self.assertFalse(self.received)
        with patch.object(lan, "ACK_TIMEOUT", 0.2):
            a.send("a4", {"normal": "ok"})
            wait(lambda: self.received and self.finished[-1][1] == "a4")
            self.assertIn("超时", self.finished[-1][2])
        b.acknowledge("a4")
        pump(0.1)
        self.assertEqual(len(self.finished), 2)

    def test_busy_port(self):
        with socket.socket() as sock:
            sock.bind((HOSTS[2], self.port))
            sock.listen(1)
            self.launch(2)
            wait(lambda: "监听" in self.notes[2])
        self.launch(1)
        self.launch(0)
        wait(self.ready)


if __name__ == "__main__":
    unittest.main(verbosity=2)
