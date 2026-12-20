"""Three workstations linked by two authenticated TCP connections.

Each instance owns a private asyncio loop on a background thread. Only
JSON dictionaries cross the API. A successful delivery means the next
station explicitly acknowledged the task, not just that TCP accepted it.
"""
import asyncio
import base64
import copy
import ipaddress
import json
import os
import socket
import struct
import threading

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PyQt5.QtCore import QObject, pyqtSignal


MAX_FRAME = 36 * 1024 * 1024  # includes base64, metadata, nonce and tag
MAX_META = 128 * 1024
ACK_TIMEOUT = 50
CONNECT_TIMEOUT = 3
HEARTBEAT = 0.85
RECONNECT = 1.25
PREFIX = b"SNUS/LAN/6/"


def generate_code():
    return base64.urlsafe_b64encode(AESGCM.generate_key(bit_length=256)).decode("ascii")


def valid_code(code):
    if not isinstance(code, str) or len(code) != 44:
        return False
    try:
        raw = base64.b64decode(code, altchars=b"-_", validate=True)
        return len(raw) == 32 and base64.urlsafe_b64encode(raw).decode("ascii") == code
    except ValueError:
        return False


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _validate_meta(meta):
    if not isinstance(meta, dict) or len(_encode(meta)) > MAX_META:
        raise ValueError("工作站状态信息无效或过大。")


def _valid_token(token):
    return isinstance(token, str) and 0 < len(token) <= 1024


class Lan(QObject):
    status = pyqtSignal(object, str)
    received = pyqtSignal(str, object)
    finished = pyqtSignal(str, str)

    def __init__(self, role: int, local_ip: str, peer_ip: str, port: int, code: str):
        super().__init__()
        if role not in (0, 1, 2) or not 1 <= port <= 65535 or not valid_code(code):
            raise ValueError("请检查工作站角色、端口及工作组连接码。")
        self.role = role
        self.local_ip = str(ipaddress.IPv4Address(local_ip))
        self.peer_ip = str(ipaddress.IPv4Address(peer_ip)) if role < 2 else ""
        self.port = port
        self._team = AESGCM(base64.urlsafe_b64decode(code))
        self._meta = {}
        self._worker = None

    def start(self):
        if self._worker is None:
            self._worker = _Worker(self)
            self._worker.thread.start()

    def stop(self):
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.loop.call_soon_threadsafe(worker.shutdown)

    def publish(self, meta: dict):
        _validate_meta(meta)
        self._meta = copy.deepcopy(meta)
        if self._worker is not None:
            self._worker.loop.call_soon_threadsafe(self._worker.update, self._meta)

    def send(self, token: str, payload: dict):
        """The caller must leave payload unchanged until finished is emitted."""
        if self._worker is None:
            self.finished.emit(token, "请先启动组网。")
            return
        self._worker.loop.call_soon_threadsafe(self._worker.send, token, payload)

    def acknowledge(self, token: str, error: str = ""):
        if self._worker is not None:
            self._worker.loop.call_soon_threadsafe(self._worker.acknowledge, token, str(error)[:512])


