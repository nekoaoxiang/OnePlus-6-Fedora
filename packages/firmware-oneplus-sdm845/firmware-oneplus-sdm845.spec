%global fw_commit 3e31a0c3e5a061645c09f805387b49fa9d35acbf

%global debug_package %{nil}
%global __strip /bin/true
%global __brp_check_rpaths %{nil}
%global __brp_mangle_shebangs %{nil}

Name:           firmware-oneplus-sdm845
Version:        19
Release:        1%{?dist}
Summary:        Proprietary firmware blobs and sensor configs for OnePlus 6 / 6T
License:        Proprietary
URL:            https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845

Source0:        firmware-oneplus-sdm845-%{fw_commit}.tar.gz
Source1:        sensor_paths.txt
Patch0:         0001-oneplus6-set-mount-matrix.patch

BuildArch:      noarch
AutoReqProv:    no

Requires:       qcom-firmware
Requires:       atheros-firmware

%description
Device-specific Qualcomm firmware blobs (ADSP, CDSP, Modem, SLPI, Venus,
Adreno ZAP, IPA, WLAN, Bluetooth, TFA98xx amplifier) and Hexagon sensor
calibration files for OnePlus 6 (enchilada) and OnePlus 6T (fajita),
packaged following postmarketOS/Nura firmware-oneplus-sdm845.

%prep
%autosetup -n firmware-oneplus-sdm845-%{fw_commit} -p1

%build
# Binary firmware blobs; nothing to compile

%install
firmware_paths="
    postmarketos/tfa98xx.cnt
    postmarketos/qca/crbtfw21.tlv
    qcom/sdm845/OnePlus/enchilada/adspr.jsn
    qcom/sdm845/OnePlus/enchilada/adspua.jsn
    qcom/sdm845/OnePlus/enchilada/cdspr.jsn
    qcom/sdm845/OnePlus/enchilada/modemr.jsn
    qcom/sdm845/OnePlus/enchilada/modemuw.jsn
    qcom/sdm845/OnePlus/enchilada/slpir.jsn
    qcom/sdm845/OnePlus/enchilada/slpius.jsn
    qcom/sdm845/OnePlus/enchilada/slpi.mbn
    qcom/sdm845/OnePlus/enchilada/venus.mbn
    qcom/sdm845/OnePlus/enchilada/wlanmdsp.mbn
    qcom/sdm845/OnePlus/enchilada/a630_zap.mbn
    qcom/sdm845/OnePlus/enchilada/adsp.mbn
    qcom/sdm845/OnePlus/enchilada/cdsp.mbn
    qcom/sdm845/OnePlus/enchilada/ipa_fws.mbn
    qcom/sdm845/OnePlus/enchilada/mba.mbn
    qcom/sdm845/OnePlus/enchilada/modem.mbn
    qca/OnePlus/enchilada/crnv21.bin
"

for firmware_path in $firmware_paths; do
    install -Dm644 "lib/firmware/$firmware_path" \
        "%{buildroot}/usr/lib/firmware/$firmware_path"
done

while IFS= read -r sensor_path; do
    [ -z "$sensor_path" ] && continue
    install -Dm644 "usr/share/qcom/sdm845/OnePlus/oneplus6/$sensor_path" \
        "%{buildroot}/usr/share/qcom/sdm845/OnePlus/oneplus6/$sensor_path"
done < %{SOURCE1}

ln -s oneplus6 %{buildroot}/usr/share/qcom/sdm845/OnePlus/enchilada
ln -s oneplus6 %{buildroot}/usr/share/qcom/sdm845/OnePlus/fajita

%files
/usr/lib/firmware/postmarketos/
/usr/lib/firmware/qcom/sdm845/OnePlus/enchilada/
/usr/lib/firmware/qca/OnePlus/enchilada/
/usr/share/qcom/sdm845/OnePlus/

%changelog
* Fri Nov 27 2026 OnePlus Fedora Maintainer <maintainer@localhost> - 19-1
- Initial RPM port of postmarketOS/Nura firmware-oneplus-sdm845 v19
