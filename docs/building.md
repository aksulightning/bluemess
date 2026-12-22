# Building and provenance

The active delivery path is `.github/workflows/build-iso.yml` (untested), on
GitHub-hosted `ubuntu-24.04`. The verified workflow is archived unchanged at
`.github/oldworkflows/iso.yml` and is no longer run by GitHub Actions.
The active workflow builds both roots inside `build/Dockerfile`, captures the
container image identity and complete build-tool package versions, then uses
mmdebstrap minbase (essential packages and APT, without an init metapackage).
Target packages come only from signed Debian Sid snapshot repositories. Each
root explicitly selects openrc-init and openrc, preserves init-system-helpers,
and pins competing init providers out. No repository trust bypass is used.
`check-valid-until=no` is necessary for archived snapshot metadata; signature
verification remains enabled. The build host's initial Debian container is
separate from both delivered roots; its packages never become payload files.

`manifests/target.txt` and `manifests/installer.txt` list selected packages.
Debian dependencies are resolved from the same snapshot, and the resulting
complete package/version/architecture manifests accompany every image. The
build records source commit, snapshot, repository source, tool versions, image
identity and build time. This provides provenance, not a claim of bit-identical
reproducibility. To refresh inputs, update `build/inputs.env` and deliberately refresh the official
Debian base-image digest in `build/Dockerfile` when needed, inspect the package
resolution and integration changes, and pass the complete VM/benchmark suite.

## Separate ISO-only workflow (unverified)

The additional `.github/workflows/greeter-validation.yml` runs static checks
and the focused login-manager matrix for relevant pull requests. It does not
publish an ISO or replace the archived full release/RAM validation workflow.
`.github/workflows/snapshot-validation.yml` separately runs the complete offline
installation, desktop and three-boot memory suite for pull requests that change
build inputs, manifests, installer, packages, configuration, VM verification
or tests. It preserves diagnostics and does not
publish a release. Both workflows also support manual dispatch.
The standalone Debian tuigreet package workflow is disabled and archived at
`.github/oldworkflows/package-validation.yml`. Its definition and
`build/check-tuigreet-pty.py` remain available for manual investigation; the
known binary startup failure is recorded in `docs/status.md`. Both standard
jobs build without greetd or tuigreet. The snapshot job measures SDDM
desktops across three reboots. The focused job checks SDDM, the agetty
fallback, package reconfiguration, repeated sign-ins and local login using
the manual account form. A manual run can also request the
[optional tuigreet build and login test](tuigreet.md).
To run that matrix locally after building the candidate, use:

```sh
docker run --rm --privileged -v "$PWD:/src" bme-builder -c 'python3 vm/verify.py --greeters-only --iso out/blue-mess-edition-0.1.0-dev-amd64.iso --output out/greeter-verification'
```

The verifier still creates its own disposable disk and performs the offline
installation. Results are saved as `greeter-results.json`, with screenshots,
serial logs and captured playback. Passing this focused matrix does not
establish the full three-boot memory gate or make an ISO a validated release.

`.github/workflows/build-iso.yml` assembles an ISO using the same pinned
builder image and `build/build.sh` as the archived verified workflow. It deliberately
does **not** call static checks, VM tests, or `build/validate-results.py`.
It runs independently on pushes to main and feat/fix branches; manual
dispatch is available after the workflow is on the default branch.

On successful assembly and checksum verification it uploads an Actions artifact
whose name ends in `-UNTESTED`, with the ISO, checksum and build metadata.
On a push or manual dispatch on `main`, a separate job checks the downloaded
artifact's checksum and replaces the development-only `untested-refreshing`
prerelease and tag with the new build. Publishing is serialized, and an older
commit is skipped if `main` has moved on. The replacement uploads as a draft
before publication; a failed replacement can leave the rolling download absent
or in draft until the release job is rerun. Existing commit-tagged releases
are retained. The build metadata keeps `validated=false`. Build diagnostics
are saved if assembly fails.

For a local build on a disposable Linux development machine with Docker:

```sh
source build/inputs.env
docker build --build-arg DEBIAN_SNAPSHOT="$DEBIAN_SNAPSHOT" -t bme-builder -f build/Dockerfile .
docker run --rm -v "$PWD:/src" bme-builder build/check.sh
docker run --rm --privileged -e VERSION=0.1.0-dev -e SOURCE_COMMIT="$(git rev-parse HEAD)" -v "$PWD:/src" bme-builder build/build.sh
docker run --rm --privileged -v "$PWD:/src" bme-builder -c 'python3 vm/verify.py --iso out/blue-mess-edition-0.1.0-dev-amd64.iso --output out/verification'
python3 build/validate-results.py out
```

The privileged build container requires real chroot and mount support. It never
accepts a host block device. VM tests create their own disposable image. Never
pass host devices to this container. `work/` holds roots and temporary images;
`out/` holds artifacts and logs. Delete `work/` before a new build: roots are
intentionally not reused. Neither directory is committed.

ISO assembly uses Debian live-boot, an xz squashfs installer root, and a separate
zstd tar payload. Debian grub-mkrescue creates the EFI El Torito/hybrid image;
its actual layout report is retained. It contains all target packages,
initramfs tools and GRUB modules needed to install without a connection.
After final initramfs generation, `build/check-hardware-image.py` extracts each
image and verifies its AMDGPU module and kernel-declared Stoney firmware.
`out/hardware-installer.json` and `out/hardware-target.json` accompany the build.
The existing USB and optical boot tests are retained. After installation the
verifier replaces OVMF variables with a pristine template, removes installer
media, then proves disk-only EFI fallback boot. Subsequent benchmark reboots
retain the new variable store. Publication validation requires both hardware
content reports and the fresh-variable/fallback-boot evidence. These checks do
not replace the [physical HP acceptance record](hardware/hp-chromebook-11a-g8-ee.md).

In the archived workflow, after full verification the release job downloads the validated artifact,
checks its ISO checksum, and publishes those bytes. A push to
`feat/blue-mess-edition` uses the `<commit-sha>-iso-tested` prerelease tag.
A push of an existing `v*` tag publishes under that version tag. Published
assets from tested releases stay attached to their original releases; the
untested rolling release is replaced as described above. Both workflows grant
`contents: write` only to their release jobs. Official actions are pinned
to full commit SHAs resolved from their upstream tag refs at implementation time.
