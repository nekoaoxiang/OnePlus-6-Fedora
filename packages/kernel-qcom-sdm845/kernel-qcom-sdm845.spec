%global kernel_tag sdm845-7.1-rc1-r0
%global krel 5
%global kver 7.1.0-rc1-r%{krel}-sdm845

%global debug_package %{nil}
%global __strip /bin/true
%global __brp_check_rpaths %{nil}
%global __brp_mangle_shebangs %{nil}

Name:           kernel-qcom-sdm845
Version:        7.1.0~rc1
Release:        %{krel}%{?dist}
Summary:        Mainline Linux kernel for Qualcomm SDM845 devices (OnePlus 6 / enchilada)
License:        GPL-2.0-only
URL:            https://gitlab.com/sdm845-mainline/linux

Source0:        linux-%{kernel_tag}.tar.gz
Source1:        config-postmarketos-qcom-sdm845.aarch64
Source2:        fedora-overrides.config
Source3:        kernel-aarch64-fedora.config
Source4:        merge-fedora-config.py
Patch0:         libbpf-Fix-UAF-in-strset__add_str.patch
Patch1:         enable-dynamic-ftrace.patch
Patch2:         tools-types-define-u128.patch

ExclusiveArch:  aarch64
AutoReqProv:    no

Provides:       installonlypkg(kernel)
Provides:       kernel-uname-r = %{version}-%{release}
Provides:       kernel-qcom-sdm845-uname-r = %{version}-%{release}

Requires(posttrans): systemd-udev
Requires(posttrans): dracut

%description
Mainline Linux kernel tracking sdm845-mainline/linux and postmarketOS/Nura
configuration, adapted for Fedora 45 on OnePlus 6 (enchilada) with EFI ZBOOT,
SELinux, and compressed firmware support.

%prep
%autosetup -n linux-%{kernel_tag} -p1
python3 %{SOURCE4} \
    --base %{SOURCE1} \
    --fedora %{SOURCE3} \
    --overrides %{SOURCE2} \
    --output .config
./scripts/config --set-str LOCALVERSION "-r%{krel}-sdm845"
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
* Fri Nov 27 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 7.1.0~rc1-1
- Initial package based on sdm845-7.1-rc1-r0 and postmarketOS/Nura config
