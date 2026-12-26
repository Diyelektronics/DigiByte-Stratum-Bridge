# DigiByte Stratum Bridge v1.0.0-beta

The first DIY EleKtronics public beta for direct DigiByte SHA-256d solo mining
using DigiByte Core and Stratum V1 ASIC miners.

## Highlights

- Self-hosted: no external pool or pool fee.
- Explicit DigiByte SHA-256d template selection.
- SegWit and DigiDollar oracle-aware coinbase construction.
- BIP310 ASICBoost negotiation and independently validated shares.
- Fixed per-miner difficulty and restricted LAN access.
- Python standard library only.
- Windows setup, testing, troubleshooting and restart instructions.

## Verified

Windows automated checks: 7/7 passed. DigiByte Core validated a live
oracle-aware block proposal. Two actual Bitaxes submitted valid shares.
After firmware troubleshooting, snapshots showed 56/56 and 245/246 accepted
shares, respectively.

## Beta limitations

An actual network-difficulty mainnet block submission has not yet been
observed. Full-size ASIC hardware is not yet tested. Start with one miner,
verify your payout address and block proposal, and review the troubleshooting
guide before adding more hashpower.

See INSTALL-WINDOWS.md and TESTING.md.
