#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/config/versions.env"

PAGES_URL="${PAGES_URL:-https://nekoaoxiang.github.io/OnePlus-6-Fedora}"
WITH_REPODATA=0
if [ "${1:-}" = "--with-repodata" ]; then
    WITH_REPODATA=1
fi

REPO_SUBDIR="fedora-${FEDORA_VER}-aarch64"
REPO_DIR="${ROOT_DIR}/out/repo/${REPO_SUBDIR}"
IMAGES_DIR="${ROOT_DIR}/out/images"
mkdir -p "${REPO_DIR}" "${IMAGES_DIR}"

echo ">>> Syncing existing published artifacts from ${PAGES_URL}..."

# 1) Sync U-Boot image if available
if curl -fsSL --retry 3 -o "${IMAGES_DIR}/u-boot-oneplus-enchilada.img.tmp" "${PAGES_URL}/u-boot-oneplus-enchilada.img"; then
    mv "${IMAGES_DIR}/u-boot-oneplus-enchilada.img.tmp" "${IMAGES_DIR}/u-boot-oneplus-enchilada.img"
    echo ">>> Synced u-boot-oneplus-enchilada.img ($(stat -c%s "${IMAGES_DIR}/u-boot-oneplus-enchilada.img") bytes)"
else
    rm -f "${IMAGES_DIR}/u-boot-oneplus-enchilada.img.tmp"
    echo ">>> No existing u-boot-oneplus-enchilada.img on Pages"
fi

# 2) Sync RPMs via manifest.txt (fast path) or repomd.xml -> primary.xml fallback
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

RPMS=()
if curl -fsSL --retry 2 -o "${TMP_DIR}/manifest.txt" "${PAGES_URL}/manifest.txt"; then
    echo ">>> Found manifest.txt on Pages"
    while IFS= read -r line; do
        [[ "${line}" == "${REPO_SUBDIR}/"*.rpm ]] && RPMS+=("${line#${REPO_SUBDIR}/}")
    done < "${TMP_DIR}/manifest.txt"
fi

# Always fetch repomd.xml if we need repodata or if manifest.txt had no RPMs
if [ "${#RPMS[@]}" -eq 0 ] || [ "${WITH_REPODATA}" -eq 1 ]; then
    if curl -fsSL --retry 3 -o "${TMP_DIR}/repomd.xml" "${PAGES_URL}/${REPO_SUBDIR}/repodata/repomd.xml"; then
        echo ">>> Found ${REPO_SUBDIR}/repodata/repomd.xml on Pages"
        if [ "${WITH_REPODATA}" -eq 1 ]; then
            mkdir -p "${REPO_DIR}/repodata"
            cp "${TMP_DIR}/repomd.xml" "${REPO_DIR}/repodata/repomd.xml"
            while IFS= read -r href; do
                [ -z "${href}" ] && continue
                curl -fsSL --retry 3 -o "${REPO_DIR}/${href}" "${PAGES_URL}/${REPO_SUBDIR}/${href}"
            done < <(python3 -c '
import sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
ns = {"r": "http://linux.duke.edu/metadata/repo"}
for loc in tree.findall(".//r:location", ns):
    href = loc.attrib.get("href", "")
    if href:
        print(href)
' "${TMP_DIR}/repomd.xml")
        fi

        if [ "${#RPMS[@]}" -eq 0 ]; then
            PRIMARY_HREF="$(python3 -c '
import sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
ns = {"r": "http://linux.duke.edu/metadata/repo"}
for data in tree.findall(".//r:data", ns):
    if data.attrib.get("type") == "primary":
        loc = data.find("r:location", ns)
        if loc is not None:
            print(loc.attrib.get("href", ""))
            break
' "${TMP_DIR}/repomd.xml")"
            if [ -n "${PRIMARY_HREF}" ]; then
                PRIMARY_FILE="${TMP_DIR}/$(basename "${PRIMARY_HREF}")"
                curl -fsSL --retry 3 -o "${PRIMARY_FILE}" "${PAGES_URL}/${REPO_SUBDIR}/${PRIMARY_HREF}"
                case "${PRIMARY_FILE}" in
                    *.zst) zstd -dc "${PRIMARY_FILE}" > "${TMP_DIR}/primary.xml" ;;
                    *.gz)  gzip -dc "${PRIMARY_FILE}" > "${TMP_DIR}/primary.xml" ;;
                    *.xz)  xz -dc "${PRIMARY_FILE}" > "${TMP_DIR}/primary.xml" ;;
                    *)     cp "${PRIMARY_FILE}" "${TMP_DIR}/primary.xml" ;;
                esac
                while IFS= read -r rpm_href; do
                    [ -n "${rpm_href}" ] && RPMS+=("${rpm_href}")
                done < <(python3 -c '
import sys, xml.etree.ElementTree as ET
tree = ET.parse(sys.argv[1])
ns = {"c": "http://linux.duke.edu/metadata/common"}
for loc in tree.findall(".//c:location", ns):
    href = loc.attrib.get("href", "")
    if href.endswith(".rpm"):
        print(href)
' "${TMP_DIR}/primary.xml")
            fi
        fi
    else
        echo ">>> No existing repomd.xml found on Pages (first build for Fedora ${FEDORA_VER})"
    fi
fi

for rpm in "${RPMS[@]}"; do
    base="$(basename "${rpm}")"
    echo ">>> Downloading existing RPM: ${base}"
    if ! curl -fsSL --retry 3 -o "${REPO_DIR}/${base}.tmp" "${PAGES_URL}/${REPO_SUBDIR}/${rpm}"; then
        rm -f "${REPO_DIR}/${base}.tmp"
        echo "WARNING: Failed to download ${rpm}, it will be rebuilt if required."
    else
        mv "${REPO_DIR}/${base}.tmp" "${REPO_DIR}/${base}"
    fi
done

echo ">>> Synced artifacts summary:"
ls -lh "${IMAGES_DIR}" "${REPO_DIR}" 2>/dev/null || true
