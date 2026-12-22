"""Real greeter transitions on the disposable guest created by verify.py."""
import shlex
import time

from verify import (Failure, audio_playback, desktop, desktop_ready, greeter_recovery,
                    phase, record, text_login_recovery, wait_for_greeter, wait_for_service)


def reboot_as_root(guest, password):
    guest.reboot()
    guest.login('tester', password)
    guest.root(password)


def wait_for_sddm_window(guest):
    # A running Qt process can still be loading its theme with a black screen.
    # Wait for its mapped, focused window before sending any login keystrokes.
    environment = guest.run('''set -eu
pid=$(pgrep -u sddm -f '^/usr/bin/sddm-greeter')
printf 'PID=%s\\n' "$pid"
tr '\\000' '\\n' < /proc/"$pid"/environ | grep -E '^(DISPLAY|XAUTHORITY)='
''')
    values = dict(line.split('=', 1) for line in environment.splitlines())
    if set(values) != {'PID', 'DISPLAY', 'XAUTHORITY'} or not values['PID'].isdigit():
        raise Failure('SDDM greeter lacks one PID and its X11 authentication environment')
    pid = values.pop('PID')
    xenv = 'runuser -u sddm -- env ' + ' '.join(shlex.quote(k + '=' + v) for k, v in values.items()) + ' '
    focus = '''import ctypes
x = ctypes.CDLL('libX11.so.6')
x.XOpenDisplay.argtypes = [ctypes.c_char_p]
x.XOpenDisplay.restype = ctypes.c_void_p
x.XGetInputFocus.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int)]
x.XCloseDisplay.argtypes = [ctypes.c_void_p]
display = x.XOpenDisplay(None)
assert display, 'Cannot open the greeter display'
window, revert = ctypes.c_ulong(), ctypes.c_int()
x.XGetInputFocus(display, ctypes.byref(window), ctypes.byref(revert))
x.XCloseDisplay(display)
print(hex(window.value) if window.value > 1 else '')
'''
    return guest.run('set -eu\nn=0\nwhile :; do\n' +
                     'window=$(' + xenv + 'python3 -c ' + shlex.quote(focus) + ')\n' +
                     'if [ -n "$window" ] && ' + xenv + 'xprop -id "$window" _NET_WM_PID | grep -Eq ' +
                     shlex.quote(' = ' + pid + '$') + ' && ' +
                     xenv + 'xwininfo -id "$window" | grep -q "Map State: IsViewable"; then\n' +
                     '    printf "SDDM window ready: %s\\n" "$window"; break\nfi\n' +
                     'n=$((n+1)); test "$n" -le 90; sleep 1\ndone', timeout=120)


def sddm_prompt(guest, output, suffix):
    wait_for_service(guest, 'sddm')
    guest.run('''set -eu
rc-service sddm status
if pgrep -x greetd || rc-service bme-getty.tty1 status; then exit 1; fi
n=0
until pgrep -u sddm -f '^/usr/bin/sddm-greeter' >/dev/null; do
    n=$((n+1)); test "$n" -le 90; sleep 1
done
! pgrep -u tester -x openbox
''', timeout=120)
    record(output, f'sddm-{suffix}-ready.log', wait_for_sddm_window(guest))
    guest.qmp.command('screendump', {'filename': str(output / f'sddm-{suffix}.ppm')})


