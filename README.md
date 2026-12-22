# Blue Mess Edition

Blue Mess is a lightweight Linux desktop based on Debian Sid (unstable).
It uses OpenRC, SDDM for graphical login, and Openbox with an XFCE panel
and terminal. NetworkManager handles networking and PipeWire handles audio.

## Recommended hardware

The installer requires a 64-bit x86 PC (amd64). Boot in **UEFI mode**
with **Secure Boot disabled**.

| Component | Recommended for everyday use |
| --- | --- |
| Processor | Intel or AMD with at least 2 cores |
| Memory | 4 GB RAM, or 8 GB for multitasking |
| Storage | 32 GB SSD, or 64 GB+ for larger apps and files |
| Graphics | Linux-compatible integrated or dedicated graphics with Xorg support |
| Display | 1280 × 800 or higher |

In a [2 GiB virtual machine test](https://github.com/aksulightning/bluemess/actions/runs/51057355658/job/157644529272),
the desktop used **408–419 MiB** at idle across three boots with no swap.
The [1024 MiB limit](docs/benchmark.md) applies to idle desktop usage.
Minimum RAM on physical hardware is still unverified.

## Install

**Back up your files first. The installer erases the entire selected disk.**
Installation works offline. Try a virtual machine first if you want to keep
your current operating system.

1. [Build an ISO from this branch](docs/building.md) or download the
   [untested development ISO](https://github.com/aksulightning/bluemess/releases/tag/untested-refreshing)
   and `SHA256SUMS`. The download tracks `main` and may differ from this branch.
2. Run `sha256sum -c SHA256SUMS` in the folder containing both files.
3. Write the ISO to a USB drive or attach it to a UEFI virtual machine.
   Boot the installer and log in as `root` with the password shown on screen.
4. Run `bme-install --dry-run` to preview the disk layout. Then run
   `bme-install`, check the target disk carefully and follow the prompts.
5. Shut down, remove the installation media and boot from the installed disk.
   Sign in through SDDM with the account you created. If an older image opens
   a text login on tty1, sign in and run `bluemess-desktop start`.

## First steps

- Press **Ctrl+Alt+T** to open a terminal. Use `sudo` for administration.
- Press **Ctrl+Alt+F2** or **Ctrl+Alt+F3** for a recovery console.
- Automatic screen locking is off by default. Log out before leaving a shared PC.
- Use `sudo bluemess-greeter-switcher` to choose SDDM or agetty for the next boot.
  [Tuigreet](docs/tuigreet.md) is optional.
- For domain accounts, see the [Active Directory setup and recovery guide](docs/active-directory.md).

[Desktop and login help](docs/troubleshooting.md) · [Startup commands](docs/autostart.md) ·
[Apps and Flatpak](docs/script-parity.md) · [GPU setup](docs/gpu-install.md) ·
[Project status](docs/status.md) · [MIT license](LICENSE)
