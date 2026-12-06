# Tart (Primary macOS VM Runtime)

## Overview
- Uses Apple `Virtualization.framework` (near-native performance) with pre-built OCI images (`ghcr.io/cirruslabs/macos-tahoe-base:latest`, `macOS 26.6.2 / 25G83`).
- Comes with Setup Assistant completed, `admin` user with passwordless `sudo`, `SIP disabled`, and `tart-guest-agent` preinstalled.
- License: **FSL-1.1-ALv2** (internal dev/CI OK).

## Verified Commands (Mac mini & MBP)
```bash
# Clone ephemeral VM from stopped golden baseline (~0.04s APFS CoW)
tart clone tart-tahoe-clean tart-wt1
tart set tart-wt1 --cpu 4 --memory 6144

# Boot headless:
# - On MBP, default NAT gives 192.168.64.x
# - On Mac mini, if host bridge100 NAT lacks DHCP, use --net-bridged=en0 for LAN IP
tart run tart-wt1 --no-graphics --net-bridged=en0 &

# Wait for Virtio guest agent (works even without IP)
until tart exec tart-wt1 true 2>/dev/null; do sleep 1; done

# Run commands & capture GUI screenshot
tart exec tart-wt1 sw_vers
tart exec tart-wt1 screencapture -x /tmp/guest.png
tart exec tart-wt1 cat /tmp/guest.png > ./guest.png

# Stream binary into Guest without SCP/SSH
tart exec -i tart-wt1 sh -c 'cat > /tmp/xs && chmod +x /tmp/xs' < /path/to/xs

# Always clean up ephemeral VMs on 16 GiB hosts
tart stop tart-wt1 && tart delete tart-wt1
```

## Multi-Worktree TCC Pre-Seeding (Inside SIP-off Guest Only)
```bash
tart exec tart-wt1 sh -c '
  codesign -f -s - -i one.xross.wt1 /tmp/probe1
  sudo -n sqlite3 "/Library/Application Support/com.apple.TCC/TCC.db" "
    INSERT OR REPLACE INTO access
      (service, client, client_type, auth_value, auth_reason, auth_version, indirect_object_identifier, flags)
    VALUES
      (\"kTCCServiceScreenCapture\", \"one.xross.wt1\", 0, 2, 4, 1, \"UNUSED\", 0),
      (\"kTCCServiceAccessibility\", \"one.xross.wt1\", 0, 2, 4, 1, \"UNUSED\", 0);
  "
'
```
