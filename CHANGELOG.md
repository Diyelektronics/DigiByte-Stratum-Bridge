# Changelog

## v1.0.0-beta — 2026-12-26

First publicly prepared beta release.

- Native direct DigiByte SHA-256d Stratum V1 solo mining bridge.
- SegWit witness and DigiDollar oracle commitments preserved in coinbase.
- Core-validated payout addresses and independent share validation.
- BIP310 version rolling, explicit template algorithm selection, fixed
  per-worker/IP difficulty, duplicate rejection and rapid tip polling.
- Live Core proposal validation and real dual-Bitaxe share verification.
- Tested Python 3.12 on Windows; Windows installation and shutdown/restart
  instructions, troubleshooting, and repeatable tests.
- Known limits: no observed mined mainnet block yet, no full-size ASIC
  hardware validation, no variable difficulty, ZMQ or TLS.
