#!/usr/bin/env python3
"""
Build the OnePlus 6 (SDM845) Fedora kernel .config using an exclusion-based
approach on top of the exact matching official Fedora aarch64 kernel config:

  1. Base:      Official Fedora aarch64 kernel config (pinned to matching kernel version)
  2. Exclude:   Disable irrelevant non-SDM845 hardware buses/SoCs/NICs/GPUs/panels/
                codecs/camera-sensors/KUnit/module-signing-force (keeps 100% of Fedora
                non-hardware subsystems + Rust + Android Binder/BinderFS intact!)
  3. Overlay 1: Upstream arch/arm64/configs/sdm845.config from sdm845-mainline/linux
  4. Overlay 2: Minimal OnePlus 6 boot-protection fragment (oneplus6-boot.config)
"""

import argparse
import re
import sys
from pathlib import Path

CONFIG_LINE_RE = re.compile(r"^(CONFIG_[A-Za-z0-9_]+)=(.+)$")
UNSET_LINE_RE = re.compile(r"^# (CONFIG_[A-Za-z0-9_]+) is not set$")

# Top-level buses, server hardware, non-QCOM SoCs, test suites, and signing/lockdown
# policies to disable in Stage 2 (before sdm845.config re-enables SDM845 hardware).
EXCLUDE_EXACT = {
    # Non-existent buses / server platforms on OnePlus 6 (cascades off ~2500+ drivers)
    "CONFIG_ACPI",
    "CONFIG_PCI",
    "CONFIG_PCIEPORTBUS",
    "CONFIG_XEN",
    "CONFIG_INFINIBAND",
    "CONFIG_ATA",
    "CONFIG_SCSI_LOWLEVEL",
    "CONFIG_SCSI_FC_ATTRS",
    "CONFIG_ISDN",
    "CONFIG_CAN",
    "CONFIG_HAMRADIO",
    "CONFIG_MEDIA_DIGITAL_TV_SUPPORT",
    "CONFIG_MEDIA_ANALOG_TV_SUPPORT",
    "CONFIG_MEDIA_RADIO_SUPPORT",
    "CONFIG_MEDIA_SDR_SUPPORT",
    "CONFIG_DVB_CORE",
    "CONFIG_ETHERNET",
    # Non-QCOM/Atheros WLAN vendors (OnePlus 6 uses ath10k_snoc WCN3990)
    "CONFIG_WLAN_VENDOR_ADMTEK",
    "CONFIG_WLAN_VENDOR_ATMEL",
    "CONFIG_WLAN_VENDOR_BROADCOM",
    "CONFIG_WLAN_VENDOR_INTEL",
    "CONFIG_WLAN_VENDOR_INTERSIL",
    "CONFIG_WLAN_VENDOR_MARVELL",
    "CONFIG_WLAN_VENDOR_MEDIATEK",
    "CONFIG_WLAN_VENDOR_MICROCHIP",
    "CONFIG_WLAN_VENDOR_PURELIFI",
    "CONFIG_WLAN_VENDOR_RALINK",
    "CONFIG_WLAN_VENDOR_REALTEK",
    "CONFIG_WLAN_VENDOR_RSI",
    "CONFIG_WLAN_VENDOR_SILABS",
    "CONFIG_WLAN_VENDOR_ST",
    "CONFIG_WLAN_VENDOR_TI",
    "CONFIG_WLAN_VENDOR_ZYDAS",
    "CONFIG_WLAN_VENDOR_QUANTENNA",
    "CONFIG_ATH9K",
    "CONFIG_ATH9K_HTC",
    "CONFIG_ATH6KL",
    "CONFIG_ATH11K",
    "CONFIG_ATH12K",
    "CONFIG_RC_CORE",
    "CONFIG_ATALK",
    "CONFIG_CEPH_FS",
    "CONFIG_AFS_FS",
    "CONFIG_GFS2_FS",
    "CONFIG_OCFS2_FS",
    "CONFIG_DLM",
    "CONFIG_DM_VDO",
    "CONFIG_WERROR",
    # Unrelated audio / GPU / display subsystems
    "CONFIG_SND_PCI",
    "CONFIG_SND_HDA",
    "CONFIG_SND_SOC_SOF_TOPLEVEL",
    "CONFIG_SND_SOC_INTEL_SST_TOPLEVEL",
    "CONFIG_SND_SOC_AMD_ACP",
    "CONFIG_SND_SOC_FSL_ASOC_CARD",
    "CONFIG_DRM_NOUVEAU",
    "CONFIG_DRM_AMDGPU",
    "CONFIG_DRM_RADEON",
    "CONFIG_DRM_VIRTIO_GPU",
    "CONFIG_DRM_PANFROST",
    "CONFIG_DRM_PANTHOR",
    "CONFIG_DRM_LIMA",
    "CONFIG_DRM_ETNAVIV",
    "CONFIG_DRM_VC4",
    "CONFIG_DRM_V3D",
    "CONFIG_DRM_TEGRA",
    "CONFIG_DRM_ROCKCHIP",
    "CONFIG_DRM_MEDIATEK",
    "CONFIG_DRM_SUN4I",
    "CONFIG_DRM_MESON",
    "CONFIG_DRM_EXYNOS",
    "CONFIG_DRM_HISI_HIBMC",
    "CONFIG_DRM_HISI_KIRIN",
    # Tests, debug bloat, Red Hat signing certs & lockdown
    "CONFIG_KUNIT",
    "CONFIG_MODULE_SIG_ALL",
    "CONFIG_MODULE_SIG_FORCE",
    "CONFIG_SECURITY_LOCKDOWN_LSM",
    "CONFIG_DEBUG_INFO_BTF_MODULES",
    "CONFIG_DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT",
    "CONFIG_DEBUG_INFO_DWARF5",
    "CONFIG_DEBUG_INFO_DWARF4",
}

