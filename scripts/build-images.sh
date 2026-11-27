#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROOT_DIR}/config/versions.env"

REPO_DIR="${ROOT_DIR}/out/repo/fedora-${FEDORA_VER}-aarch64"
IMAGES_DIR="${ROOT_DIR}/out/images"
DNF_CACHE="${ROOT_DIR}/out/cache/dnf-f${FEDORA_VER}-aarch64"
IMAGER_IMAGE="localhost/oneplus6-imager-arm64:f${FEDORA_VER}"

mkdir -p "${IMAGES_DIR}" "${DNF_CACHE}"

if [ ! -f "${REPO_DIR}/repodata/repomd.xml" ]; then
    echo "ERROR: Local RPM repo not found at ${REPO_DIR}. Run scripts/build-rpms.sh first."
    exit 1
fi

ARM64_BASE="registry.fedoraproject.org/fedora:${FEDORA_VER}"
if podman image exists "localhost/fedora-arm64:${FEDORA_VER}"; then
    ARM64_BASE="localhost/fedora-arm64:${FEDORA_VER}"
fi

if ! podman image exists "${IMAGER_IMAGE}"; then
    echo ">>> Building ARM64 image-assembly container (${IMAGER_IMAGE})..."
    podman build --arch arm64 -t "${IMAGER_IMAGE}" -f - "${ROOT_DIR}" <<EOF
FROM ${ARM64_BASE}
RUN rm -f /etc/rpm/macros.image-language-conf \
    && dnf -y install \
        dnf5-plugins e2fsprogs dosfstools mtools android-tools \
        util-linux coreutils findutils \
    && dnf clean all
EOF
fi

echo ">>> Assembling Fedora ${FEDORA_VER} Phosh ESP and rootfs images (aarch64)..."
podman run --rm --arch arm64 --privileged \
    -v "${REPO_DIR}:/local-repo:ro,Z" \
    -v "${IMAGES_DIR}:/out:Z" \
    -v "${DNF_CACHE}:/var/cache/libdnf5:Z" \
    -e "FEDORA_VER=${FEDORA_VER}" \
    -e "KERNEL_VERSION=${KERNEL_VERSION}" \
    -e "KERNEL_PRERELEASE=${KERNEL_PRERELEASE}" \
    "${IMAGER_IMAGE}" \
    bash -c '
        set -euo pipefail

        ROOTFS=/tmp/rootfs
        rm -rf "${ROOTFS}"
        mkdir -p "${ROOTFS}/etc/dnf/libdnf5.conf.d" "${ROOTFS}/etc/yum.repos.d" "${ROOTFS}/boot"

        # Configure repo definitions for installroot
        cat > /etc/yum.repos.d/local-oneplus6.repo <<REPO
[local-oneplus6]
name=Local OnePlus 6 Fedora Repo
baseurl=file:///local-repo
enabled=1
gpgcheck=0
priority=10
REPO

        cat > /etc/yum.repos.d/pocketblue-common.repo <<REPO
[copr:copr.fedorainfracloud.org:pocketblue:common]
name=Pocketblue Common COPR
baseurl=https://download.copr.fedorainfracloud.org/results/pocketblue/common/fedora-${FEDORA_VER}-aarch64/
enabled=1
gpgcheck=1
gpgkey=https://download.copr.fedorainfracloud.org/results/pocketblue/common/pubkey.gpg
priority=50
REPO

        cat > /etc/yum.repos.d/pocketblue-sdm845.repo <<REPO
