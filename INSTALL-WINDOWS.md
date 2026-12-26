# Windows installation (v1.0.0-beta)

This is a Windows-first public beta. Do not skip the live proposal preflight.
A genuine mined mainnet block has not yet been observed.

## 1. Prerequisites

Install DigiByte Core from the official project. Synchronize the chosen
network. Install Python 3.12 or newer and Git. Verify:

```powershell
python --version
git --version
```

## 2. Core data directory and RPC settings

In the Core RPC console, run `getrpcinfo` to find the log path and actual data
directory. Preserve existing settings and back up the config before editing.
The following Core config settings are needed (do not use the placeholder
password literally):

```ini
server=1
rpcuser=dgbbridge
rpcpassword=YOUR_UNIQUE_RANDOM_PASSWORD
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcport=14022
algo=sha256d
```

The bridge reads credentials from this file; it never requires a wallet key.
Restart Core and wait for indexing/synchronization to finish. In its console:

```text
getblocktemplate '{"rules":["segwit","digidollar-oracle"]}' sha256d
```

Verify `pow_algo` is `sha256d` and `pow_algo_id` is 0.

## 3. Bridge directory

Clone the repository (or extract a release ZIP) to a suitable folder. The
following example uses the D: drive. Change the path if using another drive.

```powershell
git clone https://github.com/Diyelektronics/DigiByte-Stratum-Bridge.git D:\DigiByte-Stratum-Bridge
```

```powershell
Set-Location "D:\DigiByte-Stratum-Bridge"
Copy-Item pool.conf.example pool.conf
notepad pool.conf
```

If the node uses a different data directory, update rpc_conf. In JSON paths
use forward slashes or escaped backslashes. Verify rpc_url and network.

The sample restricts the bridge to loopback. Keep these defaults for the
preflight test.

## 4. Run automated tests

```powershell
python -m unittest discover -s tests -v
```

## 5. Validate a block proposal before mining

Replace YOUR_DGB_ADDRESS with a real, verified DigiByte receiving address
that you control, without any angle brackets. From the bridge directory run:

```powershell
python stratum_server.py --check YOUR_DGB_ADDRESS
```

The bridge obtains a new template, builds a candidate, and asks Core to
validate its block proposal. It does not submit a mined block, spend funds,
or require mining hardware. A successful proposal is evidence of the checked
block structure, not successful proof-of-work or actual block acceptance.
If Core rejects the proposal or tip changes, stop and investigate; retry after
a tip change. Do not bypass errors.

## 6. Enable LAN access

Find the host IPv4 address and known ASIC addresses. Edit pool.conf:

- listen_host: set the bridge PC's actual LAN IPv4 address.
- listen_port: 3338 (or another unused TCP port).
- allowed_clients: list specific miner IPs with /32 suffix; e.g.
  ["192.168.1.20/32","192.168.1.21/32"] (replace examples with real addresses).
- payout_address: leave blank if each worker username begins with its DGB
  address; alternatively set one verified address for all workers.
- difficulty: 1024 was used in the successful Bitaxe test; 4096 is another
  sensible fixed starting value. Larger ASICs should use higher values to
  keep share traffic reasonable. For example, 262144 is about one share
  every 11 seconds on a 100 TH/s ASIC (actual intervals vary).
- ip_difficulty: example {"192.168.1.20":262144} for a higher-hashrate ASIC
  (replace example IP and tune from observed share rates).
- worker_difficulty: full username keyed override, preferred over IP override.

Keep the tested `1f7fe000` version mask initially. It excludes DigiByte's
algorithm field and bit 23; the bridge also refuses a conflicting pending
or required version bit. Do not use an unrestricted Bitcoin-wide mask.
Tested Bitaxes used official AxeOS/ESP-Miner v2.15.4. See the troubleshooting
guide if older firmware generates repeated shares.

In **administrator PowerShell**, create an inbound rule limited to real ASIC
addresses AND the actual Windows private network. Example (replace IPs):

```powershell
New-NetFirewallRule -DisplayName "DGB Stratum - Authorized ASICs" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 3338 -RemoteAddress 192.168.1.20,192.168.1.21 -Profile Private
```

No router port forwarding is required.

## 7. Start the bridge

```powershell
Set-Location "D:\DigiByte-Stratum-Bridge"
python stratum_server.py
```

Wait for "New job" and verify algo=sha256d. Verify the listening IP/port.

## 8. Configure one ASIC first

- Protocol: Stratum TCP
- Host: the bridge PC's LAN IP (not 127.0.0.1)
- Port: 3338
- Worker username: YOUR_DGB_ADDRESS.Bitaxe1
- Password: x (not a wallet password)

Confirm the bridge authorizes that worker, reports the intended payout
address, negotiates version rolling, and accepts shares. Then verify difficulty
and connection stability before adding more miners.

## 9. Restart after complete computer shutdown

Start DigiByte Core first. Wait for the node to finish loading and synchronize.
Open a new PowerShell window:

```powershell
Set-Location "D:\DigiByte-Stratum-Bridge"
python stratum_server.py
```

The bridge reads the same pool.conf. Miners typically reconnect automatically.
Stop the bridge with Ctrl+C. Stop Core normally rather than killing it.
