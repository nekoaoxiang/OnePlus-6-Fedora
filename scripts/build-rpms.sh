#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/config/versions.env"

CACHE_DIR="${ROOT_DIR}/out/cache"
REPO_DIR="${ROOT_DIR}/out/repo/fedora-${FEDORA_VER}-aarch64"

mkdir -p "${CACHE_DIR}" "${REPO_DIR}"

# Parse targets (accepts one or more of: all, kernel, firmware, device, metadata)
if [ "$#" -eq 0 ]; then
    TARGETS=("all")
else
    TARGETS=("$@")
fi

NEED_KERNEL=0
NEED_FIRMWARE=0
NEED_DEVICE=0
for t in "${TARGETS[@]}"; do
    case "${t}" in
        all)      NEED_KERNEL=1; NEED_FIRMWARE=1; NEED_DEVICE=1 ;;
        kernel)   NEED_KERNEL=1 ;;
        firmware) NEED_FIRMWARE=1 ;;
        device)   NEED_DEVICE=1 ;;
        metadata) ;;
        *)
            echo "Unknown target: ${t} (expected: all|kernel|firmware|device|metadata)"
            exit 1
            ;;
    esac
done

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

download_gitlab_tarball() {
    local repo_url="$1"
    local archive_url="$2"
    local ref="$3"
    local prefix="$4"
    local dest="$5"
    if [ -f "${dest}" ]; then
        echo ">>> Using cached $(basename "${dest}")"
        return 0
    fi
    echo ">>> Downloading $(basename "${dest}")..."
    if curl --http1.1 -fL --retry 2 -o "${dest}.tmp" "${archive_url}"; then
        mv "${dest}.tmp" "${dest}"
        return 0
    fi
    rm -f "${dest}.tmp"
    echo ">>> Archive URL failed (e.g. GitLab 429 rate-limit); falling back to shallow git fetch (${ref})..."
    local tmp_git="${dest}.git"
    rm -rf "${tmp_git}"
    git init -q "${tmp_git}"
    git -C "${tmp_git}" remote add origin "${repo_url}"
    git -C "${tmp_git}" fetch --depth 1 origin "${ref}"
    git -C "${tmp_git}" archive --format=tar.gz --prefix="${prefix}/" FETCH_HEAD -o "${dest}.tmp"
    rm -rf "${tmp_git}"
    mv "${dest}.tmp" "${dest}"
}

if [ "${NEED_KERNEL}" -eq 1 ]; then
    download_gitlab_tarball \
        "https://gitlab.com/sdm845-mainline/linux.git" \
        "https://gitlab.com/sdm845-mainline/linux/-/archive/${KERNEL_TAG}/linux-${KERNEL_TAG}.tar.gz" \
        "${KERNEL_TAG}" \
        "linux-${KERNEL_TAG}" \
        "${CACHE_DIR}/linux-${KERNEL_TAG}.tar.gz"
    download_cached \
        "${FEDORA_KERNEL_CONFIG_URL}" \
        "${CACHE_DIR}/kernel-aarch64-fedora-${FEDORA_KERNEL_CONFIG_COMMIT:0:12}.config"
fi

if [ "${NEED_FIRMWARE}" -eq 1 ]; then
    download_gitlab_tarball \
        "https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845.git" \
        "https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845/-/archive/${FIRMWARE_COMMIT}/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz" \
        "${FIRMWARE_COMMIT}" \
        "firmware-oneplus-sdm845-${FIRMWARE_COMMIT}" \
        "${CACHE_DIR}/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz"
fi

# Pick host-native Fedora base image
BASE_IMAGE="registry.fedoraproject.org/fedora:${FEDORA_VER}"
if [ "$(uname -m)" = "x86_64" ] && podman image exists "localhost/fedora-amd64:${FEDORA_VER}"; then
    BASE_IMAGE="localhost/fedora-amd64:${FEDORA_VER}"
fi

# Use lightweight container when not compiling the Linux kernel (saves ~500MB clang/llvm/rust install)
if [ "${NEED_KERNEL}" -eq 1 ]; then
    BUILDER_IMAGE="localhost/oneplus6-rpm-builder-rust:f${FEDORA_VER}"
    if ! podman image exists "${BUILDER_IMAGE}"; then
        echo ">>> Building full RPM builder container with Rust (${BUILDER_IMAGE})..."
        podman build -t "${BUILDER_IMAGE}" -f - "${ROOT_DIR}" <<EOF
FROM ${BASE_IMAGE}
RUN dnf -y install \
        rpm-build createrepo_c \
        clang lld llvm make bc bison flex perl python3 \
        rust rust-src bindgen-cli \
        elfutils-libelf-devel openssl openssl-devel dwarves zstd \
        diffutils findutils patch tar gzip xz cpio \
    && dnf clean all
EOF
    fi