[copr:copr.fedorainfracloud.org:pocketblue:sdm845]
name=Pocketblue SDM845 COPR (userspace only)
baseurl=https://download.copr.fedorainfracloud.org/results/pocketblue/sdm845/fedora-${FEDORA_VER}-aarch64/
enabled=1
gpgcheck=1
gpgkey=https://download.copr.fedorainfracloud.org/results/pocketblue/sdm845/pubkey.gpg
priority=98
excludepkgs=kernel*
REPO

        # Mount a tmpfs on /boot so kernel-install recognizes it as a separate ESP mountpoint
        mount -t tmpfs -o size=768M tmpfs "${ROOTFS}/boot"
        cleanup_mounts() {
            for mp in sys proc dev/pts dev boot; do
                if mountpoint -q "${ROOTFS}/${mp}" 2>/dev/null; then
                    umount -R "${ROOTFS}/${mp}" 2>/dev/null || umount -l "${ROOTFS}/${mp}" 2>/dev/null || true
                fi
            done
        }
        trap cleanup_mounts EXIT

        # Pre-create kernel cmdline and machine-id so kernel-install generates valid BLS entries
        mkdir -p "${ROOTFS}/etc/kernel" "${ROOTFS}/boot/loader/entries" "${ROOTFS}/boot/EFI/BOOT"
        printf "root=LABEL=FEDORA_ROOT rw rootwait console=ttyMSM0,115200 console=tty0 fbcon=font:TER16x32 init_on_alloc=0 firmware_class.path=/usr/lib/firmware/postmarketos\n" \
            > "${ROOTFS}/etc/kernel/cmdline"
        cat /proc/sys/kernel/random/uuid | tr -d "-" > "${ROOTFS}/etc/machine-id"

        echo ">>> Installing Fedora ${FEDORA_VER} base + Phosh + OnePlus 6 packages into rootfs..."
        dnf5 -y \
            --installroot="${ROOTFS}" \
            --releasever="${FEDORA_VER}" \
            --forcearch=aarch64 \
            --use-host-config \
            --setopt=install_weak_deps=True \
            --setopt=cachedir=/var/cache/libdnf5 \
            --setopt=keepcache=True \
            --setopt=excludepkgs=kernel,kernel-core,kernel-modules,kernel-modules-core,kernel-modules-extra,kernel-headers,nvidia-gpu-firmware \
            install \
                @core \
                systemd systemd-udev systemd-resolved systemd-boot-unsigned \
                dracut e2fsprogs dosfstools sudo passwd shadow-utils \
                openssh-server NetworkManager-wifi wpa_supplicant \
                glibc-langpack-en glibc-langpack-zh \
                google-noto-sans-cjk-vf-fonts \
                mesa-dri-drivers mesa-vulkan-drivers \
                phosh phrog phoc callaudiod feedbackd \
                gnome-keyring gnome-keyring-pam network-manager-applet nm-connection-editor chrony \
                gnome-console gnome-control-center nautilus \
                gnome-software gnome-text-editor gnome-clocks \
                gnome-calculator loupe epiphany flatpak \
                nano vim-minimal curl wget bash-completion \
                device-oneplus-enchilada

        dnf5 -y --installroot="${ROOTFS}" remove dracut-config-rescue || true

        echo ">>> Configuring rootfs..."
        # Hostname & locale
        echo "oneplus-enchilada" > "${ROOTFS}/etc/hostname"
        echo "LANG=en_US.UTF-8" > "${ROOTFS}/etc/locale.conf"

        # Filesystem table (auto-grow rootfs on first boot via systemd-growfs)
        cat > "${ROOTFS}/etc/fstab" <<FSTAB
LABEL=FEDORA_ROOT  /      ext4  defaults,noatime,x-systemd.growfs  0 1
LABEL=FEDORA_ESP   /boot  vfat  umask=0077,shortname=winnt         0 2
FSTAB

        # Set SELinux permissive for safe first boot on offline-built ext4 image
        if [ -f "${ROOTFS}/etc/selinux/config" ]; then
            sed -i "s/^SELINUX=.*/SELINUX=permissive/" "${ROOTFS}/etc/selinux/config"
        fi

        # Create default user (fedora / fedora) with sudo access & root password (fedora)
        chroot "${ROOTFS}" bash -c "
            set -euo pipefail
            echo root:fedora | chpasswd
            if ! id fedora >/dev/null 2>&1; then
                useradd -m -G wheel,video,audio,input,dialout -s /bin/bash fedora
            fi
            echo fedora:fedora | chpasswd
            systemctl set-default graphical.target
            systemctl mask alsa-restore.service alsa-state.service
            for svc in \
                phrog.service \
                sshd.service \
                NetworkManager.service \
                ModemManager.service \
                bluetooth.service \
                chronyd.service \
                rmtfs.service \
                tqftpserv.service \
                pd-mapper.service \
                qbootctl.service \
                bootmac-bluetooth.service \
                hexagonrpcd-sdsp.service \
                msm-modem-uim-selection.service \
                ath10k-shutdown.service \
                usb-network.service; do
                systemctl enable \"\$svc\"
            done
            systemctl enable \"q6voiced@\$(systemd-escape oneplus,enchilada).service\"
            if command -v firewall-offline-cmd >/dev/null 2>&1; then
                firewall-offline-cmd --zone=trusted --add-interface=usb0 || true
            fi
        "

        # Install systemd-boot EFI binary & loader.conf on /boot (ESP)
        install -Dm644 \
            "${ROOTFS}/usr/lib/systemd/boot/efi/systemd-bootaa64.efi" \
            "${ROOTFS}/boot/EFI/BOOT/BOOTAA64.EFI"
        install -Dm644 \
            "${ROOTFS}/usr/lib/systemd/boot/efi/systemd-bootaa64.efi" \
            "${ROOTFS}/boot/EFI/systemd/systemd-bootaa64.efi"

        cat > "${ROOTFS}/boot/loader/loader.conf" <<LOADER
