# Implementation record

## 2026-12-22 — SDDM default and 1024 MiB desktop budget

Fresh installations now boot to SDDM. The installer uses agetty and
tty2, tty3 and serial recovery stay available on installed systems.
Upgrades preserve the saved choice. Standard images omit greetd and
tuigreet. The [optional image and login test](tuigreet.md) keep the
Debian startup problem reproducible without requiring those packages
for an SDDM installation.

The [desktop benchmark](benchmark.md) now measures three real SDDM
sign-ins with the usual services, the same unrounded memory metric and
zero swap use. The per-boot limit is 1024 MiB. The installed VM has
2048 MiB so an overrun can be detected. The installer retains 1024 MiB.
Earlier measurements used a different desktop login and VM size.
Their recorded outcomes stand.

All 133 tests passed locally under dash. The new checks cover the budget
boundary, an undersized VM, saved choices without optional packages, and
the distinction between standard and explicitly requested login tests.
The [draft PR](https://github.com/aksulightning/bluemess/pull/9) tracks
the hosted builds, real login tests and current readings. The manual
username form test uses a local user in the disposable VM. A joined
desktop session still requires separate verification.

The preceding candidate on `310dafa` passed the
[isolated Samba lab](https://github.com/aksulightning/bluemess/actions/runs/51046018934/job/157605910977)
including a real join, identity lookup, PAM session, private home,
password-required sudo, revocation and online leave. Its agetty desktop
used 390.015625, 394.76953125 and 404.8515625 MiB, failing the former
350 MiB limit. Its [greeter job](https://github.com/aksulightning/bluemess/actions/runs/51046019079/job/157606078972)
passed SDDM and agetty before timing out at the optional tuigreet prompt.

## 2026-12-22 — optional Active Directory workstation client

**Draft for review.** The client and tests are implemented. The live domain
and reboot acceptance checks are outstanding. See the [operator guide and
lab checklist](active-directory.md).

- `packages/bme-config/root/usr/bin/bluemess-domain` is the ash entry
  point. The `usr/lib/blue-mess/domain/` helpers use isolated Python and
  standard-library file, locking, process and socket APIs. The desktop
  already includes this interpreter. They handle optional APT installation,
  DNS discovery, clock and controller checks, direct adcli enrollment,
  diagnostics, repair, group-based sudo and removal.
- `usr/share/blue-mess/domain/` contains the inactive OpenRC service,
  separate insserv metadata and Debian PAM profile. Enrollment enables
  SSSD AD with GPO enforcement, NSS, Kerberos and first-session home
  creation from the installed skeleton. `usr/share/sddm/themes/blue-mess-domain/`
  adds manual username entry without directory enumeration. No desktop
  session commands, local groups or default login manager changed.
- `packages/bme-config/prerm` protects active enrollments on package
  removal. No manifest, init provider, image package dependency or
  default runlevel changed. The utility checks APT removals, upgrades and
  incompatible init packages before offering installation.
- Enrollment requires a dedicated keytab and SSSD configuration. adcli
  prompts directly. No administrator password is handled by the client.
  Root-owned state tracks files and interruptions. Leave checks ownership
  and preserves homes. Sudo rules are opt-in, validated, numeric and
  password-required. Local rollback cannot undo a remote AD change.
  Only fictional infrastructure appears in the new examples and fixtures.
- `build/check.sh`, `build/check-domain.sh` and `tests/test_domain.py`
  cover syntax, package testing and lifecycle cases. The README, architecture
  page and operator guide describe deployment and recovery.

### Local results

- 126 tests passed under dash, including 21 domain tests. Network, package,
  enrollment, SSSD, service and sudo interactions in the lifecycle cases
  were simulated. The Debian PAM round trip used the real local
  `pam-auth-update` with an isolated root and separate debconf database.
- Built and inspected the Debian package with `dpkg-deb`, checked the ash
  entry point with dash, checked the host scripts with Bash and verified
  the privilege refusal. Qt 6 loaded the form offscreen and a mock greeter
  exercised submission and clearing the password on failure.
- Reviewed Sid package metadata, init file placement, upstream login
  behavior and the repository's diversion pattern. The exact pinned
  package set and its installed SSSD init script still need the disposable
  builder check. That check validates the vendor script and diversion,
  SSSD settings, PAM activation and sudo syntax.

### Hosted validation

The PR snapshot job now runs the optional client check in a separate
disposable root, with the source mounted read-only. The first run passed
the BusyBox and ShellCheck stage, installed the selected client packages
alongside OpenRC and elogind, and verified the Debian SSSD diversion and
native classification. The pinned SSSD validator rejected the obsolete
`config_file_version` option. It has been removed. See the latest PR checks
for the rerun, including PAM and sudoers validation. The corrected
package-only check passed in [run 51041098972](https://github.com/aksulightning/bluemess/actions/runs/51041098972).
The subsequent lab extension uses `build/domain-lab.py` to run a Samba
DC and real client in separate disposable roots with an isolated network.
It substitutes the PID 1 and clock checks and starts SSSD directly.
Check the latest snapshot job for its result.

### Remaining verification

BusyBox, ShellCheck, Docker and QEMU were unavailable in this workspace.
The signed Sid package check, ISO and VM suite, live Samba and Microsoft
AD joins, policy enforcement, account renewal, failover and remote removal
were not run locally. Real console, SDDM, SSH, sudo, home creation, cached
authentication, local recovery and reboot persistence still need isolated
testing. The stock greeter requires the new manual form for unlisted
accounts. Custom themes and nonstandard PAM or multiple identity providers
need site review. No release or live compatibility claim is made here.

## 2026-11-22: disable standalone tuigreet package validation

At the user's request, moved `.github/workflows/package-validation.yml` to
`.github/oldworkflows/package-validation.yml`, following the existing workflow
archive convention. GitHub no longer discovers it as an executable workflow.
The PTY diagnostic script and archived definition remain available. Disabling
the workflow does not repair the pinned Debian binary's startup failure or
change the agetty default. ISO construction, the full snapshot VM suite and
the login-manager matrix retain their existing definitions.

Validation: the active workflow directory no longer contains the package
workflow; the archived YAML is unchanged and parses successfully. Previous
run results remain in the implementation record below.

## 2026-11-22: AMD installer firmware, agetty default and MenuLibre removal

- Added `firmware-amd-graphics` to the separate installer manifest. The target
  already has the AMD firmware/Mesa stack. A packaged initramfs hook includes
  AMDGPU with its dependencies and available firmware, without forcing loading.
  The package activates Debian's update-initramfs trigger.
- Added an image-content checker that extracts each final initramfs, verifies
  AMDGPU and kernel-declared Stoney firmware, handles compressed files and
  image-local symlinks, and records storage/input modules and microcode status.
  Both role reports are required by the delivery gate.
- New images explicitly select agetty on tty1. Existing saved greeter choices,
  and the legacy tuigreet fallback for installations without saved state, are
  preserved. The official Debian binary is still installed as an option; no
  private rebuild or speculative startup delay was introduced.
- Retained the separate tuigreet PTY and greeter-matrix checks. The full image
  suite now tests the approved agetty default, including supervised recovery,
  PAM/elogind authentication, desktop/logout and the unchanged memory gate.
- Installed-disk VM boot now uses pristine OVMF variables after offline
  installation, verifying the EFI fallback independently of saved boot entries.
- Removed MenuLibre from `bluemess-install-flatpaks`. Existing copies/data are
  preserved. Tests verify the remaining application set on repeated setup.
- Expanded snapshot validation path coverage to installer, package/config,
  build, VM and test changes, and retained hardware reports in CI artifacts.
- Corrected the isolated Debian greeter check to install/configure greetd and
  verify `_greetd` before tuigreet's tmpfiles hook runs. PTY closure now reports
  the child's exit status and terminal output, while remaining a failed check.
  Real-PTY regression tests cover crashed and clean early exits.

Local validation: 105 unit tests passed under dash. Changed Python, host shell
and workflow syntax checks passed. BusyBox, ShellCheck, Docker and QEMU are
unavailable in this workspace.

Hosted results for image/VM code commit `c091da32704febee3e13d0fe2f788c747cfc3d77`:

- [ISO build 45039630426](https://github.com/aksulightning/bluemess/actions/runs/45039630426)
  passed. Both final image-content checks verified AMDGPU and the declared
  Stoney firmware. The downloadable artifact remains explicitly UNTESTED.
- [Package check 45039634746](https://github.com/aksulightning/bluemess/actions/runs/45039634746)
  passed all 103 then-current tests under BusyBox ash and the syntax/ShellCheck
  checks. The official tuigreet startup check failed; the isolated account
  setup and improved failure diagnostics described above follow this result.
- [Full snapshot run 45039634725](https://github.com/aksulightning/bluemess/actions/runs/45039634725)
  passed USB/optical boot, offline installation, fresh-variable disk boot,
  agetty authentication/recovery, desktop/audio, logout, package/APT and
  development-tool checks. The first benchmark boot failed a test assumption:
  it inspected the terminal's first child, a GTK image-loader helper, while an
  ash child was already running. The verifier now searches all direct children
  for the BusyBox ash process. Memory acceptance remains unmeasured.
- [Greeter run 45039634782](https://github.com/aksulightning/bluemess/actions/runs/45039634782)
  confirmed the default agetty desktop and preserved the active session when
  selecting SDDM/reconfiguring the package. Its wrong-password check sent input
  while SDDM still showed a black screen, before its theme was ready. The
  verifier now waits for the greeter's mapped, focused X11 window instead of a
  process plus a fixed delay. The complete SDDM/tuigreet matrix remains pending.

The full-run candidate ISO SHA-256 is
`6ede9dc59aeec44ba990a2713cce4cb20be9659698b7befb4708f0da968f8796`.

[Diagnostic package run 45041157138](https://github.com/aksulightning/bluemess/actions/runs/45041157138)
on `25d847a2bf07c9765febbc2a35e9805f34d34440` passed all 105 tests under
BusyBox ash and static checks. Greetd created `_greetd` before tuigreet's package
configuration, removing the missing-user warning. The actual binary still
exited with status 1 at cursor-reply delay 0, after emitting alternate-screen
and cursor-position requests and before drawing the login UI. Its startup
check correctly remains failed; EIO no longer hides this result.

The corrected [greeter run 45041978292](https://github.com/aksulightning/bluemess/actions/runs/45041978292)
on `88c6deb05844c4e7f0c3bc765cdfc7ace3b896cc` passed SDDM wrong-password
rejection, real desktop/audio authentication, repeated login/logout, another
reboot, root/user autostart checks and switching back to agetty. It then failed
only when waiting for the optional tuigreet Username prompt. The SDDM readiness
correction is therefore exercised in the real VM; the Debian greeter defect
remains visible. Its candidate ISO SHA-256 is
`9f295e0fa6170d2d4c372782b52366e010510e3d07a78d705713ed190305542e`.

The corrected [full snapshot run 45041978168](https://github.com/aksulightning/bluemess/actions/runs/45041978168)
on the same code completed all functional assertions: USB and optical boot,
offline installation, fresh-variable disk boot, console authentication and
recovery, networking/APT, desktop interaction, logout, development tools, all
four audible playback captures, three real reboots and clean poweroff.
The terminal-child readiness correction passed on every benchmark boot.

RAM acceptance **failed** on all three boots with the existing 350 MiB limit,
the normal delivered services and zero swap use:

| Boot | MemTotal (KiB) | MemAvailable (KiB) | Used (MiB, unrounded) | Swap used (KiB) |
| --- | ---: | ---: | ---: | ---: |
| 1 | 979364 | 567820 | 401.8984375 | 0 |
| 2 | 979364 | 564968 | 404.68359375 | 0 |
| 3 | 979364 | 573748 | 396.109375 | 0 |

The exact PR-merge build source is `c60f1551c190cff626e3e8f7f540499c68534893`
(feature head `88c6deb05844c4e7f0c3bc765cdfc7ace3b896cc`). Its ISO SHA-256 is
`84892e1cdfaa43cd50f24cee563b04ce476fb439eb8e6f0b6c14c37e0fd875b5`.
Build metadata retains `validated: false`; raw memory and process PSS evidence
are retained in the run artifact. Memory acceptance remains a separate blocker.
The limit and normal services were not changed, and no failed candidate has
been marked validated. The reported physical HP compatibility remains unverified.

Known blocker: main's [Debian package check 45000548675](https://github.com/aksulightning/bluemess/actions/runs/45000548675)
passes static checks but fails the official tuigreet PTY startup check after
approximately two seconds. Upstream 0.9.1 initializes its event reader before
the terminal; Debian still lists 0.9.1-7. The agetty default is a product fallback,
not evidence that this package bug is fixed. The full optional greeter matrix
continues to exercise tuigreet after agetty and SDDM.

HP/Libreboot hardware acceptance is **not run**. Its exact firmware payload,
GPU/controller IDs and failing stage remain unconfirmed. See the
[hardware acceptance record](hardware/hp-chromebook-11a-g8-ee.md). No legacy BIOS
installation path or global `nomodeset`/ACPI workaround was added.

## 2026-11-21: return to official Debian tuigreet and refresh the snapshot

Rechecked Debian's archive timestamp API and pinned the latest available
snapshot, `20261121T023257Z`. Its signed Sid amd64 index contains official
`tuigreet=0.9.1-7`; no newer revision was listed. Locally verified the InRelease
signatures with the Debian archive keyring, the Packages SHA256 and the binary
package SHA256 (`3849e97bb3adafcba487e4dd5c60fa7426e4bbe3a05580bcbd303e7a4eeeaece`).

Retired the temporary `tuigreet-bme` package, both local patches, its Rust build
dependencies and its separate release bundle. New targets obtain `tuigreet`
through signed APT metadata. Image construction asserts its exact version and
rejects the temporary package. The full VM package check now requires Debian
tuigreet. Existing installations have explicit APT migration instructions;
package configuration does not silently change sources or replace the greeter.

The existing PTY test is retained unchanged and now targets Debian's binary.
A separate snapshot workflow runs the full offline install, desktop and
three-boot memory suite in addition to the existing greeter workflow. No
release publishing is added to validation. Debian's 0.9.1-7 changelog only
changes maintainer metadata, and startup-race bug #1153617 remains pending.
This package replacement is not evidence that either reported hardware symptom
is resolved.

Local shell/Python/workflow syntax checks and the `bme-config` package build
passed. The PTY test cannot run locally because this workspace rejects Unix
socket creation; Docker, QEMU, BusyBox and ShellCheck are unavailable here.
All 96 local unit tests passed under dash.

Hosted results for code commit `983e415a54481683dbc58f6f06727e6200980fbf`:

- [Package check 44879654824](https://github.com/aksulightning/bluemess/actions/runs/44879654824)
  passed all 96 tests under BusyBox ash and the ShellCheck/syntax checks. APT
  installed the official 0.9.1-7 binary; the retained PTY test failed after
  approximately two seconds with EIO on the terminal master. This is not a
  passing startup/session/exit result.
- [ISO build 44879633591](https://github.com/aksulightning/bluemess/actions/runs/44879633591)
  successfully assembled and checksummed an UNTESTED candidate. The target
  package/version assertions passed; its kernel is 7.3.5+deb14-amd64.
- [Full snapshot test 44879654923](https://github.com/aksulightning/bluemess/actions/runs/44879654923)
  booted the USB installer, rejected installation onto its own medium, completed
  the real offline installation, and booted the installed system with native
  OpenRC. Serial authentication, DHCP/DNS and the package/APT checks passed.
  It then failed waiting for tuigreet's Username prompt on tty1. Saved system
  logs show repeated greeter exits without a session after roughly two seconds,
  followed by OpenRC's respawn limit. The saved process list has agetty on tty2
  and tty3, with no competing tty1 agetty. This reproduces a default-greeter
  startup failure in QEMU without NVIDIA hardware.
- [Focused greeter run 44879654804](https://github.com/aksulightning/bluemess/actions/runs/44879654804)
  passed its static checks; its runtime result was not available when this
  record was written.

Desktop, SDDM, three-boot memory acceptance and the reported physical-machine
symptoms remain unverified. The replacement stays a draft change; no validated
release was published. Validation failures have not been waived or patched out.

## 2026-11-16: generic commands once per boot, without login

Added the native system `bme-autostart` service and POSIX/ash
`bluemess-autostart` runner. Administrator root hooks and explicitly selected
ordinary-user boot hooks run without interactive login or OpenRC user services.
The user launcher drops UID/GID/groups with `runuser` before accessing the home
scripts and supplies a clean environment. Desktop hooks use a separate scope
inside the shared authenticated X11/D-Bus session.

Boot IDs, persistent per-script attempt records and scope locks prevent automatic
replay on service restart, concurrent launch or full logout/login. Each foreground
hook has a bounded runtime; failed/incomplete attempts require an explicit retry.
Logs retain the latest and previous attempts. Empty defaults do no custom work.
Target integration is enabled once, preserves later administrator disablement,
and never executes hooks during package configuration. Installer media stays
disabled. Existing daemon and desktop component ownership is unchanged.

Validation: all 96 local tests passed under dash, including 13 new autostart
tests with real subprocesses, locks, timeouts, interruption cleanup and isolated
package-upgrade/image-configuration fixtures. The `bme-config` Debian package
build and changed shell/Python syntax checks passed. BusyBox, ShellCheck, Docker
and QEMU are unavailable in this workspace; hosted target-shell checks are
pending. VM probes were added to the existing greeter suite for two boots before
login, correct user identity/environment, service restart and repeated desktop
login. These probes have not yet run in a VM. No ISO boot, hardware or memory
acceptance is claimed, and the rolling ISO workflow remains UNTESTED.

## 2026-11-10: wait for login-manager startup in VM verification

- [Hosted run 42611300029](https://github.com/aksulightning/bluemess/actions/runs/42611300029)
  passed static checks and ISO assembly, then failed because `root_state`
  queried greetd while OpenRC still reported `starting` (status 8). Serial
  authentication had completed before greetd's readiness/settling hook.
- Added a bounded service-status wait before the installed-system assertions
  and the SDDM/agetty reboot checks. Already-started services proceed at once;
  persistent failures exhaust the wait and retain OpenRC status/boot diagnostics.
  The existing daemon, supervisor, greeter, authentication and desktop checks
  remain mandatory. No target service or startup timing was changed.
- All 81 local tests passed under dash, including seven VM readiness tests.
  Changed Python files compile and 47 literal guest commands pass dash syntax
  checking. Docker, BusyBox, ShellCheck and QEMU are unavailable locally;
  hosted target-shell checks and the focused VM matrix are pending this fix.
  Full release/RAM acceptance and the original physical-console issue remain
  unverified.

## 2026-11-09: greeter switcher and minimal SDDM integration

- Added `bluemess-greeter-switcher` with the ordered choices tuigreet, agetty
  and SDDM, a noninteractive interface and status output. Selection is for
  the next boot, with prerequisite checks, exclusive locking, write-failure
  rollback and preservation of recovery consoles and active sessions.
- Added SDDM to the pinned target manifest with QtQuick runtime, Qt XCB
  plugins and Mesa rendering support. The native OpenRC service uses Debian
  PAM/elogind, packaged sysusers/tmpfiles, the embedded theme, OpenRC power
  commands and the full Blue Mess desktop through Debian's Xsession wrapper.
  No Plasma desktop, autologin or second service supervisor is introduced.
- Package integration preserves the chosen manager and diverts SDDM's vendor
  init entry point. All three tty1 owners reject conflicting service starts.
  The session checker supports SDDM's allocated VT and private Xauthority.
- Added isolated switcher/rollback/session checks and a focused disposable-VM
  login matrix, with a dedicated PR workflow. All 74 tests passed under both
  local dash and the pinned builder's BusyBox ash; hosted static checks and
  candidate ISO assembly passed.
- [Hosted run 42608809521](https://github.com/aksulightning/bluemess/actions/runs/42608809521)
  passed the full focused matrix at `58d16a95c15bb2594fafb00ef7e6c44da7ae5cb0`:
  real offline installation, native OpenRC boot, greetd restart/crash recovery,
  default tuigreet authentication and desktop startup, selection during an
  active desktop, and preservation through `dpkg-reconfigure bme-config`.
- Real SDDM keyboard authentication rejected a wrong password, then completed
  three login/logout cycles, including one after reboot. The checks verified
  the Blue Mess session, elogind/seat/VT, runtime-directory permissions and SDDM's Xauthority,
  D-Bus, Openbox, panel, power manager, polkit, terminal and non-silent captured
  PipeWire playback. Saved screenshots show the delivered desktop.
- The same VM then selected agetty, rebooted, authenticated on tty1, launched
  the desktop, restored tuigreet across another reboot, and powered off cleanly.
  The harness now waits for terminal shell creation, asynchronous PAM rejection
  and Openbox window-manager readiness instead of assuming process creation is
  enough. No production authentication bypass or test account was added.
- This is focused QEMU/TCG validation, not full release/RAM acceptance or
  physical-hardware validation. It does not establish that the original
  reported greeter problem outside this VM is resolved.

## 2026-11-09: bounded greeter startup readiness and settling delay

- Native OpenRC greetd startup now waits at most 15 seconds for an accessible
  tty1 and a successful elogind D-Bus ping. Each ping has a one-second reply
  timeout; BusyBox timeout bounds the complete wait. Changed failure reasons
  are logged without repeating the same message on every probe.
- Added `/etc/conf.d/greetd` as a Debian conffile with a three-second settling
  delay, configurable from 0 to 30 seconds. Invalid settings fail before
  startup. Added the explicit dbus-bin dependency and required timeout applet.
- Existing two-second/five-per-minute OpenRC crash recovery remains intact.
  The readiness hook runs only on start or explicit restart, not on daemon
  respawns or login/logout. No periodic health checker or upgrade-time restart
  is added. The clock workaround and local greetd TOML settings are preserved.
- All 64 local tests passed under dash, including 11 new readiness/start-hook
  tests and a real 15-second outer-deadline test using host GNU timeout.
  Shell/Python syntax, new VM shell snippets, Debian package assembly,
  packaged helper permissions/content and conffile registration passed.
- The disposable-QEMU suite now checks explicit greetd restart and daemon
  crash recovery before login, and verifies that the daemon stays unchanged
  through desktop checks. Existing login/logout and three-boot checks remain.
  Docker, QEMU, BusyBox and ShellCheck are unavailable locally; the full static
  target checks, ISO/VM suite and physical-console validation remain pending.
  A startup race is still a hypothesis; this is not a verified display fix.

## 2026-11-09: terminal paste and F10 defaults

- Disabled XFCE Terminal's unsafe-paste dialog and menu shortcut key through
  its Xfconf preferences, so F10 is available to terminal applications.
- Added defaults for new users and users without terminal settings. Existing
  Xfconf files are preserved; legacy terminalrc files are left for Terminal's
  own migration. README commands apply only these two preferences explicitly.
- XML preferences, shell syntax, package contents, new-setting seeding and
  existing/legacy configuration preservation checks passed. Interactive paste
  and htop keyboard handling have not been tested locally.

## 2026-11-09: XFCE Terminal as the default

- Added xfce4-terminal alongside the retained xterm fallback. New images select
  its Debian x-terminal-emulator wrapper; new user defaults select it in XFCE,
  the panel launcher, Openbox shortcuts and terminal application menu entries.
  Shell launchers continue to run BusyBox ash as a login shell.
- Existing user configuration is preserved, with adoption steps in the README.
  Missing XFCE helper preferences are seeded at desktop startup.
- Updated VM terminal process/window discovery and benchmark documentation to
  exercise the delivered default terminal without changing the memory gate.
- All 53 existing tests passed under dash. Shell/Python syntax, skeleton XML,
  package assembly and packaged terminal-default checks passed. Graphical
  operation and ISO/VM validation have not been run; BusyBox and ShellCheck
  are unavailable locally.

## 2026-11-09: text-only APP MENU and panel ordering

- Added Whisker Menu as the first item on the bottom panel, with the exact
  title APP MENU and its button icon disabled. It opens All Applications.
  Window Buttons is last; other existing items retain their relative order
  and configuration.
- Added xfce4-whiskermenu-plugin to the target manifest. Its native title-only
  button setting avoids the built-in Applications Menu's always-visible icon.
  The pinned snapshot and session manager configuration are unchanged.
- Existing user layouts remain intact; the README documents adding the menu
  interactively. New users and users without panel settings get the default.
- XML parsing, plugin-ID consistency, existing-item preservation and packaged
  configuration checks passed. Interactive menu opening and application launch
  have not been exercised locally.

## 2026-11-09: keep tuigreet output updating while idle

- Enabled tuigreet's built-in clock with an explicit seconds format in the
  packaged greetd configuration. The existing render timer now has changing
  visible content every second, without synthetic login input or a new daemon.
- Upstream tuigreet 0.9.1 already schedules rendering twice per second;
  this change enables changing output, not an additional refresh timer or
  forced full-screen repaint. Hardware effectiveness remains unverified.
- Added instructions for updating existing installations whose local conffile
  is preserved on package upgrades. No private diagnostic logs were included.
- TOML parsing, command argument checks and package-content verification passed.
  Physical-console testing is still required before claiming the display
  problem is resolved.

## 2026-11-09: GPU installation preparation helper

- Added `bluemess-prepare-gpu-install` to the bme-config package. It asks for
  NVIDIA or AMD and confirmation that system updates have been installed,
  requires root on amd64, checks package state and prevents concurrent runs.
- NVIDIA preparation refuses existing APT-managed NVIDIA packages, pins the
  NVIDIA package families across architectures, enables i386 and installs the
  requested build/GLVND dependencies plus headers for the running kernel.
  Only after those succeed does it disable Nouveau and rebuild initramfs.
  It requires a reboot before the user runs the vendor installer; it never
  downloads or starts a `.run` file or unloads the active graphics driver.
- AMD preparation installs Debian firmware, Mesa and the AMD Xorg driver
  through APT without adding NVIDIA pins or blacklists. Both paths refuse
  package removals and report initramfs failures without claiming success.
- Added usage, retry and undo documentation. Existing custom configuration
  is preserved, and no private user diagnostic logs were added.
- All 53 local tests passed under dash, including 17 GPU preparation tests
  with isolated command stubs and real APT policy parsing for amd64/i386.
  Shell syntax checks and Debian package assembly passed; the packaged helper
  matches the source and is executable. BusyBox, ShellCheck, Docker and QEMU
  are unavailable locally. Actual package installation, initramfs rebuilding,
  vendor driver installation and physical NVIDIA/AMD operation remain untested.

## 2026-11-09: archive the verified ISO workflow

- Moved `.github/workflows/iso.yml` unchanged to
  `.github/oldworkflows/iso.yml`, outside GitHub Actions workflow discovery.
- The untested ISO workflow and rolling release remain active. Static tests,
  VM verification and the memory gate remain available through the documented
  local commands, but no longer run automatically through the archived workflow.
- Verified that the archived file retains the original Git blob and that
  `build-iso.yml` is unchanged.

## 2026-11-09: rolling untested release

- Successful pushes or manual builds on main now replace the
  `untested-refreshing` prerelease and tag after verifying the ISO checksum.
  Feature/fix branches still upload untested Actions artifacts.
- The release job serializes replacement, skips superseded commits, and
  uploads the replacement as a draft before publishing. Only the fixed
  rolling tag/release is deleted; existing commit-tagged releases remain.
- YAML parsing and embedded Bash syntax passed. Seven mocked lifecycle
  scenarios passed: first publication, replacement, orphan tag, stale
  commit, API lookup failure, bad checksum, and upload failure.
- Hosted publication is pending. Replacement is not atomic: an upload
  failure after deletion can leave the release absent or in draft until
  rerun. The untested workflow still skips static/VM/RAM validation.
- Verified run 42569950677 failed the unchanged 350 MiB RAM gate; the
  separate untested run 42569950675 successfully uploaded its ISO artifact.

## 2026-11-08: three login VTs, diagnostics on tty4 and automatic PipeWire

- Installed tty1 uses greetd/tuigreet, tty2 and tty3 use agetty, and tty4
  is diagnostics only. The native getty refuses other numbered terminals.
  Serial recovery remains separate from the F-key console layout.
- Both Linux boot paths select tty4 as /dev/console. Kernel output stays
  there while the greeter selects tty1; userspace syslog and supervised
  daemon messages are mirrored to tty4 and retained in /var/log/messages.
  The live installer selects tty1 after startup without a tty4 getty.
- The target explicitly includes PipeWire, WirePlumber, PulseAudio/ALSA
  compatibility, UCM profiles, pavucontrol and Intel/SOF audio firmware.
  One user-session script owns startup, readiness, duplicate prevention,
  bounded process recovery, restart, diagnostics and playback testing.
  The desktop starts it automatically and stops it on logout.
- Added real subprocess lifecycle tests, root-layout/GRUB tests, QEMU HDA
  playback capture, real tty2/tty3 authentication and tty4 routing probes.
  Playback is checked initially and on all three benchmark boots; missing
  or silent playback blocks the validated artifact gate.
- All 36 local tests passed under dash, shell/Python syntax checks passed,
  and the bme-config Debian package assembled successfully. Docker, QEMU and BusyBox are unavailable locally;
  hosted validation results follow; physical playback remains untested.
- Hosted runs 42520020576 and 42519994212 passed the BusyBox checks, ISO
  assembly, USB boot, offline installation, tty1/2/3 password login and tty4
  routing. Automatic PipeWire startup, crash recovery, explicit restart,
  captured non-silent HDA playback and desktop logout cleanup passed.
- Run 42519994212 also captured non-silent playback after two reboots. Idle
  memory was 357.04 and 350.73 MiB, above the unchanged 350 MiB limit.
  Both runs eventually hit the intermittent terminal-shortcut launch timeout.
  These candidates are not validated releases.
- Follow-up removes ten unnecessary persistent logging shells using exec and
  the existing BusyBox logger. The VM shortcut probe paces individual PS/2 key
  transitions and releases modifiers explicitly; this still exercises the real
  Openbox binding. New runs must establish whether it resolves the timeout.
  Failure diagnostics now include tty4. Full acceptance remains pending.

## 2026-11-08: greetd and tuigreet on installed tty1

- The pinned Debian Sid snapshot provides greetd 0.10.3-7 and tuigreet
  0.9.1-6. Installed-system tty1 now uses native OpenRC greetd with Debian
  PAM. Tuigreet opens an interactive ash login shell, which runs the
  existing per-user desktop auto-start hook.
- tty2 and the serial console use agetty. The live installer retains
  agetty on tty1. Upgrading `bme-config` with both greeter packages
  installed changes the next boot's runlevel links for older installations.
- Package assembly, runlevel fixtures, syntax checks and all 26 local
  tests passed. Hosted validation must exercise the real tuigreet password
  prompt, active seat and runtime directory, desktop startup and return
  to the greeter on logout.

## 2026-11-08: session checks at desktop startup

- Added `bluemess-session-check` for the active local tty1 session, elogind
  runtime directory, session D-Bus, and graphics and audio device access.
  It also reports X11 and PulseAudio sockets and dconf runtime access.
- Manual and automatic desktop starts record a pre-Xorg report. The
  packaged Openbox session records a second report after D-Bus starts.
  Both stages let startup proceed when the check finds a problem.
- All 26 local tests and the package build passed. Nine simulated cases
  covered healthy sessions and failures. The VM verifier checks that both
  reports ran. Hosted VM validation is pending.

## 2026-11-08: local seat and device permissions

- Removed the native udev service's `--resolve-names=never` option so the
  Debian rules can assign named groups to device nodes. Earlier NVIDIA logs
  showed denied access to a render node left at `root:root`.
- The installed VM suite now checks that input event devices have the
  `input` group and that the active tty1 login belongs to `seat0`.
  Local package assembly, shell syntax, and all 25 local tests passed.
  The new VM checks and physical device behavior still need verification.

## 2026-11-08: Openbox audio commands

- `bluemess-start-audio` uses the validated session runtime directory for
  both sockets, waits for PipeWire before starting its clients, and reports
  an already responding PulseAudio server. The previous launcher name is
  available as an alias.
- `bluemess-fix-audio` lists ALSA cards and server profiles or changes the
  profile of a named card. `bluemess-audio-panel` uses its server discovery
  to open `pavucontrol` against a responding socket.
- All 25 local tests passed. Simulated audio processes verified server
  discovery, profile commands, panel handoff, socket paths, startup order,
  and cleanup. The package build included all three commands and the alias.
  Playback through the new commands still needs hardware verification.
- A user trace showed that an Openbox terminal had a valid runtime directory
  but lacked a session D-Bus address. The audio launcher now starts a private
  bus in that case. Simulated checks covered missing and inherited addresses,
  an already running audio server, and cleanup on Ctrl+C.

## 2026-11-08: NVIDIA and Openbox audio troubleshooting

- On the reported RTX 3060 installation, DKMS matched the running kernel,
  `nvidia-smi` detected the GPU, and Xorg received the primary DRM device
  from elogind. The desktop user was denied access to the root-owned
  `renderD128` node. The troubleshooting guide records a temporary permission
  test, a local udev repair, and a separate X11 socket ownership repair.
- The user confirmed that manual PipeWire startup worked once the server was
  running before its clients. The optional `bluemess-audio-start` launcher
  waits for the PipeWire core and runs the three audio processes in the
  foreground Openbox terminal session. Audio packages are installed separately.
- All 25 local tests passed. A local package build included the executable
  launcher. Simulated audio processes verified startup order, duplicate
  prevention, and cleanup on interruption and process failure. Hardware
  playback through the new launcher has yet to be verified.
- A follow-up handles an unusable inherited `XDG_RUNTIME_DIR` by checking the
  existing elogind login directory. Eight simulated cases covered configured
  paths, fallback, and failure when neither directory is usable.

## 2026-11-08: commit-tagged ISO prereleases

- In [push run 40074552091](https://github.com/aksulightning/bluemess/actions/runs/40074552091),
  ISO assembly, VM verification and the release-job checksum passed. The
  release step then reported an HTTP 404 from GitHub CLI. The old script
  attempted to delete the previous alpha before staging its replacement.
- Feature branch pushes now use separate full-SHA prerelease tags ending in
  `-iso-tested` and `-iso-untested`. The tested release requires all acceptance
  gates. The untested release requires successful assembly and a matching
  checksum. Publication uses each workflow's own artifact and retains older
  published releases.

## 2026-10-24: add independent, untested ISO build

- Added a separate `.github/workflows/build-iso.yml` on branch pushes and
  manual dispatch (after merge to the default branch). It runs the pinned
  builder and ISO assembly, bypassing static checks, QEMU verification,
  the memory gate, and release publication. It does not depend on results
  of the existing verified workflow.
- A successfully assembled ISO is uploaded with an unmistakable
  `-UNTESTED` artifact name together with the checksum and build records.
  If image assembly itself fails, only the available diagnostics are kept.
  The original `iso.yml` acceptance and release requirements stay intact.
- The workflow has not yet been exercised by a hosted run. A build-only
  artifact is not evidence of a bootable or installable ISO.

## 2026-10-24: align publication-gate fixtures with 350 MiB

- The static validation step failed after the memory-limit update because
  tests/test_delivery.py still treated 300 MiB plus one KiB as over budget.
  Under the new 350 MiB threshold that reading is correctly accepted, so the
  negative test was obsolete; the release validator itself remains unchanged.
- The publication-gate fixtures now derive the exact boundary from the shared
  MEMORY_LIMIT_MIB setting, and assert rejection for one KiB above it, a
  single failing boot among three, missing readings, and swap usage.
  The accepted fixture exercises the inclusive limit.
- Full hosted CI and VM acceptance for the corrected commit are still pending.

## 2026-10-24: desktop idle memory acceptance raised to 350 MiB

- The preceding candidate (commit 6b5f5c5d76aec239bf460ffae0d94c1d68e07b7f,
  run 40027402814) passed USB and installed-disk boot, offline installation,
  networking/package checks, the complete desktop interaction and developer
  toolchain checks, logout, auto-start and three fresh benchmark boots.
  Its three unrounded desktop readings were 324.76171875, 327.05078125 and
  316.38671875 MiB, all with zero swap, so the 300 MiB gate failed.
- The new acceptance budget is 350 MiB for *each* fresh installed desktop
  boot. The original /proc/meminfo metric, 1 GiB reference guest, default
  services, 60-second settling period, three boots, zero-swap requirement and
  fail-closed publication behavior are unchanged. This changes the acceptance
  requirement, not the measured memory consumption.
- Boundary tests cover exactly 350 MiB, one KiB above it, a 325 MiB reading
  and zero-swap enforcement. The preceding run remains failed under its
  original 300 MiB requirement; it is not retroactively validated. A fresh
  full Actions run and successful artifact publication remain unverified.

## 2026-10-23: optional tty1 desktop startup and development tools

- Added user commands for persistent tty1 auto-start, status and manual desktop
  startup, with non-root/tty/display guards and default false. No autologin or
  automatic logout is introduced. Existing accounts can opt in via the packaged
  user-profile hook and session helper without replacing their own profiles.
- The Blue Mess session runs Openbox, one bottom XFCE panel, power manager and
  lxpolkit in one private D-Bus session. Companion processes stop on logout.
  Missing XFCE user settings are seeded without overwriting existing choices.
- Default idle sleep, blanking, dimming and locking are disabled. elogind handles
  lid suspend, and critical power requests PowerOff. UPower/polkit retain their
  packaged D-Bus activation. Physical battery/lid behavior is untested.
- Added build-essential, linux-headers-amd64, DKMS and Lua 5.4 to the target.
  Python is retained: the exact snapshot's openbox package directly depends on
  python3. Removing it would break Debian package dependencies.
- Focused local command/guard tests and syntax/XML checks precede the hosted
  offline installation/desktop suite. VM checks cover panel/power presence,
  logout cleanup, matching-header module compilation, C/Lua and auto-start on
  three reboots. The full delivered desktop retains the 300 MiB/zero-swap gate.
- All 24 local tests passed under dash; desktop shell/XML syntax and embedded
  verifier shell snippets passed. bme-config assembled successfully with a
  workspace TMPDIR. BusyBox ash, real window drag/keyboard resize, runtime and
  memory acceptance for this change remain pending the hosted run.

## 2026-10-23: restore Openbox window interactions

- The first alpha's custom Openbox configuration defined only the desktop
  right-click menu. Window move/resize, click-to-focus and titlebar button
  bindings were missing; starting Xorg/Openbox did not exercise these actions.
- Added titlebar drag, Alt-left drag, edge/corner resize, Alt-right drag,
  focus/raise, window menu, minimize/maximize/close and titlebar double-click.
  Alt+F7/Alt+F8 provide keyboard move/resize. The root menu is preserved.
- XML parsing and the focused binding configuration were checked locally.
  Interactive dragging has not been exercised locally; hosted VM acceptance
  still checks desktop startup, not a real mouse drag.
- Existing home directories retain their user configuration. The fix is in the
  packaged skeleton for new installations/accounts; an existing session can
  restore Debian's default rc.xml from /etc/xdg/openbox/rc.xml and reconfigure
  Openbox to recover working window controls immediately.

## 2026-10-23: first replaceable alpha release

- Push run 40001104011 and PR run 40001110594 completed successfully, including
  artifact finalization and validated ISO upload. The tag-only release job was
  skipped on those branch/PR events.
- Successful pushes to feat/blue-mess-edition now publish v0.1.0-alpha.1 as the
  first experimental prerelease. Only that named prerelease is replaceable:
  delete its release/tag, upload the new validated artifacts to a draft, then
  publish it as a prerelease. Existing non-prereleases are protected.
- Release notes identify its experimental status, supported hardware scope,
  destructive installation, mutable assets, source commit and validation run.
  Version-tag releases retain their existing no-overwrite policy.
- YAML and release-script Bash syntax were checked. Actual publication must be
  confirmed by the next successful push run and release asset list.

## 2026-10-23: artifact finalization permissions

- The 300 MiB candidate reached artifact finalization, where the host runner
  could not update out/build-metadata.json created by the root build container.
- Validation, checksum verification and diagnostic archive creation now run
  inside the same builder image as root. This also permits reading private
  diagnostic files while packaging, without broadening their permissions.
- The workflow change was checked for YAML and embedded Bash syntax. A fresh
  hosted run must confirm validated artifact upload before delivery is claimed.

## 2026-10-23: desktop acceptance budget changed to 300 MiB

- Run 39978729045 passed USB boot, offline installation, disk-only startup,
  networking/package checks, rootless Xorg/Openbox and three real reboots.
  It failed the original 150 MiB memory budget: 274.18359375, 275.203125 and
  260.01953125 MiB, with zero swap used on every boot.
- The approved desktop idle acceptance budget is now 300 MiB on every boot.
  This is a requirement change, not a reduction in measured memory use. The
  metric, reference VM, 60-second settling period, normal services, three boots
  and zero-swap requirement are unchanged. Historical results remain failed
  under their original 150 MiB requirement.
- The threshold is defined once in vm/benchmark.py and used by measurement,
  reporting and publication validation. Existing boundary tests are updated
  for exactly 300 MiB and one KiB over; documentation reflects the new budget.
- A fresh Actions run is required before a candidate receives validated status.

## 2026-10-23: installer mount correction (not VM-validated)

- Latest PR run 39808322031 successfully booted the live installer, then failed
  mounting /dev/vda2 immediately after successful ext4 formatting. The engine
  log reports a SquashFS superblock error; payload extraction never began.
- The installer now specifies ext4 for the root mount and vfat for the ESP.
  This removes automatic filesystem detection from the format/mount boundary.
  util-linux 2.42.4 can accept udev partition tags without a filesystem type
  instead of probing the newly formatted device; that mechanism is consistent
  with the failure, but the run did not capture the udev database to prove it.
- Only shell syntax and the focused diff were checked for this correction.
  Docker, QEMU and BusyBox are unavailable locally. A real offline VM install
  remains required; desktop and memory acceptance remain unmeasured.

## 2026-10-22

- Repository was empty. Initialized default branch with an explicit unvalidated
  status, then created `feat/blue-mess-edition` for implementation.
- Inspected Sid openrc/openrc-init 0.64.1-2 metadata and Debian packaging.
  Native init is supplied by openrc-init; Debian omits most upstream native
  boot services, requiring explicit integration. BusyBox does not provide ntpd
  in the selected build, so chrony is selected explicitly.
- Implemented separate snapshot-backed target/installer construction, packaged
  configuration, CLI installer, EFI hybrid ISO assembly, Actions validation and
  release gates, and actual QEMU installation/desktop/benchmark tooling.
- Local checks and remote run outcomes are recorded below when executed.
- No ISO, boot, install, or memory result is asserted before actual execution.

## Checks actually run locally

- 21 non-destructive Python tests passed, including installer syntax and
  behavior tests under Debian BusyBox ash 1.38.0.
- Installer ShellCheck 0.11.0 passed. Build scripts passed Bash syntax checks.
- bme-config Debian package assembled successfully with dpkg-deb.
- Local execution environment lacks a usable /proc and QEMU; no local boot or
  full ISO build result is claimed. Remote Actions is the intended execution path.

## Remote execution

- Draft PR: https://github.com/aksulightning/bluemess/pull/1
- Initial push run: https://github.com/aksulightning/bluemess/actions/runs/39798798781
- Its build job remained queued with no assigned runner and zero executed steps
  at the latest inspection. No ISO, checksum, VM or RAM result exists yet.
- Follow-up checks add hybrid USB boot smoke, original optical offline
  installation, complete installer-log extraction, publication byte identity,
  missing-artifact rejection, and package-maintainer service metadata.
- Local full builds cannot substitute: Docker and QEMU are unavailable and
  unshare fails because /proc/self/uid_map is unavailable in this workspace.

## First Actions build failure

- Initial push run completed with failure during candidate construction, exit
  141 after assembling the target root. The build environment, ash tests and
  diagnostic upload passed; ISO and VM steps did not complete.
- Removed early-exiting grep checks from pipefail pipelines (SIGPIPE risk),
  and added an ERR trap with exact build line/command reporting for subsequent
  failures. This correction still requires the next real build to validate it.

- Added ash defaults for both useradd and adduser, with guest assertions, so
  accounts created after installation follow the distribution shell policy.
- Corrected-build run: https://github.com/aksulightning/bluemess/actions/runs/39800208522
  remained queued with zero job steps and no runner at the subsequent inspection.

## First candidate and actual USB boot

- Corrected PR run 39800217819 successfully assembled an 842 MiB EFI/GPT
  hybrid candidate ISO. Its later VM step was cancelled by the next source push.
- Preserved USB serial evidence shows Linux booting native OpenRC 0.64.1 and
  passing root/local-filesystem startup, then failing bme-boot because
  dbus-uuidgen rejects a precreated empty machine-ID file. No login/installation
  or desktop acceptance is claimed for this candidate.
- Fixed boot to remove an empty ID before generating a fresh one. Added the
  mountkernfs compatibility provider and fail-fast boot assertions. Full
  installation and RAM results remain unmeasured until a corrected VM run.

- A later push run (39801581926) failed before construction because Docker Hub
  returned HTTP 500 while reading the Debian base manifest. Added three bounded
  container-build attempts, preserving each attempt's log.
- Native boot now runs the explicitly selected standalone sysusers/tmpfiles
  helpers, including the root-owned X11/ICE socket directories required by
  ordinary-user Xorg. Installer refreshes cached console keyboard settings
  before generating the target initramfs.

## Installation and disk-only boot verified

- Run 39802020950 built the corrected candidate, booted it as USB, and verified
  rejection of its own USB disk. The real CLI installer then completed onto a
  disposable disk with guest networking disabled.
- The installed disk booted without the ISO under native openrc-init. All
  expected OpenRC service state markers, serial ash/sudo login, exact fresh-home layout,
  UUID mounts, DHCP/DNS, persistent APT policy, actual package install/removal
  and an init-preserving upgrade simulation passed.
- Desktop validation stopped at the tty1 login assertion, before Xorg started;
  no desktop or memory result was measured. Adding native utmp initialization
  and direct session/process diagnostics instead of relying solely on who.
- Removing GRUB's unneeded HFS+/APM hybrid layout preserves EFI/GPT boot while
  avoiding extra filesystem probes. Earlier USB media write-error attribution
  to HFS+ is an inference; the rebuilt USB path must be tested again.

## Actual daemon/process verification

- Run 39804306807 repeated USB boot, offline installation and disk-only boot
  successfully with the simplified EFI/GPT layout. Real tty1 password login
  produced the expected tester-owned BusyBox ash process.
- The stronger logind assertion failed: process diagnostics showed dbus-daemon,
  elogind, chronyd and udevd absent despite their OpenRC state markers reporting
  started. The earlier state-only checks do not establish those daemons worked.
- Added actual executable/process and single-supervisor assertions plus a system
  D-Bus method call, and retained PAM/boot/system log diagnostics. Investigating
  the startup-state mismatch before any desktop or memory acceptance claim.

- Root cause confirmed in Debian's patched openrc-run: inline LSB headers route
  native services through a compatibility branch that skips their default
  daemon start functions. Moved those headers to insserv override files; native
  scripts now classify correctly. The build checks the actual Debian parser,
  Debian helper checksums, active elogind PAM configuration, and clean volatile
  directories before creating either root filesystem.

- Run 39806982630 built both images with correct native daemon dispatch, then
  exposed the Debian elogind executable at /usr/libexec/elogind (a file, not
  a directory). The incorrect command prevented gettys from starting. Corrected
  the path from the selected package contents and added build assertions for
  every declared native-service command in both roots. No desktop or RAM result
  is claimed for this failed candidate.

### First expanded desktop VM run

- Run 40022621472 built the ISO, completed the offline install and booted the
  installed system. Xorg, Openbox, the panel, power manager, lxpolkit, UPower and
  polkitd were present; the screenshot showed the configured bottom panel.
- Verification stopped waiting for xterm after the initial keyboard shortcut.
  Added a window-manager readiness check and bounded shortcut delivery retries,
  plus persistent desktop-session output and Xorg-log failure diagnostics.
  Desktop interaction, toolchain, auto-start and memory acceptance still need
  the corrected run; no new validated release is claimed.

- Login ordering review moved the guarded startup hook to the end of the user
  profile. Enabling auto-start appends the marked block once for older users;
  this preserves their settings and loads PATH/XDG configuration before X.

- Run 40024901777 passed panel/power-manager/UPower checks, disabled idle display
  blanking and terminal shortcut activation. The new mouse probe failed without
  moving the window. It mixed an Xlib pointer warp with emulated PS/2 events;
  the corrected probe uses XTEST for the entire pointer gesture on the real
  Xorg desktop, preserving active Openbox config and geometry on failure. It
  does not move windows through a window-manager API. Keyboard resize remains
  real QMP input. Subsequent logout/toolchain/auto-start/RAM checks are pending.

- Run 40026201436 confirmed real titlebar dragging: the xterm moved from
  (270, 219) to (318, 243). The keyboard resize probe sent only one arrow;
  upstream Openbox resize_with_keys uses that first arrow to select an edge,
  so the probe now sends a second arrow before confirming the changed width.


## 2026-11-11: script functionality and tuigreet-bme

Added desktop tools, NetworkManager ownership, dark-theme/settings support,
per-user Flatpak setup and the local tuigreet-bme source build/backport.
The Sid snapshot is unchanged. The new package and PTY regression checks are
part of image construction and a dedicated Actions workflow.

Validation: local build/check.sh passed: 83 tests under BusyBox ash, shell
syntax, ShellCheck 0.11 and XML checks. bme-config binary packaging and the
patched tuigreet Debian source-package build also passed. The actual Rust
binary and PTY checks run in the dedicated Actions workflow. APT resolved
the complete target manifest from the signed snapshot with the init exclusions
enabled (1103 packages); no systemd manager was selected.
ISO installation, physical NVIDIA behavior, suspend and the expanded desktop's
RAM budget remain unverified until the relevant real runs pass. No hardware or
ISO success is claimed by the source change.

First remote build (Actions 43007306598): Rust compilation and all five PTY
startup/UI/keyboard tests passed. Artifact publication failed because the host
runner could not write SHA256SUMS in the root-owned container output directory.
Checksum generation now runs inside the builder. The follow-up also exercises
session IPC and exit cleanup and preserves complete source/debug artifacts.

Final package validation: [Actions run 43009273334](https://github.com/aksulightning/bluemess/actions/runs/43009273334)
passed for package source commit 9c5f3da5e67e10da916bc32a83c92ed781834cbb.
The build produced tuigreet-bme 0.9.1-6+bme1 (amd64), the debug package and
corresponding Debian source/build records. All five PTY trials (cursor reply
delays 0, 0.1, 0.3, 0.5 and 1 second) passed UI rendering, keyboard/session IPC,
clean exit and terminal-mode restoration. Artifact upload succeeded.

The final Flatpak Downloads permissions and ash power aliases were checked
locally with the full 83-test build/check.sh suite, ShellCheck, shell/XML checks
and a fresh bme-config package build. The package source tested above is unchanged.

Remaining acceptance work: boot/install the expanded ISO, test NetworkManager
and applications on the installed target, rerun the existing memory benchmark,
and verify cold boots and login/logout on physical NVIDIA hardware. The ISO
build workflow remains explicitly UNTESTED; package checks do not change that.
