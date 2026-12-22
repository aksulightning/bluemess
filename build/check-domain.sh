#!/bin/bash
# Optional package smoke test, inside the documented disposable builder only.
# Disposable identity services only. Never use a production domain or host disks.
set -euo pipefail
cd "$(dirname "$0")/.."
source build/inputs.env
[[ $(id -u) == 0 && -f /.dockerenv ]] || {
    echo 'Use the privileged disposable bme-builder container from docs/active-directory.md.' >&2
    exit 1
}
scratch=$(mktemp -d)
trap 'rm -rf --one-file-system "$scratch"' EXIT
root="$scratch/root"
payload=packages/bme-config/root
optional=$(python3 -B -c 'import sys; sys.path.insert(0,sys.argv[1]); import host; print(",".join(host.PACKAGES))' \
    "$payload/usr/lib/blue-mess/domain")
mirror="https://snapshot.debian.org/archive/debian/$DEBIAN_SNAPSHOT/"
mmdebstrap --mode=root --variant=minbase --architectures="$ARCH" \
    --include="openrc,openrc-init,busybox,procps,elogind,libpam-elogind,libpam-runtime,sudo,python3,login,pamtester,iproute2,$optional" \
    --aptopt='APT::Install-Recommends "false"' \
    --aptopt='APT::Install-Suggests "false"' \
    --setup-hook='mkdir -p "$1/etc/apt/preferences.d"; printf "Package: systemd systemd-sysv sysvinit-core busybox-init dbus-user-session libpam-systemd\nPin: version *\nPin-Priority: -1\n" > "$1/etc/apt/preferences.d/bme-init"' \
    sid "$root" "deb [check-valid-until=no] $mirror sid main"
mkdir -p "$root"/{etc/{insserv/overrides,sssd,blue-mess},usr/lib/blue-mess,usr/share/blue-mess/vendor-init,var/lib/blue-mess/domain}
chmod 700 "$root/var/lib/blue-mess/domain"
cp -a "$payload/usr/lib/blue-mess/domain" "$root/usr/lib/blue-mess/"
cp -a "$payload/usr/share/blue-mess/domain" "$root/usr/share/blue-mess/"
install -m 755 "$payload/usr/bin/bluemess-domain" "$root/usr/bin/"
ln -s busybox "$root/usr/bin/ash"
chroot "$root" /usr/bin/bluemess-domain --version
chroot "$root" /usr/bin/python3 -I -B -S - <<'PY'
import os
import sys
sys.path.insert(0, "/usr/lib/blue-mess/domain")
import main as ad
from main import host, p

os.umask(0o077)
assert all(host.installed(pkg) for pkg in (*host.PACKAGES, "openrc-init", "elogind", "libpam-elogind"))
assert not any(host.installed(pkg) for pkg in host.FORBIDDEN)
params = dict(domain="ad.example.test", server="", machine="STATION", short=False,
              login_dn="", owned={}, groups={}, phase="preparing")
p.update_pam(False, params)
vendor = p.read(p.INIT)
ad.supervise(params)
assert not host.output("/usr/lib/rc/bin/lsb2rcconf", "/" + p.INIT)
assert host.ok("/usr/lib/rc/bin/lsb2rcconf", "/" + p.INIT)
for short in (False, True):
    params["short"] = short
    ad.put(params, p.SSSD, p.sssd(params))
    assert host.ok("sssctl", "config-check", display=True)
ad.put(params, p.PAM, p.pam_profile(params["domain"]))
p.update_pam(True, params)
p.update_pam(False, params)
ad.sudo_change(params, {"linuxadmins@ad.example.test": 210001})
ad.sudo_change(params, {})
for name in (p.INIT, p.LSB, p.SSSD, p.PAM):
    ad.put(params, name, None)
assert ad.diversion(False)
assert p.read(p.INIT) == vendor
p.path(p.STATE).unlink()
print("Disposable domain package checks passed.")
PY

# Separate server packages and root. Provision only inside a fresh network
# namespace, after all downloads, with a private PID tree and hostname.
dc="$scratch/dc"
mmdebstrap --mode=root --variant=minbase --architectures="$ARCH" \
    --include=samba-ad-dc,samba-ad-provision,samba-common-bin \
    --aptopt='APT::Install-Recommends "false"' \
    --aptopt='APT::Install-Suggests "false"' \
    sid "$dc" "deb [check-valid-until=no] $mirror sid main"
# Mirror configure-root's clean target runlevels. Debian's SSSD postinst
# may register its vendor script when preinstalled into a test root.
find "$root/etc/runlevels" -mindepth 2 -maxdepth 2 -type l -name sssd -delete
cp -a "$payload/usr/share/blue-mess/skel/." "$root/etc/skel/"
unshare --net --uts --pid --mount --fork --mount-proc --kill-child \
    python3 -B build/domain-lab.py "$scratch"
