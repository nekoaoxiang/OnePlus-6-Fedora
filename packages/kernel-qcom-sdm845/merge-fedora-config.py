#!/usr/bin/env python3
"""
Merge non-hardware subsystem options from official Fedora aarch64 kernel config
on top of the postmarketOS SDM845 hardware config.

Design principles:
1. Keep postmarketOS SDM845 config as the hardware/SoC driver foundation (keeps
   build time ~10 min, module footprint small, and preserves SDM845 =y/=m quirks).
2. Automatically import non-hardware Fedora userspace subsystems (Android/BinderFS,
   SELinux/Landlock, full Netfilter/nftables/TPROXY/NFQUEUE/TC/VPN, filesystems,
   containers/cgroups/BPF, DM/crypto, ZRAM/ZSWAP, vhost/vsock, common USB/HID).
3. Never downgrade an option that pmOS already enabled as '=y' to '=m' or 'n'.
4. Never pull in Rust, KUnit/selftests, debug/sanitizers, module-signing certs,
   kernel lockdown, or unrelated server/PCIe/SoC hardware drivers.
5. Apply a tiny device-specific overrides file last.
"""

import argparse
import re
import sys
from pathlib import Path

CONFIG_LINE_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.+)$")
UNSET_LINE_RE = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")

# Non-hardware subsystem prefixes to import from official Fedora aarch64 config
ALLOW_PREFIXES = (
    # Android / Waydroid
    "CONFIG_ANDROID_BINDER",
    "CONFIG_PSI",
    "CONFIG_MEMFD_CREATE",
    # Security / SELinux / Landlock / Audit / Keys
    "CONFIG_SECURITY_SELINUX",
    "CONFIG_SECURITY_LANDLOCK",
    "CONFIG_SECURITY_NETWORK",
    "CONFIG_SECURITY_YAMA",
    "CONFIG_AUDIT",
    "CONFIG_KEYS",
    "CONFIG_ENCRYPTED_KEYS",
    "CONFIG_TRUSTED_KEYS",
    "CONFIG_USER_DECRYPTED_DATA",
    # Boot / Firmware / Binfmt / Memory compression
    "CONFIG_FW_LOADER_COMPRESS",
    "CONFIG_EFI_ZBOOT",
    "CONFIG_BINFMT_MISC",
    "CONFIG_ZRAM",
    "CONFIG_ZSWAP",
    "CONFIG_ZPOOL",
    "CONFIG_ZSMALLOC",
    "CONFIG_Z3FOLD",
    # Containers / Cgroups / Namespaces / BPF / Seccomp
    "CONFIG_CGROUP_",
    "CONFIG_MEMCG",
    "CONFIG_BLK_CGROUP",
    "CONFIG_CFS_BANDWIDTH",
    "CONFIG_NAMESPACES",
    "CONFIG_USER_NS",
    "CONFIG_PID_NS",
    "CONFIG_IPC_NS",
    "CONFIG_NET_NS",
    "CONFIG_UTS_NS",
    "CONFIG_TIME_NS",
    "CONFIG_BPF",
    "CONFIG_NET_CLS_BPF",
    "CONFIG_NET_ACT_BPF",
    "CONFIG_SECCOMP",
    # Networking / Netfilter / nftables / iptables / TPROXY / NFQUEUE / TC / VPN
    "CONFIG_NETFILTER_",
    "CONFIG_NF_",
    "CONFIG_NFT_",
    "CONFIG_IP_NF_",
    "CONFIG_IP6_NF_",
    "CONFIG_BRIDGE_NF_",
    "CONFIG_BRIDGE_EBT_",
    "CONFIG_IP_SET",
    "CONFIG_IP_VS",
    "CONFIG_NET_SCH_",
    "CONFIG_NET_CLS_",
    "CONFIG_NET_ACT_",
    "CONFIG_NET_EMATCH",
    "CONFIG_NET_IFE",
    "CONFIG_NET_L3_MASTER_DEV",
    "CONFIG_NET_VRF",
    "CONFIG_NET_IPIP",
    "CONFIG_NET_IPGRE",
    "CONFIG_NET_IPVTI",
    "CONFIG_NET_FOU",
    "CONFIG_NET_UDP_TUNNEL",
    "CONFIG_NET_FAILOVER",
    "CONFIG_TCP_CONG_",
    "CONFIG_DEFAULT_CUBIC",
    "CONFIG_INET_DIAG",
    "CONFIG_INET_TCP_DIAG",
    "CONFIG_INET_UDP_DIAG",
    "CONFIG_INET_RAW_DIAG",
    "CONFIG_INET_ESP",
    "CONFIG_INET_AH",
    "CONFIG_INET_IPCOMP",
    "CONFIG_INET_XFRM_",
    "CONFIG_INET6_ESP",
    "CONFIG_INET6_AH",
    "CONFIG_INET6_IPCOMP",
    "CONFIG_INET6_TUNNEL",
    "CONFIG_IPV6_SIT",
    "CONFIG_IPV6_TUNNEL",
    "CONFIG_IPV6_GRE",
    "CONFIG_IPV6_VTI",
    "CONFIG_IPV6_MULTIPLE_TABLES",
    "CONFIG_IPV6_MROUTE",
    "CONFIG_IP_ADVANCED_ROUTER",
    "CONFIG_IP_MULTIPLE_TABLES",
    "CONFIG_IP_ROUTE_",
    "CONFIG_IP_MROUTE",
    "CONFIG_IP_PIMSM",
    "CONFIG_XFRM_",
    "CONFIG_TUN",
    "CONFIG_TAP",
    "CONFIG_WIREGUARD",
    "CONFIG_BRIDGE",
    "CONFIG_VLAN_8021Q",
    "CONFIG_VETH",
    "CONFIG_MACVLAN",
    "CONFIG_MACVTAP",
    "CONFIG_IPVLAN",
    "CONFIG_IPVTAP",
    "CONFIG_VXLAN",
    "CONFIG_GENEVE",
    "CONFIG_BAREUDP",
    "CONFIG_BONDING",
    "CONFIG_DUMMY",
    "CONFIG_IFB",
    "CONFIG_PPP",
    "CONFIG_L2TP",
    "CONFIG_MPLS_",
    "CONFIG_MPTCP",
    # Filesystems / DM / Loop / Crypto
    "CONFIG_EXT4_",
    "CONFIG_BTRFS_",
    "CONFIG_XFS_",
    "CONFIG_F2FS_",
    "CONFIG_EXFAT_",
    "CONFIG_VFAT_",
    "CONFIG_FAT_",
    "CONFIG_NTFS3_",
    "CONFIG_SQUASHFS",
    "CONFIG_EROFS_",
    "CONFIG_OVERLAY_FS",
    "CONFIG_FUSE_",
    "CONFIG_VIRTIO_FS",
    "CONFIG_ISO9660_",
    "CONFIG_JOLIET",
    "CONFIG_ZISOFS",
    "CONFIG_UDF_",
    "CONFIG_HFS_",
    "CONFIG_HFSPLUS_",
    "CONFIG_NFS_",
    "CONFIG_NFSD",
    "CONFIG_CIFS",
    "CONFIG_SMB_",
    "CONFIG_9P_FS",
    "CONFIG_AUTOFS_",
    "CONFIG_TMPFS_",
    "CONFIG_EFIVAR_FS",
    "CONFIG_CONFIGFS_FS",
    "CONFIG_FS_VERITY",
    "CONFIG_FS_ENCRYPTION",
    "CONFIG_QUOTA",
    "CONFIG_FSCACHE",
    "CONFIG_CACHEFILES",
    "CONFIG_BLK_DEV_DM",
    "CONFIG_DM_",
    "CONFIG_BLK_DEV_LOOP",
    "CONFIG_BLK_DEV_NBD",
    "CONFIG_BLK_DEV_MD",
    "CONFIG_MD_",
    "CONFIG_CRYPTO_",
    "CONFIG_CRC",
    # Virtualization / Vhost / VSock
    "CONFIG_VHOST_",
    "CONFIG_VSOCKETS",
    "CONFIG_VIRTIO_VSOCKETS",
    "CONFIG_VIRTIO_NET",
    "CONFIG_VIRTIO_BLK",
    "CONFIG_VIRTIO_CONSOLE",
    # Common desktop USB/HID/audio peripherals (not PCIe/server hardware)
    "CONFIG_USB_SERIAL",
    "CONFIG_USB_ACM",
    "CONFIG_USB_PRINTER",
    "CONFIG_USB_STORAGE",
    "CONFIG_USB_UAS",
    "CONFIG_USB_NET_",
    "CONFIG_USB_RTL8150",
    "CONFIG_USB_RTL8152",
    "CONFIG_USB_LAN78XX",
    "CONFIG_USB_USBNET",
    "CONFIG_USB_VIDEO_CLASS",
    "CONFIG_SND_USB_AUDIO",
    "CONFIG_SND_DUMMY",
    "CONFIG_INPUT_UINPUT",
    "CONFIG_HID_GENERIC",
    "CONFIG_HID_MULTITOUCH",
    "CONFIG_UHID",
)

