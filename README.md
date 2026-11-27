# OnePlus 6 (`enchilada`) — Fedora 45 (Phosh + Mainline Linux)

传统可变 **Fedora 45 (`aarch64`)** + **Phosh** 移动桌面环境，面向 **OnePlus 6 (`enchilada`)**：
- **最新主线内核**：追踪 [`sdm845-mainline/linux`](https://gitlab.com/sdm845-mainline/linux) 与 postmarketOS/Nura 配置（当前 `7.1.0-rc1-sdm845`），开启 EFI ZBOOT、SELinux、压缩固件加载与大号终端字体（`TER16x32`）。
- **独立固件 RPM**：移植自 postmarketOS/Nura 的 `firmware-oneplus-sdm845`（含 450 个 Hexagon 传感器校准文件与安装矩阵补丁），无需依赖原厂 Android `vendor` 分区。
- **U-Boot + `systemd-boot` (UEFI) 引导**：不修改手机原厂 GPT 分区表，支持标准 Fedora `dnf upgrade` 自动更新内核、DTB 与多内核回滚菜单。
- **GitHub Pages 第三方 DNF 源**：GitHub Actions 在原生 ARM64 runner 上自动编译 RPM 并发布 DNF 仓库，手机端直接 `sudo dnf upgrade` 即可在线升级内核、固件与设备包。

---

## 一、分区映射（原厂 GPT 分区表，无需重新分区）

| 手机分区 | 刷入镜像 | 用途 |
| :--- | :--- | :--- |
| `dtbo_a` / `dtbo_b` | *(擦除)* | 避免 Android 原厂 DTBO 干扰主线内核设备树 |
| `boot_a` / `boot_b` | `u-boot-oneplus-enchilada.img` | 链式引导 U-Boot UEFI（开机按住音量减可进菜单/UMS/Fastboot） |
| `system_b` | `fedora_esp.img` | 512 MiB FAT32（4K 扇区）EFI 启动分区，挂载于 `/boot` |
| `userdata` | `fedora_rootfs.img` | Ext4 根文件系统 `/`，首次开机通过 `x-systemd.growfs` 自动扩容占满全部空间 |

---

## 二、快速刷机

从 [GitHub Releases](https://github.com/nekoaoxiang/OnePlus-6-Fedora/releases) 下载镜像（若下载的是 `fedora_rootfs.img.zst`，先 `zstd -d fedora_rootfs.img.zst` 解压），将一加 6 进入 Fastboot 模式后执行：

```bash
./scripts/flash.sh
```

或手动执行（注意一加 6 刷入 `userdata` 需先 `erase` 并加 `-S 256M` 避免 ABL 大分片损坏）：

```bash
fastboot erase dtbo_a
fastboot erase dtbo_b
fastboot flash boot out/images/u-boot-oneplus-enchilada.img --slot=all
fastboot flash system_b out/images/fedora_esp.img
fastboot erase userdata
fastboot -S 256M flash userdata out/images/fedora_rootfs.img
fastboot reboot
```

### 默认登录与调试
- 用户：`fedora` / 密码：`fedora`（`wheel` 组，具备 `sudo` 权限，首次登录后请修改密码）
- `root` 密码：`fedora`
- 开机自动启用 USB 网卡（手机 IP `172.16.42.1`，电脑自动获取 `172.16.42.2`）与 SSH：`ssh fedora@172.16.42.1`

---

## 三、自建 GitHub DNF 第三方源

本仓库通过 `.github/workflows/build-repo.yml` 自动发布 DNF 源至 GitHub Pages（首次推送后请在仓库 `Settings → Pages → Source` 选择 **GitHub Actions**）。

镜像已默认内置 `/etc/yum.repos.d/oneplus-enchilada.repo`；如需手动添加：

```bash
sudo tee /etc/yum.repos.d/oneplus-enchilada.repo <<'EOF'
[oneplus-enchilada]
name=OnePlus 6 (enchilada) Fedora Repo (GitHub Pages)
baseurl=https://nekoaoxiang.github.io/OnePlus-6-Fedora/fedora-$releasever-$basearch/
enabled=1
gpgcheck=0
priority=10
skip_if_unavailable=True
EOF

sudo dnf upgrade
```

---

## 四、本机 Podman 构建流程

支持在 `x86_64`（需安装 `qemu-user-static` 与 `qemu-user-static-binfmt`）或原生 `aarch64` Linux 主机上使用 Podman 一键构建：

```bash
# 1. 编译 U-Boot
./scripts/build-uboot.sh

# 2. 编译定制 RPM 包并生成本地 DNF 源
./scripts/build-rpms.sh all

# 3. 打包 Fedora 45 Phosh 刷机镜像
./scripts/build-images.sh

# 4. 刷入一加 6
./scripts/flash.sh
```

## 致谢与上游项目
- [postmarketOS / Nura (`pmaports`)](https://gitlab.nura.eco/postmarketOS/pmaports)
- [`sdm845-mainline/linux`](https://gitlab.com/sdm845-mainline/linux) & [`firmware-oneplus-sdm845`](https://gitlab.com/sdm845-mainline/firmware-oneplus-sdm845)
- [Pocketblue (`pocketblue/pocketblue`)](https://github.com/pocketblue/pocketblue) & [`gmankab/u-boot`](https://github.com/gmankab/u-boot)