timeout 3
console-mode max
editor yes
LOADER

        # Ensure kernel-install populates /boot (vmlinuz, initrd, dtb, BLS entry)
        KVER="$(basename "$(echo "${ROOTFS}"/usr/lib/modules/*-sdm845)")"
        mount --bind /dev "${ROOTFS}/dev"
        mount --bind /dev/pts "${ROOTFS}/dev/pts"
        mount -t proc proc "${ROOTFS}/proc"

        echo ">>> Running depmod & kernel-install for ${KVER}..."
        chroot "${ROOTFS}" /usr/sbin/depmod -a "${KVER}"
        chroot "${ROOTFS}" /usr/bin/kernel-install -v add "${KVER}" "/lib/modules/${KVER}/vmlinuz"

        for mp in proc dev/pts dev; do
            umount "${ROOTFS}/${mp}"
        done

        echo ">>> Verifying /boot contents:"
        find "${ROOTFS}/boot" -maxdepth 4 -ls
        echo ">>> BLS entry contents:"
        cat "${ROOTFS}"/boot/loader/entries/*.conf

        # Clean package caches inside rootfs
        rm -rf "${ROOTFS}/var/cache/libdnf5/"* "${ROOTFS}/var/cache/dnf/"*

        # 1) Build 512 MiB FAT32 ESP image (4096-byte logical sector size for OnePlus 6 UFS!)
        echo ">>> Creating fedora_esp.raw (512 MiB FAT32, 4096-byte sectors)..."
        truncate -s 512M /tmp/fedora_esp.raw
        mkfs.vfat -F 32 -S 4096 -n FEDORA_ESP /tmp/fedora_esp.raw
        mcopy -i /tmp/fedora_esp.raw -s "${ROOTFS}/boot"/* ::/
        mdir -i /tmp/fedora_esp.raw ::/ ::/EFI/BOOT ::/loader/entries

        # Unmount tmpfs /boot so rootfs /boot mountpoint is clean and empty
        umount "${ROOTFS}/boot"
        trap - EXIT

        # Sanity check: ensure no virtual filesystems remain mounted inside ROOTFS
        for mp in sys proc dev/pts dev boot; do
            if mountpoint -q "${ROOTFS}/${mp}" 2>/dev/null; then
                echo "ERROR: ${ROOTFS}/${mp} is still mounted!"
                exit 1
            fi
        done

        # 2) Build ext4 rootfs image (4096-byte blocks for OnePlus 6 UFS!)
        USED_MB="$(du -sm "${ROOTFS}" | awk "{print \$1}")"
        IMG_MB=$(( USED_MB + 1024 ))
        echo ">>> Rootfs size: ${USED_MB} MiB -> creating ${IMG_MB} MiB ext4 image..."
        truncate -s "${IMG_MB}M" /tmp/fedora_rootfs.raw
        mke2fs -t ext4 -L FEDORA_ROOT -b 4096 -d "${ROOTFS}" -F /tmp/fedora_rootfs.raw

        # 3) Convert to Android sparse images for fastboot
        echo ">>> Converting to Android sparse images..."
        img2simg /tmp/fedora_esp.raw /out/fedora_esp.img
        img2simg /tmp/fedora_rootfs.raw /out/fedora_rootfs.img
        rm -f /tmp/fedora_esp.raw /tmp/fedora_rootfs.raw
        ls -lh /out/fedora_esp.img /out/fedora_rootfs.img
    '

echo ">>> Flashable images ready in ${IMAGES_DIR}!"