# Substrings/prefixes that must NEVER be pulled in from Fedora config
DENY_SUBSTRINGS = (
    "_RUST",
    "RUST_",
    "_KUNIT",
    "_TEST",
    "_SELFTEST",
    "_DEBUG",
    "DEBUG_",
    "_BENCHMARK",
    "_SAMPLE",
    "CRYPTO_DEV_",
    "CRYPTO_MANAGER_DISABLE_TESTS",
    "CRYPTO_FIPS",
    "MODULE_SIG",
    "SYSTEM_TRUSTED",
    "SYSTEM_BLACKLIST",
    "LOCK_DOWN",
    "SECURITY_LOCKDOWN",
    "IMA_",
    "EVM_",
    "INTEGRITY_",
    "KASAN",
    "UBSAN",
    "KCSAN",
    "BPF_PRELOAD",
    "XFS_ONLINE_SCRUB",
    "DM_VERITY_VERIFY_ROOTHASH_SIG",
    "DM_INTEGRITY",
    "TRUSTED_KEYS_TPM",
    "TRUSTED_KEYS_TEE",
    "TRUSTED_KEYS_CAAM",
    "TRUSTED_KEYS_DCP",
    "BPF_LSM",
    "CIFS_DEBUG",
    "NFS_DEBUG",
    "NFSD_V2",
    "BTRFS_DEBUG",
    "BTRFS_ASSERT",
    "XFS_WARN",
    "XFS_ASSERT",
    "F2FS_CHECK_FS",
    "EXT4_DEBUG",
    "AUDIT_ARCH",
)

