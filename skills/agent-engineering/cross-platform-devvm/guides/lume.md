# Lume (macOS Apple Silicon VM Runtime)

## Storage & IPSW
- Store IPSWs and active VM disks on local APFS volumes (never Google Drive sync dirs, SMB, or exFAT).
- Keep >= 80 GiB and >= 15% free space on the host volume.
- When using `--storage <path>`, pass `--storage` consistently to `get`, `run`, `ssh`, `sip`, `clone`, `delete`.

## Clean vs Permissive Baselines
- **Clean (`SIP on`)**: Used for first-launch consent, permission denial/revocation, and upgrade tests.
- **Permissive (`SIP off`)**: Disposable test Guest only (`lume sip off <vm> --yes`). Never weaken Host SIP or Host TCC.
- Always shut down a baseline VM before `lume clone <base> <new-name>`, and verify unique node identity/SSH host keys in clones.
