import asyncio
import json
import logging
import struct
import tempfile
import time
import unittest
from pathlib import Path

from stratum_server import (Bridge, Work, EX1_LEN, EX2_LEN, DIFF1, apply_branch, bits_target,
                            hash256, merkle_branch, merkle_root, notify_prevhash, rolled_version,
                            share_target, strip_witness, txout, u32, compact)

# Exact commitment and header fields supplied by DigiByte Core 9.26.6
# on the development machine, 2026-12-26.
TEMPLATE = {
    "version":536871426,"rules":["csv","!segwit","taproot","digidollar","algolock","!digidollar-oracle"],
    "vbavailable":{},"vbrequired":0,"previousblockhash":"72d3c54d54167f786ef4e22b84dc4820facf563b5195b8d4545d7dbb92fdfc27",
    "transactions":[],"coinbaseaux":{},"coinbasevalue":24242734113,
    "target":"000000000000000669ee00000000000000000000000000000000000000000000",
    "mintime":1798284241,"curtime":1798284296,"bits":"190669ee","height":24803730,"pow_algo_id":0,"pow_algo":"sha256d",
    "default_witness_commitment":"6a24aa21a9ede2f61c3f71d1defd3fa999dfa36953755c690689799962b48bebd836974e8cf9",
    "default_oracle_commitment":"6abf01034c5a050000b314003d760900bc0800000000000060a32f6b000000005e02de21c3895594ad780271e67701ff8eb237bbcb7bd5b7fd324ab82a74ba8f3419713fd97ad1f492a0f18252554255e18ae8579d7acba34cc27e8f3fc0e13f"
}
PAYOUT = bytes.fromhex("76a914"+"42"*20+"88ac") # Synthetic script; never use for actual payout.
MASK = 0x000fe000
TAG = b"/DIY EleKtronics/"


