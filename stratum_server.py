#!/usr/bin/env python3
"""DIY EleKtronics DigiByte SHA-256d solo Stratum V1 bridge (beta)."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import secrets
import struct
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG = logging.getLogger("dgb")
DIFF1 = 0xFFFF << (8 * (0x1D - 3))
# Keep the DigiByte algorithm field, low consensus bits, bit 23
# (DigiDollar), and high version prefix outside the negotiable range.
SAFE_MASK = 0x1F7FE000
GBT_RULES = ["segwit", "digidollar-oracle"]
EX1_LEN, EX2_LEN = 4, 8
KNOWN_MANDATORY = {"segwit", "digidollar-oracle", "csv", "taproot", "digidollar", "algolock"}


def hash256(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def u32(n): return struct.pack("<I", n)


def compact(n):
    if n < 0: raise ValueError("negative CompactSize")
    if n < 253: return bytes([n])
    if n <= 0xffff: return b"\xfd" + struct.pack("<H", n)
    if n <= 0xffffffff: return b"\xfe" + u32(n)
    return b"\xff" + struct.pack("<Q", n)


def script_height(n):
    # BIP34 minimal signed little-endian script number.
    if n < 1: raise ValueError("invalid block height")
    if n <= 16: return bytes([0x50 + n])
    v = n.to_bytes((n.bit_length()+7)//8, "little")
    if v[-1] & 0x80: v += b"\x00"
    return bytes([len(v)]) + v


def push(data):
    if len(data) > 75: raise ValueError("coinbase push too long")
    return bytes([len(data)]) + data


def txout(value, script):
    return struct.pack("<Q", value) + compact(len(script)) + script


def hexbytes(value, n=None):
    if not isinstance(value, str) or len(value) % 2: raise ValueError("invalid hex")
    b = bytes.fromhex(value)
    if len(b) * 2 != len(value) or (n is not None and len(b) != n):
        raise ValueError("incorrect hex length")
    return b


def bits_target(bits):
    n = int(bits, 16) if isinstance(bits, str) else bits
    e, m = n >> 24, n & 0x007fffff
    if not m or n & 0x00800000: raise ValueError("invalid compact target")
    result = m << (8 * (e-3)) if e >= 3 else m >> (8 * (3-e))
    if not 0 < result < 1 << 256: raise ValueError("invalid target range")
    return result


def share_target(diff):
    d = Decimal(str(diff))
    if not d.is_finite() or d < 1: raise ValueError("difficulty must be >= 1")
    # Integer arithmetic avoids float/Decimal precision at the target boundary.
    num, den = d.as_integer_ratio()
    return DIFF1 * den // num


def merkle_root(leaves):
    if not leaves: raise ValueError("empty merkle tree")
    leaves = list(leaves)
    while len(leaves) > 1:
        if len(leaves) % 2: leaves.append(leaves[-1])
        leaves = [hash256(leaves[i] + leaves[i+1]) for i in range(0, len(leaves), 2)]
    return leaves[0]


def merkle_branch(txids):
    # Coinbase occupies index 0; its hash is supplied later per worker.
    level = [None] + list(txids)
    result = []
    while len(level) > 1:
        if len(level) % 2: level.append(level[-1])
        result.append(level[1])
        level = [None] + [hash256(level[i] + level[i+1]) for i in range(2, len(level), 2)]
    return result


def apply_branch(coinbase_hash, branch):
    for h in branch: coinbase_hash = hash256(coinbase_hash + h)
    return coinbase_hash


def notify_prevhash(display_hash):
    wire = hexbytes(display_hash, 32)[::-1]
    return b"".join(wire[i:i+4][::-1] for i in range(0, 32, 4)).hex()


def strip_witness(raw):
    """Return the exact legacy serialization for txid, validating boundaries."""
    if len(raw) < 10: raise ValueError("short transaction")
    p = 4
    witness = raw[4:6] == b"\x00\x01"
    if witness: p += 2

    def take(n):
        nonlocal p
        if n < 0 or p+n > len(raw): raise ValueError("truncated transaction")
        p += n

    def var():
        nonlocal p
        start = p
        take(1)
        v = raw[start]
        if v < 253: return v
        size = {253:2, 254:4, 255:8}[v]
        start = p
        take(size)
        n = int.from_bytes(raw[start:p], "little")
        if n > len(raw): raise ValueError("invalid transaction count/length")
        return n

    start = p
    ninputs = var()
    if not ninputs: raise ValueError("zero transaction inputs")
    for _ in range(ninputs):
        take(36)
        take(var())
        take(4)
    noutputs = var()
    for _ in range(noutputs):
        take(8)
        take(var())
    end = p
    if witness:
        for _ in range(ninputs):
            for _ in range(var()): take(var())
    lock = p
    take(4)
    if p != len(raw): raise ValueError("trailing transaction bytes")
    return raw[:4] + raw[start:end] + raw[lock:]


class RPCError(RuntimeError): pass


class RPC:
    def __init__(self, cfg):
        self.url = cfg["rpc_url"]
        # Never accept a remote RPC endpoint or proxy system RPC credentials.
        from urllib.parse import urlsplit
        parsed = urlsplit(self.url)
        if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "::1", "localhost") or parsed.username:
            raise ValueError("RPC URL must be a local HTTP endpoint")
        conf = {}
        for line in Path(cfg["rpc_conf"]).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("["): break
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                conf[key.strip()] = value.strip()
        user, password = conf.get("rpcuser"), conf.get("rpcpassword")
        if not user or not password: raise ValueError("RPC credentials missing from rpc_conf")
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        self.timeout = float(cfg.get("rpc_timeout", 10))
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, method, *params):
        data = json.dumps({"jsonrpc":"1.0", "id":"dgbbridge", "method":method, "params":params}).encode()
        req = urllib.request.Request(self.url, data=data, headers={"Authorization":self.auth, "Content-Type":"application/json"})
        try:
            with self.opener.open(req, timeout=self.timeout) as response: body = json.load(response)
        except urllib.error.HTTPError as exc:
            try: error = json.load(exc).get("error")
            except Exception: error = None
            raise RPCError(f"{method}: {error or 'HTTP '+str(exc.code)}") from None
        except (OSError, ValueError) as exc:
            raise RPCError(f"{method}: {exc}") from None
        if body.get("error") is not None: raise RPCError(f"{method}: {body['error']}")
        return body["result"]

    def template(self):
        # Request the same verified contract as in the Core console.
        return self.call("getblocktemplate", {"rules":GBT_RULES, "capabilities":["coinbasevalue", "proposal"]}, "sha256d")

    def payout(self, addr):
        result = self.call("validateaddress", addr)
        if not result.get("isvalid") or not result.get("scriptPubKey"): raise ValueError("invalid DigiByte payout address")
        script = hexbytes(result["scriptPubKey"])
        # Only accept actual standard spendable address outputs.
        if not script or script[0] == 0x6a: raise ValueError("invalid payout script")
        return script


@dataclass
class Work:
    id: str
    prev: str
    height: int
    version: int
    bits: str
    target: int
    mintime: int
    curtime: int
    value: int
    txs: tuple
    branch: tuple
    witness: bytes | None
    oracle: bytes | None
    aux: bytes
    created: float

    @classmethod
    def from_template(cls, t, jid, mask):
        if t.get("pow_algo") != "sha256d" or t.get("pow_algo_id") != 0:
            raise ValueError("Core returned a non-SHA-256d template")
        if "coinbasetxn" in t: raise ValueError("prebuilt coinbasetxn requires manual review; refusing to discard it")
        for rule in t["rules"]:
            if rule.startswith("!") and rule[1:] not in KNOWN_MANDATORY:
                raise ValueError(f"unsupported mandatory rule: {rule}")
        version = int(t["version"]) & 0xffffffff
        if version & 0xf00 != 0x200:
            raise ValueError("unexpected DigiByte SHA-256d version algorithm bits")
        protected = int(t.get("vbrequired", 0))
        for bit in t.get("vbavailable", {}).values():
            protected |= 1 << int(bit)
        if mask & protected:
            raise ValueError("version-rolling mask conflicts with current deployment; reduce mask and restart")
        if version & int(t.get("vbrequired", 0)) != int(t.get("vbrequired", 0)):
            raise ValueError("template missing required version bits")
        prev = t["previousblockhash"]
        hexbytes(prev, 32)
        bits = t["bits"]
        hexbytes(bits, 4)
        target = bits_target(bits)
        if int(t["target"], 16) != target: raise ValueError("Core bits/target mismatch")
        txs, txids = [], []
        for tx in t["transactions"]:
            raw = hexbytes(tx["data"])
            digest = hash256(strip_witness(raw))
            if "txid" not in tx or hexbytes(tx["txid"], 32) not in (digest, digest[::-1]):
                raise ValueError("template transaction txid mismatch")
            txs.append(raw); txids.append(digest)
        witness = hexbytes(t["default_witness_commitment"]) if "default_witness_commitment" in t else None
        oracle = hexbytes(t["default_oracle_commitment"]) if "default_oracle_commitment" in t else None
        if witness is not None:
            expected = b"\x6a\x24\xaa\x21\xa9\xed" + hash256(merkle_root([bytes(32)] + [hash256(tx) for tx in txs]) + bytes(32))
            if witness[:38] != expected: raise ValueError("witness commitment mismatch")
        elif any(tx != strip_witness(tx) for tx in txs):
            raise ValueError("witness transactions without commitment")
        if oracle is not None and (not oracle or oracle[0] != 0x6a):
            raise ValueError("unrecognized oracle commitment script")
        aux = b"".join(hexbytes(v) for v in t.get("coinbaseaux", {}).values())
        return cls(jid, prev, int(t["height"]), version, bits, target, int(t["mintime"]), int(t["curtime"]),
                   int(t["coinbasevalue"]), tuple(txs), tuple(merkle_branch(txids)), witness, oracle, aux, time.monotonic())

    def coinbase_parts(self, payout, tag):
        prefix = script_height(self.height) + self.aux + push(tag)
        # The combined extranonce is a script data push, not script opcodes.
        prefix += bytes([EX1_LEN + EX2_LEN])
        script_len = len(prefix) + EX1_LEN + EX2_LEN
        if not 2 <= script_len <= 100: raise ValueError("coinbase scriptSig out of range")
        first = u32(2) + b"\x01" + bytes(32) + b"\xff"*4 + compact(script_len) + prefix
        outs = [txout(self.value, payout)]
        if self.witness is not None: outs.append(txout(0, self.witness))
        if self.oracle is not None: outs.append(txout(0, self.oracle))
        second = b"\xff"*4 + compact(len(outs)) + b"".join(outs) + u32(0)
        return first, second

    def notify(self, payout, tag, clean):
        first, second = self.coinbase_parts(payout, tag)
        return [self.id, notify_prevhash(self.prev), first.hex(), second.hex(),
                [x.hex() for x in self.branch], f"{self.version:08x}", self.bits, f"{self.curtime:08x}", clean]

    def assemble(self, payout, tag, ex1, ex2, ntime, nonce, version):
        first, second = self.coinbase_parts(payout, tag)
        cb = first + ex1 + ex2 + second
        root = apply_branch(hash256(cb), self.branch)
        header = u32(version) + hexbytes(self.prev,32)[::-1] + root + u32(ntime) + u32(int(self.bits,16)) + u32(nonce)
        # Stratum coinbase is stripped; block coinbase carries reserved witness value.
        full_cb = cb
        if self.witness is not None: full_cb = cb[:4] + b"\x00\x01" + cb[4:-4] + b"\x01\x20" + bytes(32) + cb[-4:]
        return header, full_cb

    def block(self, header, cb):
        return header + compact(1 + len(self.txs)) + cb + b"".join(self.txs)


def rolled_version(base, mask, submitted):
    if submitted & ~mask: raise ValueError("submitted version bits outside negotiated mask")
    return (base & ~mask) | (submitted & mask)


class ProtocolError(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg


class Bridge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.rpc = RPC(cfg)
        self.mask = int(cfg.get("version_mask", "000fe000"),16)
        if self.mask & ~SAFE_MASK: raise ValueError("unsafe version mask")
        self.tag = cfg.get("coinbase_tag", "/DIY EleKtronics/").encode("ascii")
        if len(self.tag) > 50: raise ValueError("coinbase tag too long")
        self.diff = int(cfg.get("difficulty", 4096))
        self.worker_diffs = cfg.get("worker_difficulty", {})
        self.ip_diffs = cfg.get("ip_difficulty", {})
        for d in [self.diff, *self.worker_diffs.values(), *self.ip_diffs.values()]:
            if isinstance(d, bool) or not isinstance(d, int) or not 1 <= d <= 2**48: raise ValueError("invalid configured difficulty")
        self.allowed = [ipaddress.ip_network(n,strict=False) for n in cfg.get("allowed_clients",["127.0.0.1/32"])]
        if not self.allowed: raise ValueError("allowed_clients cannot be empty")
        self.jobs = OrderedDict()
        self.current = None
        self.clients = set()
        self.max_clients = int(cfg.get("max_clients",64))
        self.poll_seconds = float(cfg.get("block_poll_seconds", 0.5))
        self.refresh = float(cfg.get("template_refresh_seconds", 10))
        if not 0.25 <= self.poll_seconds <= 10 or not 1 <= self.refresh <= 60:
            raise ValueError("invalid poll/refresh interval")
        self.counter = 0
        self.chain_checked = False
        self.fixed_addr = cfg.get("payout_address", "")
        self.fixed_script = None
        self.address_cache = OrderedDict()
        self.wake = asyncio.Event()
        self.exnonce_seed = secrets.randbits(32)

    async def rpc_call(self, method, *params):
        return await asyncio.to_thread(self.rpc.call, method, *params)

    async def payout(self, address):
        if self.fixed_addr: return self.fixed_script or await asyncio.to_thread(self.rpc.payout,self.fixed_addr)
        if address not in self.address_cache:
            script = await asyncio.to_thread(self.rpc.payout, address)
            self.address_cache[address] = script
            if len(self.address_cache) > 512: self.address_cache.popitem(last=False)
        return self.address_cache[address]

    def next_nonce(self):
        self.exnonce_seed = (self.exnonce_seed + 1) & 0xffffffff
        return self.exnonce_seed.to_bytes(EX1_LEN,"big")

    async def poll(self):
        last = 0.0
        while True:
            try:
                if not self.chain_checked:
                    info = await self.rpc_call("getblockchaininfo")
                    if info["chain"] != self.cfg.get("network","main"):
                        raise RPCError("Core chain does not match configured network")
                    if info.get("initialblockdownload"): raise RPCError("Core still syncing")
                    if self.fixed_addr: self.fixed_script = await asyncio.to_thread(self.rpc.payout,self.fixed_addr)
                    self.chain_checked = True
                best = await self.rpc_call("getbestblockhash")
                if self.current is None or best != self.current.prev or time.monotonic()-last >= self.refresh:
                    t = await asyncio.to_thread(self.rpc.template)
                    self.counter += 1
                    job = Work.from_template(t, f"{self.counter:016x}", self.mask)
                    clean = (self.current is None or self.current.prev != job.prev
                             or self.current.oracle != job.oracle
                             or self.current.bits != job.bits or self.current.version != job.version)
                    if clean: self.jobs.clear()
                    self.current = job
                    self.jobs[job.id] = job
                    while len(self.jobs) > 16: self.jobs.popitem(last=False)
                    last = time.monotonic()
                    LOG.info("New job %s height=%d algo=sha256d net_diff=%.2f txns=%d segwit=%s oracle=%s clean=%s",
                             job.id, job.height, DIFF1/job.target, len(job.txs), bool(job.witness), bool(job.oracle), clean)
                    await asyncio.gather(*(c.push_job(job, clean) for c in list(self.clients)), return_exceptions=True)
            except (RPCError, ValueError, KeyError, TypeError, OSError) as exc:
                if self.current is not None: LOG.warning("Work paused: %s",exc)
                else: LOG.info("Waiting for valid Core template: %s",exc)
                self.current = None
                self.jobs.clear()
                # Recheck chain/sync state after a daemon outage.
                self.chain_checked = False
                await asyncio.sleep(2)
            try: await asyncio.wait_for(self.wake.wait(), self.poll_seconds)
            except asyncio.TimeoutError: pass
            self.wake.clear()

    async def handle(self, reader, writer):
        addr = writer.get_extra_info("peername")[0]
        if not any(ipaddress.ip_address(addr) in n for n in self.allowed) or len(self.clients) >= self.max_clients:
            LOG.warning("Connection refused from %s",addr)
            writer.close(); await writer.wait_closed(); return
        c = Client(self,reader,writer,addr)
        self.clients.add(c)
        LOG.info("Connected %s",addr)
        try: await c.run()
        except (OSError, asyncio.TimeoutError, ValueError, ConnectionError) as exc: LOG.debug("Client ended: %s",exc)
        finally:
            self.clients.discard(c)
            writer.close()
            try: await writer.wait_closed()
            except OSError: pass
            LOG.info("Disconnected %s worker=%s",addr,c.worker)

    async def serve(self):
        server = await asyncio.start_server(self.handle,self.cfg["listen_host"],int(self.cfg["listen_port"]),limit=16384)
        LOG.info("Stratum listening on %s:%s; waiting for synchronized DigiByte Core",self.cfg["listen_host"],self.cfg["listen_port"])
        async with server:
            await asyncio.gather(self.poll(),server.serve_forever())


class Client:
    def __init__(self, bridge, reader, writer, ip):
        self.b, self.reader, self.writer, self.ip = bridge,reader,writer,ip
        self.ex1 = bridge.next_nonce()
        self.subscribed = False
        self.ready = False
        self.worker = None
        self.script = None
        self.mask = 0
        self.rolling = False
        self.sent = OrderedDict()
        self.diff = bridge.diff
        self.target = share_target(self.diff)
        self.min_difficulty = 1
        self.lock = asyncio.Lock()

    async def send(self, msg):
        async with self.lock:
            self.writer.write(json.dumps(msg,separators=(",",":")).encode()+b"\n")
            await asyncio.wait_for(self.writer.drain(),5)

    async def answer(self, ident, result=None, error=None):
        await self.send({"id":ident,"result":result,"error":error})

    async def notification(self, method, params):
        await self.send({"id":None,"method":method,"params":params})

    async def push_job(self, job, clean):
        if not self.ready: return
        if clean: self.sent.clear()
        self.sent[job.id] = (job,set(),self.target,self.mask)
        while len(self.sent)>16: self.sent.popitem(last=False)
        try: await self.notification("mining.notify",job.notify(self.script,self.b.tag,clean))
        except (OSError, asyncio.TimeoutError): self.writer.close()

    async def start_work(self):
        if self.worker and self.subscribed:
            self.ready = False
            await self.notification("mining.set_difficulty",[self.diff])
            self.ready = True
            if self.b.current: await self.push_job(self.b.current,True)

    async def run(self):
        while not self.writer.is_closing():
            line = await asyncio.wait_for(self.reader.readline(),600)
            if not line: break
            ident = None
            try:
                msg = json.loads(line)
                if not isinstance(msg,dict): raise ProtocolError(20,"invalid request")
                ident = msg.get("id")
                p = msg.get("params",[])
                if not isinstance(p,list): raise ProtocolError(20,"params must be array")
                await self.dispatch(ident,msg.get("method"),p)
            except ProtocolError as exc: await self.answer(ident,False,[exc.code,exc.msg,None])
            except (ValueError,TypeError,IndexError,KeyError) as exc:
                await self.answer(ident,False,[20,"invalid request: "+str(exc)[:120],None])

    async def dispatch(self, ident, method, p):
        if method == "mining.configure":
            extensions = p[0]; settings = p[1]
            if not isinstance(extensions,list) or not isinstance(settings,dict): raise ValueError("invalid configure")
            out = {k:False for k in extensions if isinstance(k,str)}
            if "version-rolling" in extensions:
                proposed = int(settings.get("version-rolling.mask","ffffffff"),16)
                minimum = int(settings.get("version-rolling.min-bit-count",0))
                if not 0 <= proposed <= 0xffffffff or not 0 <= minimum <= 32: raise ValueError("bad version mask")
                mask = proposed & self.b.mask
                if mask and mask.bit_count() >= minimum:
                    self.mask, self.rolling = mask, True
                    out.update({"version-rolling":True,"version-rolling.mask":f"{mask:08x}"})
                else: self.mask,self.rolling = 0,False
            if "minimum-difficulty" in extensions:
                # Acknowledge only integer minima compatible with our config.
                d = int(settings.get("minimum-difficulty.value",1))
                if 1 <= d <= 2**48:
                    self.min_difficulty = max(d,self.min_difficulty)
                    self.diff = max(self.diff,d); self.target = share_target(self.diff)
                    out["minimum-difficulty"] = True
            await self.answer(ident,out)
            if self.worker: await self.start_work()
        elif method == "mining.subscribe":
            self.subscribed = True
            sid = self.ex1.hex()
            await self.answer(ident,[[["mining.set_difficulty",sid],["mining.notify",sid]],sid,EX2_LEN])
            await self.start_work()
        elif method == "mining.authorize":
            if not isinstance(p[0],str) or not 1 <= len(p[0]) <= 180: raise ProtocolError(24,"invalid worker")
            if self.worker and p[0] != self.worker: raise ProtocolError(24,"one worker per connection")
            if not self.b.chain_checked: raise ProtocolError(24,"node not ready; retry")
            worker = p[0]
            address = worker.split(".",1)[0]
            try: script = await self.b.payout(address)
            except (RPCError,ValueError) as exc: raise ProtocolError(24,str(exc))
            self.worker,self.script = worker,script
            self.diff = max(self.min_difficulty,int(self.b.worker_diffs.get(worker,self.b.ip_diffs.get(self.ip,self.b.diff))))
            self.target = share_target(self.diff)
            LOG.info("Authorized %s payout=%s diff=%d mask=%08x",worker,self.b.fixed_addr or address,self.diff,self.mask)
            await self.answer(ident,True)
            await self.start_work()
        elif method == "mining.submit":
            await self.submit(ident,p)
        elif method in ("mining.extranonce.subscribe","mining.suggest_difficulty"):
            # Fixed difficulty controlled by the operator; no extranonce changes.
            await self.answer(ident,method=="mining.extranonce.subscribe")
        else:
            raise ProtocolError(20,"unsupported method")

    async def submit(self, ident,p):
        if not self.worker or p[0] != self.worker: raise ProtocolError(24,"unauthorized worker")
        if not self.subscribed: raise ProtocolError(25,"not subscribed")
        if len(p) not in (5,6): raise ProtocolError(20,"bad submit length")
        jid = p[1]
        item = self.sent.get(jid)
        if item is None or jid not in self.b.jobs or not self.b.current:
            raise ProtocolError(21,"stale or unknown job")
        job, seen, target, mask = item
        if job.prev != self.b.current.prev: raise ProtocolError(21,"stale job")
        ex2 = hexbytes(p[2],EX2_LEN)
        ntime = int.from_bytes(hexbytes(p[3],4),"big")
        nonce = int.from_bytes(hexbytes(p[4],4),"big")
        if not job.mintime <= ntime <= max(int(time.time()),job.curtime)+120:
            raise ProtocolError(20,"invalid ntime")
        version = job.version
        if len(p)==6:
            if not self.rolling or not mask: raise ProtocolError(20,"version rolling not negotiated")
            version = rolled_version(version,mask,int.from_bytes(hexbytes(p[5],4),"big"))
        key = (ex2,ntime,nonce,version)
        if key in seen: raise ProtocolError(22,"duplicate share")
        header, cb = job.assemble(self.script,self.b.tag,self.ex1,ex2,ntime,nonce,version)
        h = hash256(header)
        value = int.from_bytes(h,"little")
        if value > target and value > job.target: raise ProtocolError(23,"low difficulty share")
        if len(seen) >= 20000:
            self.writer.close()
            return
        seen.add(key)
        diff = DIFF1/max(value,1)
        if value <= job.target:
            LOG.warning("BLOCK CANDIDATE height=%d hash=%s diff=%.3f worker=%s",job.height,h[::-1].hex(),diff,self.worker)
            try:
                result = await self.b.rpc_call("submitblock",job.block(header,cb).hex())
            except RPCError as exc:
                LOG.error("BLOCK SUBMISSION UNCONFIRMED height=%d hash=%s: %s",job.height,h[::-1].hex(),exc)
                raise ProtocolError(20,"block submission outcome unconfirmed; inspect bridge log")
            if result is None:
                LOG.warning("BLOCK ACCEPTED BY CORE height=%d hash=%s worker=%s",job.height,h[::-1].hex(),self.worker)
                self.b.wake.set()
            else:
                LOG.error("BLOCK REJECTED height=%d reason=%s",job.height,result)
                raise ProtocolError(20,"block rejected: "+str(result))
        LOG.info("share ok job=%s height=%d diff=%.2f/%d worker=%s",jid,job.height,diff,self.diff,self.worker)
        await self.answer(ident,True)


def load_config(path):
    with open(path,encoding="utf-8-sig") as f: return json.load(f)


async def check(bridge,address):
    """Mainnet-safe proposal validation: never calls submitblock."""
    info = await bridge.rpc_call("getblockchaininfo")
    if info.get("initialblockdownload") or info["chain"] != bridge.cfg.get("network","main"):
        raise RPCError("Core not synchronized on configured network")
    payout = await asyncio.to_thread(bridge.rpc.payout,address)
    t = await asyncio.to_thread(bridge.rpc.template)
    job = Work.from_template(t,"check",bridge.mask)
    header, cb = job.assemble(payout,bridge.tag,bytes(EX1_LEN),bytes(EX2_LEN),job.curtime,0,job.version)
    result = await bridge.rpc_call("getblocktemplate",{"mode":"proposal","rules":GBT_RULES,"data":job.block(header,cb).hex()},"sha256d")
    LOG.info("Proposal height=%d algo=sha256d txns=%d segwit=%s oracle=%s result=%s",
             job.height,len(job.txs),bool(job.witness),bool(job.oracle),result)
    if result is not None: raise RPCError("Core did not approve candidate proposal: "+str(result))
    LOG.info("PROPOSAL VALIDATED (no PoW or actual block submission)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config",default="pool.conf")
    ap.add_argument("--check",metavar="DGB_ADDRESS",help="validate a one-off block proposal, without submitting it")
    args = ap.parse_args()
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s [%(levelname)s] %(message)s",
                        handlers=[logging.StreamHandler(),RotatingFileHandler("logs/bridge.log",maxBytes=5_000_000,backupCount=3,encoding="utf-8")])
    try:
        b = Bridge(load_config(args.config))
        asyncio.run(check(b,args.check) if args.check else b.serve())
    except KeyboardInterrupt: LOG.info("Bridge stopped")
    except (RPCError,ValueError,OSError,KeyError) as exc:
        LOG.error("%s",exc)
        raise SystemExit(1)


if __name__ == "__main__": main()