# Prefix-based hardware exclusions (applied BEFORE sdm845.config & oneplus6-boot.config,
# so any driver needed by SDM845 / OnePlus 6 is cleanly re-enabled in Stage 3/4).
EXCLUDE_PREFIXES = (
    # All non-Qualcomm ARM64 SoC platforms
    "CONFIG_ARCH_",
    # Other phones'/boards' panels, display bridges, audio codecs, camera sensors,
    # touchscreens, regulators, RTCs, LEDs, HWMON sensors
    "CONFIG_DRM_PANEL_",
    "CONFIG_DRM_BRIDGE_",
    "CONFIG_SND_SOC_",
    "CONFIG_VIDEO_",
    "CONFIG_TOUCHSCREEN_",
    "CONFIG_REGULATOR_",
    "CONFIG_RTC_DRV_",
    "CONFIG_LEDS_",
    "CONFIG_SENSORS_",
    "CONFIG_CHARGER_",
    "CONFIG_BATTERY_",
    "CONFIG_PINCTRL_",
    "CONFIG_COMMON_CLK_",
    "CONFIG_CLK_",
    "CONFIG_PHY_",
    "CONFIG_INTERCONNECT_",
    "CONFIG_RESET_",
    "CONFIG_MFD_",
    "CONFIG_GPIO_",
    "CONFIG_I2C_",
    "CONFIG_SPI_",
    "CONFIG_SERIAL_",
    "CONFIG_PWM_",
    "CONFIG_IIO_",
)