def sddm_login(guest, password, output, suffix, *, manual=False):
    phase(f'SDDM {suffix}: authenticate through the real graphical password field')
    sddm_prompt(guest, output, suffix + '-login')
    if manual:
        # A local user exercises the packaged two-field theme on a disposable
        # workstation. This is separate from authentication against the AD lab.
        guest.run("""set -eu
pid=$(pgrep -u sddm -f '^/usr/bin/sddm-greeter')
tr '\\000' '\\n' < /proc/"$pid"/cmdline | grep -Eq '^/usr/share/sddm/themes/blue-mess-domain/?$'
""")
        guest.qmp.type('tester\n')
    guest.qmp.chord('ctrl', 'a')
    guest.qmp.chord('backspace')
    guest.qmp.type(password + '\n')
    facts = guest.run('''set -eu
n=0
until pgrep -u tester -x openbox >/dev/null && pgrep -u tester -x xfce4-panel >/dev/null; do
    n=$((n+1)); test "$n" -le 120; sleep 1
done
n=0
until grep -Fxq 'Blue Mess session check passed.' /home/tester/.local/state/blue-mess/desktop.log; do
    n=$((n+1)); test "$n" -le 15; sleep 1
done
grep -Fx 'Service=sddm' /home/tester/.local/state/blue-mess/desktop.log
grep -Fx 'Type=x11' /home/tester/.local/state/blue-mess/desktop.log
for name in openbox xfce4-panel lxpolkit; do
    test "$(pgrep -u tester -x "$name" | wc -l)" -eq 1
done
pgrep -u tester -f '^xfce4-power-manager --no-daemon$'
test "$(stat -Lc '%u:%a' /run/user/$(id -u tester))" = "$(id -u tester):700"
cat /home/tester/.local/state/blue-mess/desktop.log
ps -eo pid,ppid,user,tty,args
''', timeout=180)
    record(output, f'sddm-{suffix}-session.log', facts)
    # SDDM creates a private /tmp/xauth_* file rather than ~/.Xauthority.
    environment = guest.run('''set -eu
pid=$(pgrep -u tester -x openbox)
tr '\\000' '\\n' < /proc/"$pid"/environ | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS|XDG_RUNTIME_DIR)='
''')
    values = dict(line.split('=', 1) for line in environment.splitlines())
    if set(values) != {'DISPLAY', 'XAUTHORITY', 'DBUS_SESSION_BUS_ADDRESS', 'XDG_RUNTIME_DIR'}:
        raise Failure('SDDM desktop lacks display authentication or session environment')
    user = 'runuser -u tester -- env ' + ' '.join(shlex.quote(k + '=' + v) for k, v in values.items()) + ' '
    desktop_ready(guest, output, 'sddm-' + suffix, sddm_user=user)
    return user, audio_playback(guest, output, 'sddm-' + suffix)


def logout_sddm(guest, user, output, suffix):
    guest.run(user + 'openbox --exit')
    guest.run('''set -eu
n=0
while pgrep -u tester -x 'openbox|xfce4-panel|lxpolkit|pipewire|pipewire-pulse|wireplumber' >/dev/null; do
    n=$((n+1)); test "$n" -le 60; sleep 1
done
''', timeout=90)
    sddm_prompt(guest, output, suffix + '-logout')


