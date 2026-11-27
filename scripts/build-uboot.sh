#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/config/versions.env"

CACHE_DIR="${ROOT_DIR}/out/cache"
IMAGES_DIR="${ROOT_DIR}/out/images"
UBOOT_SRC="${CACHE_DIR}/u-boot-${UBOOT_TAG}"
BUILDER_IMAGE="localhost/oneplus6-uboot-builder:f${FEDORA_VER}"

mkdir -p "${CACHE_DIR}" "${IMAGES_DIR}"

if [ ! -d "${UBOOT_SRC}/.git" ]; then
    echo ">>> Cloning U-Boot (${UBOOT_TAG}) from ${UBOOT_REPO}..."
    rm -rf "${UBOOT_SRC}"
    git clone --depth=1 --branch "${UBOOT_TAG}" "${UBOOT_REPO}" "${UBOOT_SRC}"
fi

# Pick host-native Fedora 45 base image
BASE_IMAGE="registry.fedoraproject.org/fedora:${FEDORA_VER}"
if [ "$(uname -m)" = "x86_64" ] && podman image exists "localhost/fedora-amd64:${FEDORA_VER}"; then
    BASE_IMAGE="localhost/fedora-amd64:${FEDORA_VER}"
fi

if ! podman image exists "${BUILDER_IMAGE}"; then
    echo ">>> Building U-Boot cross-compiler container (${BUILDER_IMAGE})..."
    EXTRA_PKGS=""
    if [ "$(uname -m)" = "x86_64" ]; then
        EXTRA_PKGS="gcc-aarch64-linux-gnu"
    fi
    podman build -t "${BUILDER_IMAGE}" -f - "${ROOT_DIR}" <<EOF
FROM ${BASE_IMAGE}
RUN dnf -y install \
        bison flex make gcc bc dtc \
        android-tools openssl-devel \
        gnutls-devel xxd python3 python3-setuptools \
        python3-pyelftools python3-cryptography swig \
        ${EXTRA_PKGS} \
    && dnf clean all
EOF
fi

echo ">>> Compiling U-Boot for OnePlus 6 (enchilada)..."
podman run --rm \
    -v "${UBOOT_SRC}:/src:Z" \
    -v "${IMAGES_DIR}:/out:Z" \
    -w /src \
    "${BUILDER_IMAGE}" \
    bash -c '
        set -euo pipefail
        if [ "$(uname -m)" = "x86_64" ]; then
            export CROSS_COMPILE=aarch64-linux-gnu-
        fi
        export DEVICE_TREE=qcom/sdm845-oneplus-enchilada
        make mrproper
        make qcom_defconfig qcom-phone.config tauchgang.config
        ./scripts/config --disable TOOLS_KWBIMAGE --disable TOOLS_LIBCRYPTO --disable TOOLS_MKEFICAPSULE
        make olddefconfig
        make -j"$(nproc)"
        gzip -c u-boot-nodtb.bin > u-boot.gz
        cat u-boot.dtb >> u-boot.gz
        mkbootimg \
            --kernel=u-boot.gz \
            --base=0 \
            --pagesize=4096 \
            --output=/out/u-boot-oneplus-enchilada.img
        ls -lh /out/u-boot-oneplus-enchilada.img
    '

echo ">>> U-Boot ready: ${IMAGES_DIR}/u-boot-oneplus-enchilada.img"