# Exceptions to EXCLUDE_PREFIXES: NEVER strip these core/Qualcomm/SDM845/USB/video-class symbols!
KEEP_IN_STAGE2_PREFIXES = (
    "CONFIG_ARCH_QCOM",
    "CONFIG_ARCH_MMAP_",
    "CONFIG_ARCH_HAS_",
    "CONFIG_ARCH_SUPPORTS_",
    "CONFIG_ARCH_USE_",
    "CONFIG_ARCH_WANTS_",
    "CONFIG_ARCH_ENABLE_",
    "CONFIG_ARCH_SELECT_",
    "CONFIG_ARCH_KEEP_",
    "CONFIG_ARCH_STACKWALK",
    "CONFIG_ARCH_DMA_",
    "CONFIG_ARCH_PROC_",
    "CONFIG_ARCH_FLATMEM_",
    "CONFIG_ARCH_SPARSEMEM_",
    "CONFIG_ARCH_FORCE_",
    "CONFIG_ARCH_MEMORY_",
    "CONFIG_ARCH_MHP_",
    "CONFIG_ARCH_NR_",
    "CONFIG_ARCH_SUSPEND_",
    "CONFIG_ARCH_HIBERNATION_",
    "CONFIG_ARCH_CLOCKSOURCE_",
    # Keep Qualcomm / SDM845 / WCD / WSA / LPASS / QDSP6 / MAX98927 / USB-video-class / generic subsystems
    "CONFIG_SND_SOC_QCOM",
    "CONFIG_SND_SOC_SDM845",
    "CONFIG_SND_SOC_QDSP6",
    "CONFIG_SND_SOC_LPASS",
    "CONFIG_SND_SOC_WCD",
    "CONFIG_SND_SOC_WSA",
    "CONFIG_SND_SOC_MAX98927",
    "CONFIG_SND_SOC_BT_SCO",
    "CONFIG_SND_SOC_HDMI_CODEC",
    "CONFIG_SND_SOC_DMIC",
    "CONFIG_SND_SOC_COMPRESS",
    "CONFIG_SND_SOC_TOPOLOGY",
    "CONFIG_VIDEO_DEV",
    "CONFIG_VIDEO_V4L2",
    "CONFIG_VIDEO_QCOM_",
    "CONFIG_VIDEO_CAMSS",
    "CONFIG_VIDEO_VENUS",
    "CONFIG_VIDEO_USB",
    "CONFIG_USB_VIDEO_CLASS",
    "CONFIG_REGULATOR_QCOM_",
    "CONFIG_REGULATOR_RPMH",
    "CONFIG_REGULATOR_FIXED_VOLTAGE",
    "CONFIG_REGULATOR_GPIO",
    "CONFIG_REGULATOR_VCTRL",
    "CONFIG_RTC_DRV_PM8XXX",
    "CONFIG_LEDS_CLASS",
    "CONFIG_LEDS_TRIGGERS",
    "CONFIG_LEDS_TRIGGER_",
    "CONFIG_LEDS_QCOM_",
    "CONFIG_LEDS_GPIO",
    "CONFIG_LEDS_PWM",
    "CONFIG_CHARGER_QCOM_",
    "CONFIG_BATTERY_QCOM_",
    "CONFIG_BATTERY_BQ27XXX",
    "CONFIG_PINCTRL_QCOM",
    "CONFIG_PINCTRL_SDM845",
    "CONFIG_PINCTRL_MSM",
    "CONFIG_PINCTRL_SPMI",
    "CONFIG_PINCTRL_LPASS",
    "CONFIG_COMMON_CLK_QCOM",
    "CONFIG_SDM_GCC_845",
    "CONFIG_SDM_CAMCC_845",
    "CONFIG_SDM_DISPCC_845",
    "CONFIG_SDM_GPUCC_845",
    "CONFIG_SDM_LPASSCC_845",
    "CONFIG_SDM_VIDEOCC_845",
    "CONFIG_QCOM_CLK_",
    "CONFIG_CLK_QCOM",
    "CONFIG_PHY_QCOM_",
    "CONFIG_INTERCONNECT_QCOM",
    "CONFIG_RESET_QCOM_",
    "CONFIG_MFD_QCOM_",
    "CONFIG_MFD_SPMI_PMIC",
    "CONFIG_MFD_SYSCON",
    "CONFIG_MFD_WCD934X",
    "CONFIG_GPIO_QCOM_",
    "CONFIG_GPIO_WCD934X",
    "CONFIG_GPIO_SYSFS",
    "CONFIG_GPIO_CDEV",
    "CONFIG_GPIOLIB",
    "CONFIG_I2C_QCOM_",
    "CONFIG_I2C_CHARDEV",
    "CONFIG_I2C_MUX",
    "CONFIG_I2C_HID",
    "CONFIG_I2C_ALGOBIT",
    "CONFIG_SPI_QCOM_",
    "CONFIG_SPI_SPIDEV",
    "CONFIG_SERIAL_QCOM_",
    "CONFIG_SERIAL_MSM",
    "CONFIG_SERIAL_CORE",
    "CONFIG_SERIAL_DEV_",
    "CONFIG_SERIAL_8250",
    "CONFIG_PWM_SYSFS",
    "CONFIG_PWM_QCOM",
    "CONFIG_IIO_BUFFER",
    "CONFIG_IIO_TRIGGER",
    "CONFIG_IIO_KFIFO_BUF",
    "CONFIG_IIO_SYSFS_TRIGGER",
    "CONFIG_DRM_BRIDGE_CONNECTOR",
    "CONFIG_DRM_PANEL_BRIDGE",
)

