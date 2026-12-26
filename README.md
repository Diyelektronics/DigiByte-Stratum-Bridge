# DIY EleKtronics DigiByte Stratum Bridge

**v1.0.0-beta — real Bitaxe shares and live block proposals verified; mined mainnet block acceptance pending.**

> Independent community project by DIY EleKtronics. Not affiliated with DigiByte Core or Bitaxe.

Self-hosted, direct solo mining of DigiByte (DGB) using SHA-256d ASIC hardware.
DigiByte Core supplies mining templates and accepts candidate blocks; miners
connect using Stratum V1. No external pool, reward splitting, pool fee or
private wallet key is required by the bridge.

## Scope

- Python 3.12+, Windows-first setup, standard-library implementation.
- Bitaxe and other compatible Stratum V1 SHA-256d ASIC miners.
- Multiple simultaneous connections, independently assigned extranonces.
- Per-worker or per-IP fixed share difficulty and share validation.
- BIP310 version-rolling negotiation with a restricted mask.
- Fast local best-tip polling and refreshed templates.
- DigiByte multi-algo selection via explicit SHA-256d GBT requests.
- Full transaction templates, stripped coinbase for Stratum, serialized witness
  coinbase for block submission, exact DigiDollar oracle commitment outputs.
- Miner username selects a Core-validated DigiByte payout address, unless an
  optional fixed payout address is configured.
- Candidate block logs and direct HTTP RPC submission to Core.

## Important limitations

This is a public beta, not a claim of production readiness. During live testing
on Windows with DigiByte Core and two Bitaxes running official v2.15.4 firmware,
Core accepted a SHA-256d block proposal with both SegWit and DigiDollar oracle
commitments. The bridge verified actual miner shares; two dashboard snapshots
after the firmware update showed 56 accepted / 0 rejected and 245 accepted /
1 duplicate. All seven automated tests also passed on Windows.

A successfully mined and submitted mainnet block has not yet been observed.
Larger ASICs are intended targets but have not been hardware-tested in this
release. See [TESTING.md](TESTING.md) for the precise scope of validation.
Before using real hashpower, validate a fresh block proposal through your Core
node. No claim of profitability is made.

The bridge fails closed on unexpected mandatory rules, mismatched hashes,
unsupported prebuilt coinbase transactions, or a version mask conflicting with
a pending/required deployment. It requests SegWit and DigiDollar oracle work;
the oracle script is copied exactly when Core supplies it. It never invents
an oracle commitment or handles oracle keys. The fixed difficulty setting is
operator-managed; automatic variable difficulty, ZMQ, TLS, a web dashboard,
and mining accounting are not yet implemented. Duplicate detection is scoped
to each issued job and connection; it is not global deduplication across work
refreshes. Only one authorized worker
is allowed per TCP connection.

## Quick start

Clone the repository, copy `pool.conf.example` to `pool.conf`, configure your
local Core data path and run the automated tests and block proposal preflight.
The example defaults to loopback access, port 3338, share difficulty 1024 and
the version mask `1f7fe000` used in the successful Bitaxe tests.

## Installation

See [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md) and
[TROUBLESHOOTING.md](TROUBLESHOOTING.md).

Run the tests:
```powershell
python -m unittest discover -s tests -v
```

## How it works

DigiByte Core (loopback RPC) → bridge → LAN Stratum V1 ASIC miners.
The bridge constructs the payout coinbase, verifies submitted candidate
headers, and submits a full block if it reaches the network target. Accepted
shares are a health indicator, not partial block rewards. The only potential
reward is a valid block that remains on the active chain and matures.

A username is normally `YOUR_DGB_ADDRESS.worker1`. Never enter a private key
or seed phrase. If a fixed payout address is set in pool.conf, all miners on
that bridge are paid to that address regardless of their username. Verify the
payout address before enabling miners.

## Safety and network exposure

Leave RPC bound to loopback; never expose it to the internet. The example
Stratum configuration also binds to loopback until you explicitly select a LAN
address and authorize miners. Restrict the Windows firewall to known mining
devices. Keep pool.conf, credentials, logs and blockchain data out of Git.

## Technical references

- [DigiByte Core](https://github.com/DigiByte-Core/digibyte)
- [DigiDollar mining integration guide](https://github.com/ousdstablecoin/digibyte-Data/blob/develop/DIGIDOLLAR_MINING_INTEGRATION_GUIDE.md)
- [BIP 22](https://github.com/bitcoin/bips/blob/master/bip-0022.mediawiki)
- [BIP 23](https://github.com/bitcoin/bips/blob/master/bip-0023.mediawiki)
- [BIP 141](https://github.com/bitcoin/bips/blob/master/bip-0141.mediawiki)
- [BIP 145](https://github.com/bitcoin/bips/blob/master/bip-0145.mediawiki)
- [BIP 310](https://github.com/bitcoin/bips/blob/master/bip-0310.mediawiki)

DIY EleKtronics
- [YouTube](https://www.youtube.com/@DIYELEKTRONICKITS)
- [GitHub](https://github.com/Diyelektronics)
- [Ko-fi](https://ko-fi.com/diyelektronics)
