# Troubleshooting

## Core RPC errors

- **-28 Sorting / Processing block index**: Core is initializing. Wait.
- **401 Unauthorized**: Verify rpc_conf points to the active Core configuration
  and that it contains the correct values. Restart Core after configuration
  changes. Do not paste passwords in logs or public issues.
- **Connection refused**: Check Core is running with server=1, rpcbind set to
  loopback and the configured RPC port. Test with
  `Test-NetConnection 127.0.0.1 -Port 14022`.
- **Wrong algorithm**: Do not mine. Check Core supports the explicit GBT
  SHA-256d parameter and returns pow_algo_id=0.
- **Proposal failed**: Inspect the exact error. A competing new tip can make a
  proposal stale. If reproducible, keep the miners disconnected. Do not
  bypass mandatory rule or commitment validation.

## Miners cannot connect

Check pool.conf listen_host, listen_port, miner IP allowlist, Windows private
network profile and the restricted firewall rule. Use the real bridge LAN
address, not the loopback address, in ASIC configuration. A worker normally
starts with its valid DGB receiving address. Never use a seed or private key.

## Shares

"share ok" verifies a submitted header meets its assigned share target
(or the network target). It is not a payout. A new tip or updated oracle
commitment invalidates old jobs. Some stale submissions are normal. A persistent
low-difficulty or malformed-share error requires reviewing the ASIC's Stratum
behavior and the negotiated mask. Do not widen the version mask arbitrarily.

## Block candidates

"BLOCK CANDIDATE" means the computed header meets the template's network
target. "BLOCK ACCEPTED BY CORE" means submitblock returned null; the block
can still become stale or orphaned, and reward maturity is separate.
"BLOCK REJECTED" or "BLOCK SUBMISSION UNCONFIRMED" requires inspection via
Core RPC and the bridge log; do not treat it as a reward.

## Logs

logs/bridge.log contains rotating logs. Redact addresses and private network
details when sharing logs publicly. No RPC password should be included.

## Excessive duplicate shares on Bitaxe

In the initial real-hardware test, one Gamma 601 using an older modified
v2.10.0-based firmware reported excessive duplicate shares (6 accepted /
57 duplicates in a dashboard snapshot). A second miner using official
v2.15.4 reported 245 accepted / 1 duplicate. After updating the first miner
to the same official firmware and rebooting it, a new dashboard snapshot
showed 56 accepted / 0 rejected with unchanged bridge settings.
This suggests a device firmware compatibility issue; it does not establish
that every duplicate was caused by the same defect.

Check the board model, installed firmware and AxeOS compatibility. Use only
official releases appropriate for the device. Do not flash a factory image
during a normal OTA update. Current unified firmware embeds AxeOS in the
application binary; consult the release notes for your hardware.

- [Official ESP-Miner releases](https://github.com/bitaxeorg/ESP-Miner/releases)
- [Reported Bitaxe duplicate-result issue #1820](https://github.com/bitaxeorg/ESP-Miner/issues/1820)

Do not disable duplicate validation to make rejection counters look better.
Compare two miners at the same difficulty and version mask, and confirm
the bridge's independent `share ok` lines.

## After a complete shutdown

Start DigiByte Core, wait for synchronization and the end of index loading,
then open PowerShell, change into the bridge's actual installation directory,
and run `python stratum_server.py`. Retain the same private pool.conf.
