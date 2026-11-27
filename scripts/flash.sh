#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGES_DIR="${1:-${ROOT_DIR}/out/images}"

UBOOT_IMG="${IMAGES_DIR}/u-boot-oneplus-enchilada.img"
ESP_IMG="${IMAGES_DIR}/fedora_esp.img"
ROOTFS_IMG="${IMAGES_DIR}/fedora_rootfs.img"

for f in "${UBOOT_IMG}" "${ESP_IMG}" "${ROOTFS_IMG}"; do
    if [ ! -f "$f" ]; then
        echo "ERROR: Missing image: $f"
        exit 1
    fi
done

command -v fastboot >/dev/null || { echo "ERROR: fastboot not found in PATH"; exit 1; }

echo ">>> Waiting for OnePlus 6 (sdm845) in fastboot mode..."
PRODUCT="$(fastboot getvar product 2>&1 || true)"
echo "${PRODUCT}"
if ! echo "${PRODUCT}" | grep -q "sdm845"; then
    echo "ERROR: Connected device does not report product=sdm845. Aborting."
    exit 1
fi

echo ""
echo "About to flash Fedora onto OnePlus 6 (enchilada):"
echo "  - Erase dtbo_a / dtbo_b"
echo "  - boot (all slots) <- ${UBOOT_IMG}"
echo "  - system_b         <- ${ESP_IMG}"
echo "  - userdata         <- ${ROOTFS_IMG}"
echo ""
read -rp "Type YES to continue: " CONFIRM
if [ "${CONFIRM}" != "YES" ]; then
    echo "Cancelled."
    exit 0
fi

echo ">>> [1/5] Erasing dtbo_a and dtbo_b..."
fastboot erase dtbo_a
fastboot erase dtbo_b

echo ">>> [2/5] Flashing U-Boot to boot_a and boot_b..."
fastboot flash boot "${UBOOT_IMG}" --slot=all

echo ">>> [3/5] Flashing EFI System Partition to system_b..."
fastboot flash system_b "${ESP_IMG}"

echo ">>> [4/5] Erasing and flashing Fedora rootfs to userdata (-S 256M)..."
fastboot erase userdata
fastboot -S 256M flash userdata "${ROOTFS_IMG}"

echo ">>> [5/5] Rebooting device..."
fastboot reboot
