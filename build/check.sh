#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - <<'CHECK'
import pathlib, subprocess
for directory in ('build', 'packages', 'config'):
    for script in pathlib.Path(directory).rglob('*.sh'):
        subprocess.run(['bash', '-n', str(script)], check=True)
CHECK
busybox ash -n installer/bme-install
busybox ash -n installer/lib/install.sh
BME_TEST_SHELL='busybox ash' python3 -m unittest discover -s tests -v
# POSIX shell dialect checks, with only sourced-file discovery disabled.
shellcheck -s ash -e SC1091 installer/bme-install installer/lib/install.sh

busybox ash -n packages/bme-config/root/usr/bin/bluemess-domain
busybox ash -n packages/bme-config/root/usr/share/blue-mess/domain/sssd
shellcheck -s ash packages/bme-config/root/usr/bin/bluemess-domain

# The desktop entry points are shipped without a .sh extension.
for script in \
    packages/bme-config/root/usr/bin/bluemess-autostart \
    packages/bme-config/root/usr/share/blue-mess/init.d/bme-autostart \
    packages/bme-config/root/usr/bin/bluemess-install-flatpaks \
    packages/bme-config/root/usr/share/blue-mess/init.d/network-manager \
    packages/bme-config/root/usr/share/blue-mess/init.d/bme-network \
    packages/bme-config/root/usr/bin/bluemess-desktop \
    packages/bme-config/root/usr/bin/bluemess-prepare-gpu-install \
    packages/bme-config/root/usr/bin/bluemess-audio \
    packages/bme-config/root/usr/bin/bluemess-session-check \
    packages/bme-config/root/usr/bin/bluemess-start-audio \
    packages/bme-config/root/usr/bin/bluemess-fix-audio \
    packages/bme-config/root/usr/bin/bluemess-audio-panel \
    packages/bme-config/root/usr/lib/blue-mess/desktop-session \
    packages/bme-config/root/usr/lib/blue-mess/greetd-ready \
    packages/bme-config/root/usr/lib/blue-mess/greeter-common \
    packages/bme-config/root/usr/lib/blue-mess/sddm-check \
    packages/bme-config/root/usr/bin/bluemess-greeter-switcher \
    packages/bme-config/root/usr/share/blue-mess/init.d/sddm \
    packages/bme-config/root/usr/share/blue-mess/init.d/greetd \
    packages/bme-config/root/usr/share/blue-mess/skel/.profile \
    packages/bme-config/root/usr/share/blue-mess/skel/.xinitrc; do
    busybox ash -n "$script"
done
shellcheck -s ash packages/bme-config/root/usr/bin/bluemess-prepare-gpu-install
shellcheck -s ash packages/bme-config/root/usr/lib/blue-mess/greetd-ready
shellcheck -s ash -e SC1091 packages/bme-config/root/usr/bin/bluemess-greeter-switcher
shellcheck -s ash packages/bme-config/root/usr/lib/blue-mess/sddm-check packages/bme-config/root/usr/lib/blue-mess/greeter-common
python3 - <<'XML'
from pathlib import Path
import xml.etree.ElementTree as ET
for path in Path('packages/bme-config/root/usr/share/blue-mess/skel/.config').rglob('*.xml'):
    ET.parse(path)
XML

shellcheck -s ash packages/bme-config/root/usr/bin/bluemess-install-flatpaks
busybox ash -n packages/bme-config/root/usr/share/initramfs-tools/hooks/blue-mess-amdgpu
shellcheck -s sh -e SC1091 packages/bme-config/root/usr/share/initramfs-tools/hooks/blue-mess-amdgpu
shellcheck -s ash packages/bme-config/root/usr/bin/bluemess-autostart
shellcheck -s sh -e SC2154 packages/bme-config/root/usr/share/blue-mess/init.d/bme-autostart
