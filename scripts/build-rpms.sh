#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/config/versions.env"

CACHE_DIR="${ROOT_DIR}/out/cache"
REPO_DIR="${ROOT_DIR}/out/repo/fedora-${FEDORA_VER}-aarch64"
BUILDER_IMAGE="localhost/oneplus6-rpm-builder:f${FEDORA_VER}"

mkdir -p "${CACHE_DIR}" "${REPO_DIR}"

KERNEL_TARBALL="${CACHE_DIR}/linux-${KERNEL_TAG}.tar.gz"
FW_TARBALL="${CACHE_DIR}/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz"

download_cached() {
    local url="$1"
    local dest="$2"
    if [ ! -f "${dest}" ]; then
        echo ">>> Downloading $(basename "${dest}")..."
        curl --http1.1 -fL --retry 3 -o "${dest}.tmp" "${url}"
        mv "${dest}.tmp" "${dest}"
    else
        echo ">>> Using cached $(basename "${dest}")"
    fi
}

download_cached \
    "https://gitlab.com/sdm845-mainline/linux/-/archive/${KERNEL_TAG}/linux-${KERNEL_TAG}.tar.gz" \
    "${KERNEL_TARBALL}"

download_cached \
    "https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845/-/archive/${FIRMWARE_COMMIT}/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz" \
    "${FW_TARBALL}"

# Pick host-native Fedora 45 base image
BASE_IMAGE="registry.fedoraproject.org/fedora:${FEDORA_VER}"
if [ "$(uname -m)" = "x86_64" ] && podman image exists "localhost/fedora-amd64:${FEDORA_VER}"; then
    BASE_IMAGE="localhost/fedora-amd64:${FEDORA_VER}"
fi

if ! podman image exists "${BUILDER_IMAGE}"; then
    echo ">>> Building RPM builder container (${BUILDER_IMAGE})..."
    podman build -t "${BUILDER_IMAGE}" -f - "${ROOT_DIR}" <<EOF
FROM ${BASE_IMAGE}
RUN dnf -y install \
        rpm-build createrepo_c \
        clang lld llvm make bc bison flex perl python3 \
        elfutils-libelf-devel openssl openssl-devel dwarves zstd \
        diffutils findutils patch tar gzip xz cpio \
    && dnf clean all
EOF
fi

TARGET="${1:-all}"

echo ">>> Building RPMs (target=${TARGET}) inside Podman..."
podman run --rm \
    -v "${ROOT_DIR}:/project:ro,Z" \
    -v "${CACHE_DIR}:/cache:ro,Z" \
    -v "${REPO_DIR}:/repo:Z" \
    -e "TARGET=${TARGET}" \
    -e "KERNEL_TAG=${KERNEL_TAG}" \
    -e "FIRMWARE_COMMIT=${FIRMWARE_COMMIT}" \
    "${BUILDER_IMAGE}" \
    bash -c '
        set -euo pipefail
        TOPDIR=/tmp/rpmbuild
        mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

        build_firmware() {
            echo ">>> [1/3] Building firmware-oneplus-sdm845..."
            cp /cache/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/0001-oneplus6-set-mount-matrix.patch "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/sensor_paths.txt "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/firmware-oneplus-sdm845.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb --define "_topdir ${TOPDIR}" "${TOPDIR}/SPECS/firmware-oneplus-sdm845.spec"
            cp "${TOPDIR}"/RPMS/noarch/firmware-oneplus-sdm845-*.rpm /repo/
        }

        build_device() {
            echo ">>> [2/3] Building device-oneplus-enchilada..."
            tar -czf "${TOPDIR}/SOURCES/files.tar.gz" -C /project/packages/device-oneplus-enchilada/files .
            cp /project/packages/device-oneplus-enchilada/device-oneplus-enchilada.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb --define "_topdir ${TOPDIR}" "${TOPDIR}/SPECS/device-oneplus-enchilada.spec"
            cp "${TOPDIR}"/RPMS/noarch/device-oneplus-enchilada-*.rpm /repo/
        }

        build_kernel() {
            echo ">>> [3/3] Building kernel-qcom-sdm845 (cross-compiling arm64 with LLVM)..."
            cp /cache/linux-${KERNEL_TAG}.tar.gz "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/config-postmarketos-qcom-sdm845.aarch64 "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/fedora-overrides.config "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/enable-dynamic-ftrace.patch "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/libbpf-Fix-UAF-in-strset__add_str.patch "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/kernel-qcom-sdm845.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb \
                --target aarch64-redhat-linux \
                --define "_topdir ${TOPDIR}" \
                "${TOPDIR}/SPECS/kernel-qcom-sdm845.spec"
            cp "${TOPDIR}"/RPMS/aarch64/kernel-qcom-sdm845-*.rpm /repo/
        }

        case "${TARGET}" in
            firmware) build_firmware ;;
            device)   build_device ;;
            kernel)   build_kernel ;;
            all)
                build_firmware
                build_device
                build_kernel
                ;;
            *)
                echo "Unknown target: ${TARGET} (expected: all|kernel|firmware|device)"
                exit 1
                ;;
        esac

        echo ">>> Generating DNF repository metadata..."
        createrepo_c --update /repo
        ls -lh /repo/*.rpm
    '

echo ">>> Local DNF repo ready: ${REPO_DIR}"
