# Security

This beta is intended for trusted local networks, not Internet-facing pool
hosting. Keep RPC on loopback, use a unique RPC password, and keep Stratum
restricted to explicitly allowed mining device IPs and the host firewall.
Do not port-forward either service.

Never commit your real pool.conf, Core configuration, wallet files, credentials,
or logs. Use a receiving address, never a wallet seed or private key.

For a reproducible vulnerability or invalid-block concern, contact DIY
EleKtronics privately before posting sensitive system details. Include a
minimal example, version, and sanitized evidence. There is no guaranteed
response or production-support SLA.