class Serialization(unittest.TestCase):
    def setUp(self):
        self.job = Work.from_template(TEMPLATE,"001",MASK)

    def test_live_template(self):
        job = self.job
        self.assertEqual(job.version,0x20000202)
        self.assertEqual(job.target,bits_target(TEMPLATE["bits"]))
        a,b = job.coinbase_parts(PAYOUT,TAG)
        ex1,ex2 = b"\x11"*EX1_LEN,b"\x22"*EX2_LEN
        cb = a+ex1+ex2+b
        self.assertIn(txout(job.value,PAYOUT),cb)
        for key in ("default_witness_commitment","default_oracle_commitment"):
            output = txout(0,bytes.fromhex(TEMPLATE[key]))
            self.assertEqual(cb.count(output),1)
        hdr,full = job.assemble(PAYOUT,TAG,ex1,ex2,job.curtime,0,job.version)
        self.assertEqual(len(hdr),80)
        self.assertEqual(hdr[4:36],bytes.fromhex(job.prev)[::-1])
        self.assertEqual(hdr[36:68],hash256(cb))
        self.assertEqual(strip_witness(full),cb)
        self.assertEqual(full[-38:-4],b"\x01\x20"+bytes(32))
        self.assertEqual(job.block(hdr,full)[80],1)

    def test_optional_oracle(self):
        t = dict(TEMPLATE); del t["default_oracle_commitment"]
        j = Work.from_template(t,"1",MASK)
        self.assertIsNone(j.oracle)
        self.assertNotIn(bytes.fromhex(TEMPLATE["default_oracle_commitment"]),j.coinbase_parts(PAYOUT,TAG)[1])

    def test_fail_closed(self):
        for updates in ({"pow_algo":"scrypt"},{"coinbasetxn":{"data":"aa"}},{"version":0x20000302},
                        {"rules":["!unknown"]},{"target":"01"},{"vbavailable":{"newfork":15}},
                        {"default_witness_commitment":"6a00"}):
            with self.subTest(updates=updates),self.assertRaises(ValueError):
                Work.from_template(dict(TEMPLATE,**updates),"1",MASK)

    def test_merkle(self):
        coinbase = hash256(b"coinbase")
        for n in range(20):
            txids = [hash256(bytes([i])) for i in range(n)]
            self.assertEqual(apply_branch(coinbase,merkle_branch(txids)),merkle_root([coinbase]+txids))

    def test_nonempty_witness(self):
        vin = bytes.fromhex("01"+"11"*32+"00000000"+"00"+"ffffffff")
        vout = b"\x01"+txout(100,PAYOUT)
        raw = u32(2)+b"\x00\x01"+vin+vout+b"\x01\x01\x42"+u32(0)
        stripped = u32(2)+vin+vout+u32(0)
        self.assertEqual(strip_witness(raw),stripped)
        witness = b"\x6a\x24\xaa\x21\xa9\xed"+hash256(merkle_root([bytes(32),hash256(raw)])+bytes(32))
        t = dict(TEMPLATE,transactions=[{"data":raw.hex(),"txid":hash256(stripped)[::-1].hex()}],
                 default_witness_commitment=witness.hex())
        j = Work.from_template(t,"1",MASK)
        self.assertEqual(j.branch,(hash256(stripped),))
        hdr,cb = j.assemble(PAYOUT,TAG,bytes(4),bytes(8),j.curtime,0,j.version)
        self.assertEqual(hdr[36:68],hash256(hash256(strip_witness(cb))+hash256(stripped)))
        self.assertEqual(j.block(hdr,cb),hdr+b"\x02"+cb+raw)

    def test_version_and_hash_order(self):
        self.assertEqual(rolled_version(0x20000202,MASK,0x00002000),0x20002202)
        with self.assertRaises(ValueError): rolled_version(0x20000202,MASK,0x00000100)
        self.assertEqual(notify_prevhash("00000000000000000009a5fbe17ed811f49ef03ae883cc88f6baeb51852ab3ac"),
                         "852ab3acf6baeb51e883cc88f49ef03ae17ed8110009a5fb0000000000000000")
        self.assertEqual(share_target(4096),DIFF1//4096)
        # Bitcoin genesis block verifies SHA256d header endian convention.
        h=bytes.fromhex("01000000"+"00"*32+"3ba3edfd7a7b12b27ac72c3e67768f617fc81bc3888a51323a9fb8aa4b1e5e4a"+
                        "29ab5f49ffff001d1dac2b7c")
        self.assertEqual(hash256(h)[::-1].hex(),"000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f")


class MockRPC:
    def __init__(self): self.submitted=[]
    def payout(self,address):
        if address!="testDGBaddress": raise ValueError("invalid address")
        return PAYOUT
    def call(self,method,*params):
        if method=="submitblock":
            self.submitted.append(bytes.fromhex(params[0])); return None
        raise AssertionError(method)


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_asic_handshake_and_candidate_submission(self):
        with tempfile.TemporaryDirectory() as d:
            conf=Path(d)/"digibyte.conf"; conf.write_text("rpcuser=test\nrpcpassword=test\n")
            b=Bridge({"rpc_url":"http://127.0.0.1:14022","rpc_conf":str(conf),"difficulty":4096,"allowed_clients":["127.0.0.1/32"]})
            b.rpc=MockRPC(); b.chain_checked=True
            # Synthetic easy target to exercise candidate submission end-to-end.
            t=dict(TEMPLATE,bits="207fffff",target=f"{bits_target('207fffff'):064x}",curtime=int(time.time()),mintime=int(time.time())-1)
            j=Work.from_template(t,"1",MASK); b.current=j; b.jobs[j.id]=j
            server=await asyncio.start_server(b.handle,"127.0.0.1",0)
            port=server.sockets[0].getsockname()[1]
            r,w=await asyncio.open_connection("127.0.0.1",port)
            async def call(i,method,p):
                w.write(json.dumps({"id":i,"method":method,"params":p}).encode()+b"\n"); await w.drain()
                return await recv()
            async def recv(): return json.loads(await asyncio.wait_for(r.readline(),3))
            cfg=await call(1,"mining.configure",[["version-rolling"],{"version-rolling.mask":"1fffe000","version-rolling.min-bit-count":2}])
            self.assertEqual(cfg["result"]["version-rolling.mask"],"000fe000")
            sub=await call(2,"mining.subscribe",["ASIC test"]); ex1=bytes.fromhex(sub["result"][1])
            auth=await call(3,"mining.authorize",["testDGBaddress.rig","x"])
            self.assertTrue(auth["result"])
            self.assertEqual((await recv())["params"],[4096])
            notify=await recv(); self.assertEqual(notify["method"],"mining.notify")
            self.assertEqual(notify["params"],j.notify(PAYOUT,TAG,True))
            ex2=bytes(8); v=rolled_version(j.version,MASK,0x2000)
            for nonce in range(100):
                hdr,cb=j.assemble(PAYOUT,TAG,ex1,ex2,j.curtime,nonce,v)
                if int.from_bytes(hash256(hdr),"little")<=j.target: break
            p=["testDGBaddress.rig",j.id,ex2.hex(),f"{j.curtime:08x}",f"{nonce:08x}","00002000"]
            self.assertTrue((await call(4,"mining.submit",p))["result"])
            self.assertEqual(b.rpc.submitted,[j.block(hdr,cb)])
            self.assertEqual((await call(5,"mining.submit",p))["error"][0],22)
            w.close(); await w.wait_closed(); server.close(); await server.wait_closed()

if __name__=="__main__": unittest.main()
