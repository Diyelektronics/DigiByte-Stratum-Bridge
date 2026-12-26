# Release validation — v1.0.0-beta

Testing performed December 26, 2026, on Windows with Python 3.12.10, against a
synchronized DigiByte Core 9.26.6 mainnet node and real Bitaxe miners.

## What was verified

| Test | Result |
|---|---|
| Python serialization/unit tests, including mock Stratum integration | 7/7 passed |
| Authenticated loopback DigiByte Core RPC | Passed |
| Explicit SHA-256d block template / pow_algo_id 0 | Passed |
| Live block proposal validation | Passed at height 24,803,877 |
| Live proposal SegWit witness commitment | Present, validated |
| Live proposal DigiDollar oracle commitment | Present, validated |
| Real Stratum V1 connections and ASICBoost negotiation | Passed |
| Independent SHA-256d share validation from two Bitaxes | Passed |
| Duplicate rejection | Observed |
| Template updates including templates with transactions | Observed |
| Actual network-difficulty mined mainnet block submission | Not yet observed |
| Industrial/full-size ASIC hardware validation | Not yet performed |

The validated live proposal contained zero non-coinbase transactions. The
automated suite separately tests nonempty synthetic witness transactions
and their txid-based merkle branch. Live templates with transactions were
processed during mining; this is not a claim that a transaction-containing
mainnet block was mined or accepted.

## Two-miner snapshot

Both miners were configured with share difficulty 1024 and version mask
`1f7fe000`, running official ESP-Miner v2.15.4 firmware after troubleshooting.

| Miner | Average hashrate | Accepted | Rejected |
|---|---:|---:|---:|
| Bitaxe Gamma 601 | 1.07 TH/s | 56 | 0 |
| Second Bitaxe | 1.12 TH/s | 245 | 1 duplicate |

The figures are dashboard snapshots, not a controlled equal-duration
benchmark. Independent share validation was also confirmed in bridge logs.
No wallet keys, payout addresses, private RPC details or logs from the
operator's installation are included in this repository.

## Release threshold

Beta marks successful initial real hardware validation. It does not claim a
mainnet block has been won, accepted or matured. Verify a proposal on your own
node and monitor miner shares before deploying substantial hashpower.

## Repeat the checks

```powershell
python -m unittest discover -s tests -v
python stratum_server.py --check YOUR_DGB_RECEIVING_ADDRESS
```

The check validates a proposal, not its proof of work. A synthetic mock
candidate in unit test output is not a real mined block.