# Substrings always excluded from Fedora base (test modules, etc.)
EXCLUDE_SUBSTRINGS = (
    "_KUNIT_TEST",
    "_SELFTEST",
    "CRYPTO_DEV_",
)


def parse_config(path: Path) -> dict[str, str]:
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


def should_exclude(sym: str) -> bool:
    if sym in EXCLUDE_EXACT:
        return True
    if any(sub in sym for sub in EXCLUDE_SUBSTRINGS):
        return True
    if sym.startswith(EXCLUDE_PREFIXES):
        if sym.startswith(KEEP_IN_STAGE2_PREFIXES):
            return False
        return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fedora", required=True, type=Path, help="Official Fedora aarch64 kernel config")
    parser.add_argument("--sdm845", required=True, type=Path, help="Upstream arch/arm64/configs/sdm845.config")
    parser.add_argument("--boot", required=True, type=Path, help="Minimal OnePlus 6 boot-protection fragment")
    parser.add_argument("--output", required=True, type=Path, help="Merged output .config")
    args = parser.parse_args()

    fedora_lines = args.fedora.read_text(encoding="utf-8").splitlines()
    merged = parse_config(args.fedora)
    sdm845_cfg = parse_config(args.sdm845)
    boot_cfg = parse_config(args.boot)

    # Stage 2: Exclude irrelevant non-SDM845 hardware / tests / signing policies
    excluded = 0
    for sym, val in list(merged.items()):
        if val in ("y", "m") and should_exclude(sym):
            merged[sym] = "n"
            excluded += 1

    # Stage 3: Overlay upstream arch/arm64/configs/sdm845.config
    for sym, val in sdm845_cfg.items():
        merged[sym] = val

    # Stage 4: Overlay minimal OnePlus 6 boot protection
    for sym, val in boot_cfg.items():
        merged[sym] = val

    # Emit output
    emitted: set[str] = set()
    out_lines: list[str] = []

    def fmt(sym: str, val: str) -> str:
        if val == "n":
            return f"# {sym} is not set"
        return f"{sym}={val}"

    for raw in fedora_lines:
        stripped = raw.strip()
        m = CONFIG_LINE_RE.match(stripped) or UNSET_LINE_RE.match(stripped)
        if m:
            sym = m.group(1)
            if sym in emitted:
                continue
            emitted.add(sym)
            out_lines.append(fmt(sym, merged[sym]))
        else:
            out_lines.append(raw)

    extra = sorted(sym for sym in merged if sym not in emitted)
    if extra:
        out_lines.append("")
        out_lines.append("# --- Overlaid from sdm845.config + oneplus6-boot.config ---")
        for sym in extra:
            out_lines.append(fmt(sym, merged[sym]))

    args.output.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    y_cnt = sum(1 for v in merged.values() if v == "y")
    m_cnt = sum(1 for v in merged.values() if v == "m")
    print(
        f"build-kernel-config: excluded={excluded} sdm845={len(sdm845_cfg)} "
        f"boot={len(boot_cfg)} -> pre-olddefconfig =y:{y_cnt} =m:{m_cnt}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