else
    BUILDER_IMAGE="localhost/oneplus6-rpm-builder-lite:f${FEDORA_VER}"
    if ! podman image exists "${BUILDER_IMAGE}"; then
        echo ">>> Building lightweight RPM builder container (${BUILDER_IMAGE})..."
        podman build -t "${BUILDER_IMAGE}" -f - "${ROOT_DIR}" <<EOF
FROM ${BASE_IMAGE}
RUN dnf -y install \
        rpm-build createrepo_c \
        diffutils findutils patch tar gzip xz \
    && dnf clean all
EOF
    fi
fi

echo ">>> Building RPMs (targets=${TARGETS[*]}) inside Podman (${BUILDER_IMAGE})..."
podman run --rm \
    -v "${ROOT_DIR}:/project:ro,Z" \
    -v "${CACHE_DIR}:/cache:ro,Z" \
    -v "${REPO_DIR}:/repo:Z" \
    -e "NEED_KERNEL=${NEED_KERNEL}" \
    -e "NEED_FIRMWARE=${NEED_FIRMWARE}" \
    -e "NEED_DEVICE=${NEED_DEVICE}" \
    -e "FEDORA_VER=${FEDORA_VER}" \
    -e "FEDORA_KERNEL_CONFIG_COMMIT=${FEDORA_KERNEL_CONFIG_COMMIT}" \
    -e "KERNEL_TAG=${KERNEL_TAG}" \
    -e "FIRMWARE_COMMIT=${FIRMWARE_COMMIT}" \
    "${BUILDER_IMAGE}" \
    bash -c '
        set -euo pipefail
        TOPDIR=/tmp/rpmbuild
        mkdir -p "${TOPDIR}"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}

        if [ "${NEED_FIRMWARE}" -eq 1 ]; then
            echo ">>> Building firmware-oneplus-sdm845..."
            cp "/cache/firmware-oneplus-sdm845-${FIRMWARE_COMMIT}.tar.gz" "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/0001-oneplus6-set-mount-matrix.patch "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/sensor_paths.txt "${TOPDIR}/SOURCES/"
            cp /project/packages/firmware-oneplus-sdm845/firmware-oneplus-sdm845.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb --define "_topdir ${TOPDIR}" "${TOPDIR}/SPECS/firmware-oneplus-sdm845.spec"
            rm -f /repo/firmware-oneplus-sdm845-*.rpm
            cp "${TOPDIR}"/RPMS/noarch/firmware-oneplus-sdm845-*.rpm /repo/
        fi

        if [ "${NEED_DEVICE}" -eq 1 ]; then
            echo ">>> Building device-oneplus-enchilada..."
            tar -czf "${TOPDIR}/SOURCES/files.tar.gz" -C /project/packages/device-oneplus-enchilada/files .
            cp /project/packages/device-oneplus-enchilada/device-oneplus-enchilada.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb --define "_topdir ${TOPDIR}" "${TOPDIR}/SPECS/device-oneplus-enchilada.spec"
            rm -f /repo/device-oneplus-enchilada-*.rpm
            cp "${TOPDIR}"/RPMS/noarch/device-oneplus-enchilada-*.rpm /repo/
        fi

        if [ "${NEED_KERNEL}" -eq 1 ]; then
            echo ">>> Building kernel-qcom-sdm845 (compiling arm64 with LLVM + Rust)..."
            cp "/cache/linux-${KERNEL_TAG}.tar.gz" "${TOPDIR}/SOURCES/"
            cp "/cache/kernel-aarch64-fedora-${FEDORA_KERNEL_CONFIG_COMMIT:0:12}.config" "${TOPDIR}/SOURCES/kernel-aarch64-fedora.config"
            cp /project/packages/kernel-qcom-sdm845/oneplus6-boot.config "${TOPDIR}/SOURCES/"
            cp /project/packages/kernel-qcom-sdm845/build-kernel-config.py "${TOPDIR}/SOURCES/"
            for p in /project/packages/kernel-qcom-sdm845/*.patch; do
                [ -f "$p" ] && cp "$p" "${TOPDIR}/SOURCES/"
            done
            cp /project/packages/kernel-qcom-sdm845/kernel-qcom-sdm845.spec "${TOPDIR}/SPECS/"
            rpmbuild -bb \
                --target aarch64-redhat-linux \
                --define "_topdir ${TOPDIR}" \
                "${TOPDIR}/SPECS/kernel-qcom-sdm845.spec"
            rm -f /repo/kernel-qcom-sdm845-*.rpm
            cp "${TOPDIR}"/RPMS/aarch64/kernel-qcom-sdm845-*.rpm /repo/
        fi

        echo ">>> Generating DNF repository metadata..."
        createrepo_c --update /repo
        ls -lh /repo/*.rpm
    '

echo ">>> Local DNF repo ready: ${REPO_DIR}"
