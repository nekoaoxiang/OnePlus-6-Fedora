%global kernel_tag sdm845-7.3.7-r0
%global krel 2
%global kver 7.3.7-r%{krel}-sdm845

%global debug_package %{nil}
%global __strip /bin/true
%global __brp_check_rpaths %{nil}
%global __brp_mangle_shebangs %{nil}

Name:           kernel-qcom-sdm845
Version:        7.3.7
Release:        %{krel}%{?dist}
Summary:        Mainline Linux kernel for Qualcomm SDM845 devices (OnePlus 6 / enchilada)
License:        GPL-2.0-only
URL:            https://gitlab.com/sdm845-mainline/linux

Source0:        linux-%{kernel_tag}.tar.gz
Source1:        kernel-aarch64-fedora.config
Source2:        oneplus6-boot.config
Source3:        build-kernel-config.py
Patch0:         fix-rcg2-dsi-clock-off-hang.patch

ExclusiveArch:  aarch64
AutoReqProv:    no

Provides:       installonlypkg(kernel)
Provides:       kernel-uname-r = %{version}-%{release}
Provides:       kernel-qcom-sdm845-uname-r = %{version}-%{release}

Requires(posttrans): systemd-udev
Requires(posttrans): dracut

%description
Mainline Linux kernel tracking sdm845-mainline/linux built directly from
official Fedora aarch64 kernel configuration (with irrelevant non-SDM845
hardware excluded), upstream arch/arm64/configs/sdm845.config, and minimal
OnePlus 6 (enchilada) boot protection with Rust, EFI ZBOOT, SELinux, and
Android BinderFS support.

%prep
%autosetup -n linux-%{kernel_tag} -p1
python3 %{SOURCE3} \
    --fedora %{SOURCE1} \
    --sdm845 arch/arm64/configs/sdm845.config \
    --boot %{SOURCE2} \
    --output .config
./scripts/config --set-str LOCALVERSION "-r%{krel}-sdm845"
make ARCH=arm64 LLVM=1 rustavailable
make ARCH=arm64 LLVM=1 olddefconfig

%build
unset CFLAGS CXXFLAGS FFLAGS FCFLAGS LDFLAGS
make -j%{_smp_build_ncpus} ARCH=arm64 LLVM=1 vmlinuz.efi modules dtbs

%install
unset CFLAGS CXXFLAGS FFLAGS FCFLAGS LDFLAGS
ACTUAL_KVER="$(cat include/config/kernel.release)"
if [ "$ACTUAL_KVER" != "%{kver}" ]; then
    echo "ERROR: Compiled kernel.release ($ACTUAL_KVER) != expected %{kver}"
    exit 1
fi

mkdir -p %{buildroot}/usr/lib/modules/%{kver}/dtb/qcom

# Install EFI ZBOOT kernel image (standard for Fedora aarch64 + systemd-boot/U-Boot)
install -Dm644 arch/arm64/boot/vmlinuz.efi %{buildroot}/usr/lib/modules/%{kver}/vmlinuz
install -Dm644 .config %{buildroot}/usr/lib/modules/%{kver}/config
install -Dm644 System.map %{buildroot}/usr/lib/modules/%{kver}/System.map
install -Dm644 include/config/kernel.release %{buildroot}/usr/lib/modules/%{kver}/kernel.release

# Install modules (stripped by kbuild using llvm-strip)
make ARCH=arm64 LLVM=1 \
    INSTALL_MOD_PATH=%{buildroot}/usr \
    INSTALL_MOD_STRIP=1 \
    modules_install

# Install SDM845 DTBs
make ARCH=arm64 LLVM=1 \
    INSTALL_DTBS_PATH=%{buildroot}/tmp-dtbs \
    dtbs_install
cp -a %{buildroot}/tmp-dtbs/qcom/sdm845-*.dtb %{buildroot}/usr/lib/modules/%{kver}/dtb/qcom/
rm -rf %{buildroot}/tmp-dtbs

# Remove broken build/source symlinks
rm -f %{buildroot}/usr/lib/modules/%{kver}/build \
      %{buildroot}/usr/lib/modules/%{kver}/source

%posttrans
/usr/sbin/depmod -a %{kver} || :
if [ -x /usr/bin/kernel-install ]; then
    /usr/bin/kernel-install add %{kver} /lib/modules/%{kver}/vmlinuz || :
fi

%preun
if [ -x /usr/bin/kernel-install ]; then
    /usr/bin/kernel-install remove %{kver} /lib/modules/%{kver}/vmlinuz || :
fi

%files
/usr/lib/modules/%{kver}

%changelog
* Wed Dec 09 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 7.3.7-2
- Restore sdm845-mainline rcg2 & msm/dsi clock-off hang fix (commit 2f79b009) dropped in 7.3.7
* Wed Dec 09 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 7.3.7-1
- Rebase to sdm845-7.3.7-r0 with matching Fedora 7.3.7-300 aarch64 config (Rust Binder) and OnePlus 6 camera sensor drivers
- Drop all 7.1-rc1 backport patches (now upstream in Linux 7.3.7)
* Thu Dec 03 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 7.1.0~rc1-6
- Switch to exclusion-based Fedora 7.1.0 aarch64 base + upstream sdm845.config + Rust support
* Fri Nov 27 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 7.1.0~rc1-1
- Initial package based on sdm845-7.1-rc1-r0 and postmarketOS/Nura config