# Specific symbols to skip from Fedora import (handled by base or overrides)
DENY_EXACT = {
    "CONFIG_ANDROID_BINDER_IPC_RUST",
    "CONFIG_BPF_UNPRIV_DEFAULT_OFF",
    "CONFIG_DM_UEVENT",
    "CONFIG_BRIDGE_CFM",
    "CONFIG_BRIDGE_MRP",
    "CONFIG_USB_SERIAL_WWAN",  # selected automatically by drivers that need it
    "CONFIG_NET_SCH_ETF",
    "CONFIG_NET_SCH_TAPRIO",
}


def parse_config(path: Path) -> dict[str, str]:
    """Return mapping of CONFIG_FOO -> value ('y', 'm', 'n', '"str"', '123')."""
    cfg: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = CONFIG_LINE_RE.match(line)
        if m:
            cfg[m.group(1)] = m.group(2)
            continue
        m = UNSET_LINE_RE.match(line)
        if m:
            cfg[m.group(1)] = "n"
    return cfg


def is_allowed_fedora_symbol(sym: str) -> bool:
    if sym in DENY_EXACT:
        return False
    if any(bad in sym for bad in DENY_SUBSTRINGS):
        return False
    return sym.startswith(ALLOW_PREFIXES)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, type=Path, help="postmarketOS SDM845 base config")
    parser.add_argument("--fedora", required=True, type=Path, help="Official Fedora aarch64 kernel config")
    parser.add_argument("--overrides", required=False, type=Path, help="Minimal device-specific overrides")
    parser.add_argument("--output", required=True, type=Path, help="Merged output .config")
    args = parser.parse_args()

    base_lines = args.base.read_text(encoding="utf-8").splitlines()
    base_cfg = parse_config(args.base)
    fedora_cfg = parse_config(args.fedora)
    override_cfg = parse_config(args.overrides) if args.overrides and args.overrides.exists() else {}

    merged: dict[str, str] = dict(base_cfg)
    imported_new = 0
    imported_upgraded = 0

    for sym, fval in sorted(fedora_cfg.items()):
        if fval not in ("y", "m"):
            continue
        if not is_allowed_fedora_symbol(sym):
            continue

        bval = base_cfg.get(sym, "n")
        if bval == "y":
            # Never downgrade a pmOS built-in option to module
            continue
        if bval == fval:
            continue

        merged[sym] = fval
        if bval == "n":
            imported_new += 1
        else:
            imported_upgraded += 1

    # Switch default TCP congestion control from pmOS westwood to Fedora cubic
    if merged.get("CONFIG_DEFAULT_CUBIC") == "y":
        merged["CONFIG_DEFAULT_WESTWOOD"] = "n"
        merged["CONFIG_DEFAULT_TCP_CONG"] = '"cubic"'

    # Apply device-specific overrides last (full authority)
    for sym, oval in override_cfg.items():
        merged[sym] = oval

    # Emit output preserving base ordering, then appending newly introduced symbols
    emitted: set[str] = set()
    out_lines: list[str] = []

    def format_entry(sym: str, val: str) -> str:
        if val == "n":
            return f"# {sym} is not set"
        return f"{sym}={val}"

    for raw in base_lines:
        stripped = raw.strip()
        m = CONFIG_LINE_RE.match(stripped) or UNSET_LINE_RE.match(stripped)
        if m:
            sym = m.group(1)
            if sym in emitted:
                continue
            emitted.add(sym)
            out_lines.append(format_entry(sym, merged[sym]))
        else:
            out_lines.append(raw)

    extra_syms = sorted(sym for sym in merged if sym not in emitted)
    if extra_syms:
        out_lines.append("")
        out_lines.append("# --- Imported from official Fedora aarch64 config + device overrides ---")
        for sym in extra_syms:
            out_lines.append(format_entry(sym, merged[sym]))

    args.output.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(
        f"merge-fedora-config: base={len(base_cfg)} fedora={len(fedora_cfg)} "
        f"imported_new={imported_new} upgraded_m_to_y={imported_upgraded} "
        f"overrides={len(override_cfg)} -> total_written={len(merged)}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
