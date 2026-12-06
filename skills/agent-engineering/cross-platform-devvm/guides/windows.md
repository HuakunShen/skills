# Windows Test Desktops (Native & QEMU VM)

## Native Windows 11 (`rog16-native`)
- SSH runs in Session 0 (`services`), where `EnumWindows` and GUI tools cannot see the user desktop.
- Register and run `cua-driver serve` in the interactive user session (`Session 1` console/RDP):
  - `cua-driver.exe autostart enable`
  - `cua-driver.exe autostart kick`
- Verify via `cua-driver.exe status` and `cua-driver.exe call get_screen_size`.

## UFO Windows VM (`ufo-windows`)
- Official `cua sb create windows` uses Windows Server 2022 evaluation media (smoke test only, not Windows 11 desktop acceptance).
- Formal Windows 11 acceptance requires a licensed Windows 11 ISO (`--iso <path>`) with virtual TPM/UEFI and VirtIO drivers.