class _Channel:
    def __init__(self, role, peer, reader, writer):
        self.role, self.peer = role, peer
        self.reader, self.writer = reader, writer
        self.tx = self.rx = 0
        self.table = {}

    def write(self, key, aad, message):
        data = _encode(message)
        if len(data) + 28 > MAX_FRAME:
            raise ValueError("图像数据过大。")
        nonce = os.urandom(12)
        packet = key.encrypt(nonce, data, aad)
        self.writer.write(struct.pack("!I", 12 + len(packet)) + nonce)
        self.writer.write(packet)

    async def read(self, key, aad, limit):
        header = await asyncio.wait_for(self.reader.readexactly(4), 6)
        size, = struct.unpack("!I", header)
        if not 28 <= size <= limit:
            raise ValueError("无效的网络数据长度。")
        packet = await asyncio.wait_for(self.reader.readexactly(size), 40 if size > 1024 * 1024 else 6)
        obj = json.loads(key.decrypt(packet[:12], packet[12:], aad).decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("无效的网络消息。")
        return obj

    async def authenticate(self, team):
        # Bind the handshake to the neighboring roles. Each new connection
        # gets a fresh session key. The first presence frame proves receipt.
        pair = PREFIX + bytes([min(self.role, self.peer)])
        if self.role < self.peer:
            nonce = os.urandom(32).hex()
            self.write(team, pair + b"/hello", {"challenge": nonce})
            result = await self.read(team, pair + b"/reply", 1024)
            if result.get("challenge") != nonce or not valid_code(result.get("key")):
                raise ValueError("工作组验证失败。")
            key = result["key"]
        else:
            request = await self.read(team, pair + b"/hello", 1024)
            key = generate_code()
            self.write(team, pair + b"/reply", {"challenge": request["challenge"], "key": key})
        self.key = AESGCM(base64.urlsafe_b64decode(key))

    def push(self, obj):
        aad = PREFIX + struct.pack("!BBQ", self.role, self.peer, self.tx)
        self.write(self.key, aad, obj)
        self.tx += 1

    async def pull(self, first=False):
        aad = PREFIX + struct.pack("!BBQ", self.peer, self.role, self.rx)
        obj = await self.read(self.key, aad, MAX_META * 4 if first else MAX_FRAME)
        self.rx += 1
        return obj

    def presence(self, obj):
        table = obj.get("presence")
        if not isinstance(table, dict) or str(self.peer) not in table:
            raise ValueError("工作站未完成验证。")
        valid = {"0", "1", "2"} if self.peer == 1 else {str(self.peer)}
        if set(table) - valid:
            raise ValueError("工作站角色不一致。")
        for meta in table.values():
            _validate_meta(meta)
        self.table = {int(i): m for i, m in table.items() if int(i) != self.role}


class _Worker:
    def __init__(self, api):
        self.api, self.role = api, api.role
        self.meta = api._meta
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.run, name="SNUS-LAN", daemon=True)
        self.links = {}
        self.errors = {}
        self.pending = {}
        self.incoming = {}
        self.handshakes = 0
        self.previous = None
        self.stopping = False

    def emit(self, signal, *args):
        if self.api._worker is self or signal == "finished":
            try:
                getattr(self.api, signal).emit(*args)
            except RuntimeError:  # Qt has already destroyed the window.
                pass

    def run(self):
        asyncio.set_event_loop(self.loop)
        if self.role:
            self.loop.create_task(self.listen())
        if self.role < 2:
            self.loop.create_task(self.connect())
        self.loop.create_task(self.tick())
        try:
            self.loop.run_forever()
        finally:
            tasks = asyncio.all_tasks(self.loop)
            for task in tasks:
                task.cancel()
            self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
            self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            self.loop.close()

    def shutdown(self):
        self.stopping = True
        self.fail_pending("已停止组网，请核对接收情况后再重试。")
        self.loop.stop()

    def update(self, meta):
        self.meta = meta
        self.notify()

    def team(self):
        result = {self.role: self.meta}
        for link in self.links.values():
            result.update(link.table)
        return result

    def advertisement(self):
        return {"presence": self.team() if self.role == 1 else {self.role: self.meta}}

    def notify(self, force=False):
        if self.stopping:
            return
        team = self.team()
        msg = "　".join(dict.fromkeys(self.errors.values()))
        if len(team) < 3:
            if not msg:
                msg = "等待工作组其他成员连接。"
            self.fail_pending("组网中断，请核对接收情况后重试。")
        else:
            msg = ""
        if self.previous != (team, msg):
            self.previous = team, msg
            self.emit("status", copy.deepcopy(team), msg)
            force = True
        if force:
            adv = self.advertisement()
            for link in self.links.values():
                try:
                    link.push(adv)
                except (OSError, RuntimeError):
                    link.writer.close()

    async def tick(self):
        while True:
            self.notify(force=True)
            now = self.loop.time()
            for token, (req, deadline) in list(self.pending.items()):
                if now > deadline:
                    self.pending.pop(token)
                    self.emit("finished", token, "接收确认超时，请核对后重试。")
            for token, (_, deadline) in list(self.incoming.items()):
                if now > deadline:
                    self.acknowledge(token, "接收端处理超时。")
            await asyncio.sleep(HEARTBEAT)

    async def listen(self):
        while True:
            try:
                async with await asyncio.start_server(
                        self.accept, self.api.local_ip, self.api.port, family=socket.AF_INET,
                        backlog=5) as server:
                    self.errors.pop("bind", None)
                    await server.serve_forever()
            except OSError:
                self.errors["bind"] = "无法监听，请检查本机 IP 与端口是否被占用。"
                self.notify()
                await asyncio.sleep(RECONNECT)

    async def accept(self, reader, writer):
        if self.role - 1 in self.links or self.handshakes >= 4:
            writer.close()
            return
        await self.session(self.role - 1, reader, writer)

    async def connect(self):
        peer = self.role + 1
        while True:
            try:
                reader, writer = await asyncio.wait_for(asyncio.open_connection(
                    self.api.peer_ip, self.api.port, local_addr=(self.api.local_ip, 0),
                    family=socket.AF_INET), CONNECT_TIMEOUT)
            except (OSError, asyncio.TimeoutError):
                self.errors[peer] = "尚未连上标注员 " + "ABC"[peer] + "，请检查 IP、端口与防火墙。"
                self.notify()
            else:
                await self.session(peer, reader, writer)
            await asyncio.sleep(RECONNECT)

    async def establish(self, link):
        await link.authenticate(self.api._team)
        link.push(self.advertisement())
        link.presence(await link.pull(first=True))

    async def session(self, peer, reader, writer):
        link = _Channel(self.role, peer, reader, writer)
        try:
            self.handshakes += 1
            try:
                await asyncio.wait_for(self.establish(link), CONNECT_TIMEOUT)
            finally:
                self.handshakes -= 1
            if peer in self.links:
                return
            self.links[peer] = link
            self.errors.pop(peer, None)
            self.notify(force=True)
            while True:
                message = await link.pull()
                self.handle(link, message)
                del message
        except (InvalidTag, ValueError, KeyError, TypeError, RecursionError):
            if peer not in self.links or self.links[peer] is link:
                self.errors[peer] = "验证未通过，请核对角色、工作组连接码和软件版本。"
        except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError, RuntimeError):
            if peer not in self.links:
                self.errors[peer] = "连接未建立，请检查连接码、地址与工作站是否已被占用。"
        finally:
            writer.close()
            if self.links.get(peer) is link:
                del self.links[peer]
                if peer < self.role:
                    self.incoming.clear()
            self.notify()

    def fail_pending(self, error):
        for token in list(self.pending):
            self.pending.pop(token)
            self.emit("finished", token, error)

    def send(self, token, payload):
        if self.stopping or self.role == 2 or len(self.team()) != 3:
            self.emit("finished", token, "请等待三个工作站全部连接。")
            return
        if not _valid_token(token) or not isinstance(payload, dict):
            self.emit("finished", token, "交接编号或数据格式无效。")
            return
        if token in self.pending or len(self.pending) >= 3:
            self.emit("finished", token, "仍有任务等待接收确认，请稍后重试。")
            return
        req = os.urandom(16).hex()
        try:
            self.links[self.role + 1].push({"token": token, "task": payload, "id": req})
        except (ValueError, TypeError, RecursionError, OverflowError):
            self.emit("finished", token, "任务过大或格式无效，请检查图片和标注。")
            return
        except (OSError, RuntimeError):
            self.emit("finished", token, "发送中断，请重新连接后再试。")
            return
        self.pending[token] = req, self.loop.time() + ACK_TIMEOUT

    def handle(self, link, obj):
        if "presence" in obj:
            link.presence(obj)
            self.notify()
            return
        token = obj["token"]
        req = obj["id"]
        if not _valid_token(token) or not isinstance(req, str) or len(req) != 32:
            raise ValueError("交接编号无效。")
        if link.peer > self.role:
            if not isinstance(obj.get("ack"), str) or len(obj["ack"]) > 512:
                raise ValueError("接收确认无效。")
            if token in self.pending and self.pending[token][0] == req:
                self.pending.pop(token)
                self.emit("finished", token, obj["ack"])
        else:
            if not isinstance(obj.get("task"), dict):
                raise ValueError("任务无效。")
            if len(self.team()) != 3 or token in self.incoming or len(self.incoming) >= 3:
                link.push({"token": token, "id": req, "ack": "工作组未就绪或任务仍在处理中。"})
                return
            self.incoming[token] = req, self.loop.time() + ACK_TIMEOUT
            self.emit("received", token, obj["task"])

    def acknowledge(self, token, error):
        if token not in self.incoming:
            return
        req, _ = self.incoming.pop(token)
        link = self.links.get(self.role - 1)
        if link:
            try:
                link.push({"token": token, "id": req, "ack": error})
            except (OSError, RuntimeError, ValueError):
                link.writer.close()