def verify_choices(guest, password, output, result, *, with_tuigreet=False):
    import autostart
    phase('Check the default SDDM login and rejection of an incorrect password')
    sddm_prompt(guest, output, 'first-boot')
    guest.qmp.type('incorrect\n')
    # PAM's rejection and the greeter's field reset are asynchronous. A fixed
    # four-second pause raced them on TCG and cleared part of the next password.
    guest.run('''set -eu
n=0
until grep -Fq 'pam_unix(sddm:auth): authentication failure' /var/log/messages; do
    n=$((n+1)); test "$n" -le 60; sleep 1
done
n=0
while pgrep -f '^/usr/lib/[^ ]*/sddm/sddm-helper .*--user tester( |$)' >/dev/null; do
    n=$((n+1)); test "$n" -le 60; sleep 1
done
! pgrep -u tester -x openbox
''', timeout=150)
    time.sleep(3)
    sddm_login(guest, password, output, 'first')
    result['checks'].append('Fresh SDDM rejects an incorrect password and starts a working desktop with audio after authentication')
    autostart.prepare(guest, output)
    phase('Select the agetty recovery path without disrupting the SDDM session')
    record(output, 'switch-active-desktop.log', guest.run('''set -eu
pid=$(pgrep -u tester -x openbox)
bluemess-greeter-switcher agetty
dpkg-reconfigure -f noninteractive bme-config
test "$(cat /etc/blue-mess/greeter)" = agetty
test "$(pgrep -u tester -x openbox)" = "$pid"
rc-service sddm status
test ! -L /etc/runlevels/default/greetd
test ! -L /etc/runlevels/default/sddm
test "$(readlink /etc/runlevels/default/bme-getty.tty1)" = /etc/init.d/bme-getty.tty1
runuser -u tester -- bluemess-desktop auto-start true
''', timeout=180))
    reboot_as_root(guest, password)
    wait_for_service(guest, 'bme-getty.tty1')
    autostart.check_boot(guest, output, 1)
    text_login_recovery(guest, output)
    desktop(guest, password, output, 'agetty-recovery', auto_start=True)
    autostart.check_desktop(guest, output, 1, 'agetty')
    result['checks'].append('Switching to agetty preserves the running session and survives package reconfiguration and reboot. Text login, crash recovery and desktop auto-start work.')
    record(output, 'switch-back-to-sddm.log', guest.run('''set -eu
pid=$(pgrep -u tester -x openbox)
runuser -u tester -- bluemess-desktop auto-start false
bluemess-greeter-switcher sddm
dpkg-reconfigure -f noninteractive bme-config
test "$(cat /etc/blue-mess/greeter)" = sddm
test "$(pgrep -u tester -x openbox)" = "$pid"
rc-service bme-getty.tty1 status
test ! -L /etc/runlevels/default/greetd
test ! -L /etc/runlevels/default/bme-getty.tty1
test "$(readlink /etc/runlevels/default/sddm)" = /etc/init.d/sddm
''', timeout=180))
    reboot_as_root(guest, password)
    autostart.check_boot(guest, output, 2)
    for suffix in ('return', 'repeat'):
        user, _ = sddm_login(guest, password, output, suffix)
        autostart.check_desktop(guest, output, 2, suffix)
        logout_sddm(guest, user, output, suffix)
    result['checks'].append('SDDM survives reconfiguration and reboot. Two graphical sign-ins and logouts preserve session and audio behavior without duplicate processes.')
    result['checks'].append('Root and user startup commands run once per boot, including after a service restart and repeated desktop login.')

    # Exercise manual entry without enrolling the guest or adding a test account.
    phase('Check the Blue Mess manual username form with a local account')
    guest.run(r'''set -eu
file=/etc/sddm.conf.d/95-blue-mess-domain.conf
test ! -e "$file"
printf '[Theme]\nCurrent=blue-mess-domain\n' > "$file"
''')
    reboot_as_root(guest, password)
    user, _ = sddm_login(guest, password, output, 'manual', manual=True)
    autostart.check_boot(guest, output, 3)
    autostart.check_desktop(guest, output, 3, 'manual')
    logout_sddm(guest, user, output, 'manual')
    guest.run('rm /etc/sddm.conf.d/95-blue-mess-domain.conf')
    result['checks'].append('The domain sign-in form accepts a typed local username and password on a standalone VM')

    if with_tuigreet:
        verify_tuigreet(guest, password, output, result)
    guest.poweroff()


def verify_tuigreet(guest, password, output, result):
    phase('Run the explicitly requested Debian tuigreet checks')
    guest.run('bluemess-greeter-switcher tuigreet')
    reboot_as_root(guest, password)
    wait_for_greeter(guest, 'Username')
    guest.run('set -eu; rc-service greetd status; test ! -L /etc/runlevels/default/sddm; test ! -L /etc/runlevels/default/bme-getty.tty1')
    greeter_recovery(guest, output)
    desktop(guest, password, output, 'optional-tuigreet', greeter='tuigreet')
    result['checks'].append('Optional tuigreet passes startup, crash recovery and desktop authentication')
