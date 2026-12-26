# macOS on Reims

Launch **macOS Tahoe (x86-64)** from the app menu or run `macos`. `macos status`
shows the VM settings. `macos shutdown` waits for a clean shutdown, including
any save prompts in the VM. Finish file transfers first.

The launcher icon is a circular crop of [Tahoe Light from 512 Pixels](https://media.512pixels.net/downloads/macos-wallpapers-6k/26-Tahoe-Light-6K.png).

## Choosing a guest

| Launcher | Start | Inspect | Shut down | Local SSH port |
| --- | --- | --- | --- | --- |
| macOS Tahoe (x86-64) | `macos x86` | `macos x86 status` | `macos x86 shutdown` | 10022 |
| macOS (ARM64) | `macos arm` | `macos arm status` | `macos arm shutdown` | 10023 |

The optional ARM64 guest has its own disk and account. On Intel it uses
QEMU CPU emulation, which is slower than Tahoe under KVM. The existing
clipboard and SSHFS services stay paired to Tahoe.

For macOS 27.3, use the December 22 build or newer for ARM because the
[December 14 graphics driver fails to load](https://github.com/steelbrain/reims-vgpu/issues/281).
Keep the Tahoe binary in place. Extract the verified x86-64 Linux release
under `~/.local/opt` and select it for ARM only:

```bash
ln -s ~/.local/opt/reims-vgpu-2026-12-22.6f5b0c8-linux-x86_64/bin/reims-ctl ~/.local/bin/reims-ctl-arm64
reims-ctl-arm64 create macos-arm64 --ipsw latest --cpus 4 --memory 6G --resolution 1600x900 --ssh-port 10023
macos arm
```

Wait for the first boot to create the Data volume and reset. With the guest
stopped, run `"$(dirname "$(realpath ~/.local/bin/reims-ctl-arm64)")/reims-restore" finish-eacs ~/.local/share/reims-ctl/vms/macos-arm64`.
Repeat the first boot and finish step only if requested. Then start `macos arm`
for Setup Assistant. The IPSW download selects Apple's current release.

## New x86-64 Omarchy laptop

Use Linux 7.2+, a working Vulkan driver, and access to `/dev/kvm` and
`/dev/udmabuf`. From the repo root:

```bash
sudo pacman -S --needed stow openssh sshfs wl-clipboard patch curl vulkan-tools dtc libslirp spice
./scripts/stow.sh --package macos
./scripts/configs/install-macos.sh
```

The installer verifies the pinned Reims release and clipboard download. It
creates `tahoe-gpu` only if absent (4 vCPUs, 6 GiB, 1600×900, automatic GPU
selection). Check `reims-ctl doctor` and `reims-ctl gpus`. The prebuilt release
lacks the source checkout used for `reims-ctl update`. To select a specific
GPU, use `reims-ctl set tahoe-gpu --gpu NUMBER` while stopped.

For a fresh install, run `macos`, use Disk Utility in Recovery to format the
new blank virtual disk as APFS, and install Tahoe. Run `reims-ctl eject tahoe-gpu`
after installation. [Reims instructions](https://github.com/steelbrain/reims-vgpu).

## Move an existing VM

With the VM shut down, securely copy the whole `~/.local/share/reims-ctl/vms/tahoe-gpu/`
directory to the same location **before** running the installer. This keeps
OpenCore, firmware variables and Mac identity. Check the saved GPU selection
on the destination. If you have only a standalone disk, pass its path to
`./scripts/configs/install-macos.sh /path/to/disk.qcow2` instead. This makes
a copy with a new Mac identity. Never format an imported disk.

## Sharing

Run `tahoe-pair` once per host. Enable Remote Login for your Mac account,
verify the host fingerprint and enter the password in the terminal.
SSH uses `127.0.0.1:10022`. The user services mount the guest home at
`~/macos` and sync new clipboard text in both directions. Copied secrets can
cross devices. Pause with `systemctl --user stop reims-clipboard` and resume
with `systemctl --user start reims-clipboard`.

Keep disks, `~/.ssh/reims-macos*` and `~/.config/tahoe-sharing.env` out of Git.
The installer applies `scripts/configs/reims-clipboard.patch` to
[reims-clipboard](https://github.com/vintoware/reims-clipboard) for strict host
key checks and to skip existing clipboard text on reconnect.
