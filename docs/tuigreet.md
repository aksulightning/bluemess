# Optional Debian tuigreet

New Blue Mess installations use SDDM. Standard images omit both greetd and
tuigreet. Use `sudo bluemess-greeter-switcher agetty` and reboot for the
supported text login. tty2, tty3 and the serial recovery login stay available.

## Optional image and VM test

To include the two packages from the signed snapshot, pass
`-e BME_WITH_TUIGREET=1` to Docker when running `build/build.sh` in the
[documented builder](building.md). The optional image still starts SDDM.
The build checks Debian's pinned `tuigreet` version against `build/inputs.env`,
the greetd account and PAM stack, and the native OpenRC wrapper.

In a clean checkout with the builder ready, run

```sh
docker run --rm --privileged -e BME_WITH_TUIGREET=1 -e VERSION=0.1.0-dev -e SOURCE_COMMIT="$(git rev-parse HEAD)" -v "$PWD:/src" bme-builder build/build.sh
docker run --rm --privileged -v "$PWD:/src" bme-builder -c 'python3 vm/verify.py --greeters-only --with-tuigreet --iso out/blue-mess-edition-0.1.0-dev-amd64.iso --output out/greeter-verification'
```

The manual greeter workflow also offers a `with_tuigreet` checkbox. It
builds the optional image and adds the actual tty1 startup, recovery and
login checks. A failure fails that run. Ordinary pull requests exercise
SDDM and agetty without requiring the optional packages.

To select the optional greeter on an image that includes it, run
`sudo bluemess-greeter-switcher tuigreet` and reboot. The pinned 0.9.1-7
binary has failed to display its prompt. Keep a working recovery console
and use `sudo bluemess-greeter-switcher sddm` there to restore SDDM on
the next boot. On an existing system where you separately installed both
packages, run `sudo dpkg-reconfigure bme-config` to register the native
service before switching. Saved selections survive upgrades. Older systems
without a selection file keep the legacy behavior when both programs exist.

## Existing installations

Installing a new `bme-config` package alone does not replace `tuigreet-bme` or
change an installed system's APT sources. From a recovery console (tty2/tty3),
first update the existing Blue Mess Debian source entry to the snapshot below.
Preserve the other APT policy and avoid adding a second, moving Sid source:

```text
deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261121T023257Z/ sid main non-free-firmware
```

Then inspect and perform the replacement explicitly:

```sh
sudo apt-get update
apt-cache policy tuigreet tuigreet-bme
sudo apt-get -s install --no-install-recommends tuigreet=0.9.1-7 tuigreet-bme-
sudo apt-get install --no-install-recommends tuigreet=0.9.1-7 tuigreet-bme-
dpkg-query -W -f='${binary:Package} ${Version} ${Status}\n' tuigreet
```

The trailing minus requests removal of the temporary package in the same APT
transaction. Review the simulated removals and dependency changes before the
real transaction. This does not request a full system upgrade. Reboot when
ready to use the replacement; do not restart greetd during an active tty1
session. If selecting it again is needed, use
`sudo bluemess-greeter-switcher tuigreet` before rebooting.

## Validation and known limitation

Debian 0.9.1-7 changes maintainer metadata relative to 0.9.1-6. Its Debian patch
series does not include the terminal-startup backport or exit-cleanup patch
previously shipped in `tuigreet-bme`. The replacement is an explicit return to
the official Debian binary, not a claim that the reported greeter bugs are fixed.
[Debian #1153617](https://bugs.debian.org/1153617) reports the startup race in
0.9.1-7; its status was pending when checked on 2026-11-21.

The standalone package workflow is disabled, at the user's request, and archived
at `.github/oldworkflows/package-validation.yml`. It no longer runs on pushes or
pull requests. The retained workflow definition configures `greetd` and verifies
its `_greetd` account before
installing the official tuigreet binary with signature verification. This avoids
a missing-user warning from tuigreet's tmpfiles configuration in the isolated
test container. It then runs `build/check-tuigreet-pty.py`, which reports the
child's exit status and captured terminal output if Linux reports PTY closure
as EIO. It retains the delayed cursor replies, keyboard/session IPC and clean-exit
checks; failures remain failures. The
greeter workflow exercises the real login-manager transitions. The snapshot
workflow tests the SDDM default and runs the full offline installation, desktop and three-boot memory
suite on disposable QEMU disks. These checks do not establish physical AMDGPU
or Libreboot compatibility. Actual outcomes are recorded in [status.md](status.md).

References: [Debian changelog](https://metadata.ftp-master.debian.org/changelogs/main/t/tuigreet/tuigreet_0.9.1-7_changelog),
[snapshot package history](https://snapshot.debian.org/package/tuigreet/).
