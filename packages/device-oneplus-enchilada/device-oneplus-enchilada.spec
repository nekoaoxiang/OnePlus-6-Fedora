%global debug_package %{nil}

Name:           device-oneplus-enchilada
Version:        1.3
Release:        1%{?dist}
Summary:        Fedora device integration and configuration for OnePlus 6 (enchilada)
License:        MIT
URL:            https://github.com/nekoaoxiang/OnePlus-6-Fedora

BuildArch:      noarch
Source0:        files.tar.gz

Requires:       kernel-qcom-sdm845
Requires:       firmware-oneplus-sdm845
Requires:       qrtr
Requires:       rmtfs
Requires:       tqftpserv
Requires:       qbootctl
Requires:       /usr/bin/pd-mapper
Requires:       hexagonrpc
Requires:       libssc
Requires:       iio-sensor-proxy
Requires:       bootmac
Requires:       q6voiced
Requires:       msm-modem-uim-selection
Requires:       ath10k-shutdown
Requires:       usb-network
Requires:       alsa-ucm-mobility-sdm845
Requires:       alsa-utils
Requires:       pipewire
Requires:       pipewire-alsa
Requires:       pipewire-pulseaudio
Requires:       wireplumber
Requires:       ModemManager
Requires:       NetworkManager
Requires:       NetworkManager-wwan
Requires:       bluez
Requires:       upower
Requires:       zram-generator
Requires:       systemd-boot-unsigned
OrderWithRequires: firewalld

%description
Device-specific configuration, dracut rules, kernel-install DTB hooks,
WirePlumber/q6voiced audio settings, UPower policy, systemd presets,
and repository protection rules for running Fedora on the OnePlus 6 (enchilada).

%prep
%setup -q -c -T
tar -xzf %{SOURCE0}

%build
# Pure configuration package

%install
cp -a etc usr %{buildroot}/
chmod 0755 %{buildroot}/usr/lib/kernel/install.d/55-oneplus-enchilada-dtb.install
chmod 0755 %{buildroot}/usr/lib/kernel/install.d/95-oneplus-enchilada-bls.install

%post
# Mask alsa-restore/alsa-state as they break the main speaker on OnePlus 6
systemctl mask alsa-restore.service alsa-state.service >/dev/null 2>&1 || :
systemctl preset-all --preset-mode=enable-only >/dev/null 2>&1 || :
# Allow USB gadget network (usb0) through firewalld so DHCP/DNS/SSH work when nftables is active
if command -v firewall-offline-cmd >/dev/null 2>&1; then
    if systemctl is-active --quiet firewalld.service 2>/dev/null; then
        firewall-cmd --permanent --zone=trusted --add-interface=usb0 >/dev/null 2>&1 || :
        firewall-cmd --zone=trusted --add-interface=usb0 >/dev/null 2>&1 || :
    else
        firewall-offline-cmd --zone=trusted --add-interface=usb0 >/dev/null 2>&1 || :
    fi
fi
# Rebuild running kernel initrd on upgrade so updated dracut rules take effect immediately
if [ "$1" -ge 2 ] && [ -d /run/systemd/system ] && command -v dracut >/dev/null 2>&1; then
    KVER="$(uname -r)"
    for initrd in /boot/*/"${KVER}"/initrd; do
        [ -f "${initrd}" ] && dracut --force --kver "${KVER}" "${initrd}" >/dev/null 2>&1 || :
    done
fi

%files
%config(noreplace) /etc/dnf/libdnf5.conf.d/50-oneplus-enchilada.conf
%config(noreplace) /etc/e2fsck.conf
%config(noreplace) /etc/kernel/install.conf
%config(noreplace) /etc/yum.repos.d/oneplus-enchilada.repo
%config(noreplace) /etc/yum.repos.d/pocketblue-common.repo
%config(noreplace) /etc/yum.repos.d/pocketblue-sdm845.repo
%config(noreplace) /etc/q6voiced/oneplus,enchilada.conf
%config(noreplace) /etc/UPower/UPower.conf.d/50-soc-qcom.conf
%config(noreplace) /etc/systemd/zram-generator.conf
/etc/environment.d/50-soc-qcom-gstreamer.conf
/usr/lib/dracut/dracut.conf.d/50-oneplus-enchilada.conf
/usr/lib/firmware/postmarketos/ath10k/WCN3990/hw1.0/firmware-5.bin
/usr/lib/kernel/install.d/55-oneplus-enchilada-dtb.install
/usr/lib/kernel/install.d/95-oneplus-enchilada-bls.install
/usr/lib/modules-load.d/50-oneplus-enchilada.conf
/usr/lib/systemd/system-preset/80-oneplus-enchilada.preset
/usr/share/hexagonrpcd/hexagonrpcd-sdsp.conf
/usr/share/wireplumber/wireplumber.conf.d/51-qcom.conf

%changelog
* Fri Nov 27 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 1.0-1
- Initial OnePlus 6 (enchilada) Fedora device integration package
