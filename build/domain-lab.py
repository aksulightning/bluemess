"""Live AD smoke test in two disposable chroots. Called only by check-domain.sh."""
import os
import re
from pathlib import Path
import secrets
import signal
import socket
import string
import subprocess
import sys
import time

# These scripts run in the respective disposable root. No credential in argv.
PROVISION = """
import sys
from samba.auth import system_session
from samba.param import LoadParm
from samba.samdb import SamDB

lp = LoadParm()
lp.load_default()
db = SamDB(url=lp.samdb_url(), session_info=system_session(), lp=lp)
admin, user = sys.stdin.read().splitlines()
db.setpassword('(sAMAccountName=Administrator)', admin)
db.newuser('testuser', user)
db.newgroup('LinuxAdmins')
db.add_remove_group_members('LinuxAdmins', ['testuser'])
"""

CLIENT = """
import os
import pwd
import subprocess
import sys

sys.path.insert(0, '/usr/lib/blue-mess/domain')
import main as ad
from main import host, p

os.umask(0o077)
domain = 'ad.example.test'
user = 'testuser@' + domain
daemon = None

def launch():
    global daemon
    print('STEP daemon', flush=True)
    daemon = subprocess.Popen(['/usr/sbin/sssd', '-i', '--logger=files'],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)

def interactive_adcli(*args, **kwargs):
    print('STEP adcli', flush=True)
    remote(*args, **kwargs)
    print('STEP returned', flush=True)


remote = host.remote
host.remote = interactive_adcli

# The two chroots share the same kernel clock. No PID 1 service manager
# runs in this namespace. Real adcli, SSSD, NSS and PAM run unmodified.
host.workstation = lambda: 'STATION'
host.synced = lambda: True
ad.start = launch
try:
    print('STEP discovery', flush=True)
    host.discover(domain)
    print('STEP preflight', flush=True)
    ad.check_fresh(False)
    print('STEP enrollment', flush=True)
    ad.dispatch(ad.parse(['join', domain, '--test-user', 'testuser']))
    state = ad.load(p.STATE)
    assert daemon.poll() is None
    print('STEP identity', flush=True)
    assert host.ok('id', user)
    assert p.resolve_user(state, user) == (state['uid'], True)
    print('STEP authentication', flush=True)
    subprocess.run(['pamtester', 'login', user, 'authenticate', 'acct_mgmt',
                    'open_session', 'close_session'], check=True, timeout=60)
    print('STEP skeleton', flush=True)
    home = p.path('home/' + str(state['uid']) + '@' + domain)
    assert home.stat().st_uid == state['uid'] and not home.stat().st_mode & 0o077
    assert (home / '.profile').stat().st_uid == state['uid']
    assert (home / '.config/openbox/rc.xml').exists()
    print('STEP authorization', flush=True)
    group, gid = p.resolve_group('LinuxAdmins', state)
    entry = pwd.getpwnam(user)
    groups = os.getgrouplist(user, entry.pw_gid)
    assert gid in groups
    print('STEP baseline', flush=True)
    policy_query = ['sudo', '-n', '-l', '-U', user, '/usr/bin/id', '-u']
    assert not host.ok(*policy_query)
    print('STEP grant', flush=True)
    ad.sudo_change(state, {group: gid})
    print('STEP permission', flush=True)
    assert host.ok(*policy_query)
    print('STEP privileged', flush=True)
    # Execute only a UID check. Initialize the exact domain user's group set
    # and test real password-required sudo, independent of the root lookup.
    identity = dict(user=entry.pw_uid, group=entry.pw_gid, extra_groups=groups,
                    env={'PATH': host.PATH, 'HOME': entry.pw_dir, 'LC_ALL': 'C'},
                    cwd=entry.pw_dir, stdout=subprocess.PIPE, timeout=30)
    assert subprocess.run(['sudo', '-kn', '/usr/bin/id', '-u'], **identity).returncode != 0
    check = subprocess.run(['sudo', '-kS', '-p', 'Password:', '/usr/bin/id', '-u'], **identity)
    assert check.returncode == 0 and check.stdout.strip() == b'0'
    print('STEP revocation', flush=True)
    ad.sudo_change(state, {})
    assert not host.ok(*policy_query)
finally:
    if daemon is not None and daemon.poll() is None:
        daemon.terminate()
        daemon.wait(timeout=30)
print('STEP removal', flush=True)
ad.dispatch(ad.parse(['leave']))
assert not p.path(p.KEY).exists() and not p.path(p.SSSD).exists()
assert not p.path(p.PAM).exists() and not p.path(p.SUDO).exists()
assert (home / '.profile').exists()
print('STEP done', flush=True)
"""


def secret():
    alphabet = string.ascii_letters + string.digits + ".!_"
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(32))
        if all(any(c in group for c in value) for group in
               (string.ascii_uppercase, string.ascii_lowercase, string.digits)):
            return value


def quiet(*args, data=b""):
    result = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=120)
    if result.returncode:
        for category in ("Operation not permitted", "No such file or directory", "Permission denied",
                         "NT_STATUS_ACCESS_DENIED", "Failed to set NT ACL", "No module named",
                         "AttributeError", "no such option", "already exists", "unable to resolve",
                         "TypeError", "ImportError", "LDAP error", "unsupported"):
            if category in result.stdout.decode(errors="ignore"):
                print("Setup failure category —", category, flush=True)
        raise RuntimeError


def exercise(root, admin, user):
    import pexpect
    child = pexpect.spawn("chroot", [str(root), "/usr/bin/python3", "-I", "-B", "-S", "-c", CLIENT],
                          echo=False, encoding="utf-8", timeout=90)
    step = "startup"
    prompts = 0
    try:
        # Never print an exception containing a terminal buffer. Only fixed
        # milestones and known failure categories may appear in CI.
        steps = ("discovery", "preflight", "enrollment", "adcli", "returned", "daemon", "identity", "authentication", "skeleton",
                 "authorization", "baseline", "grant", "permission", "privileged", "revocation",
                 "removal", "done")
        while True:
            event = child.expect([r"STEP ([a-z]+)", r"\[y/N\]", r"(?i)\bpassword[^\r\n:]*:",
                                  pexpect.EOF, pexpect.TIMEOUT])
            if event == 0:
                step = child.match.group(1)
                if step not in steps:
                    raise RuntimeError
                print("Isolated Samba test —", step, flush=True)
            elif event == 1 and step in ("enrollment", "removal"):
                print("Confirming the lab machine action.", flush=True)
                child.sendline("yes")
            elif event == 2 and step in ("adcli", "authentication", "privileged") and prompts < 4:
                print("Responding to a credential prompt in the isolated lab.", flush=True)
                child.sendline(admin if step == "adcli" else user)
                prompts += 1
            elif event == 3:
                break
            else:
                print("Unexpected terminal event", event, flush=True)
                if event == 4:
                    for hint in ("Password", "LDAP", "Kerberos", "Confirm", "Joining", "Authentication", "adcli:"):
                        if hint in child.before:
                            print("Last terminal category", hint, flush=True)
                raise RuntimeError
        child.close()
        if child.exitstatus != 0 or step != "done" or prompts != 4:
            # Expose source line numbers, never arbitrary traceback text.
            traceback_text = re.sub(r"\x1b\[[0-9;]*m", "", child.before)
            for source, line in re.findall(r'File "(?:/usr/lib/blue-mess/domain/)?(main.py|host.py|policy.py|<string>)", line ([0-9]+)', traceback_text):
                print("Client check location", source, line, flush=True)
            for marker in ("Refusing to take ownership", "provider, cache, service or diversion",
                           "Require a local Debian PAM", "Check libpam-elogind", "Require files first",
                           "Duplicate NSS", "Unknown option", "Invalid argument", "already exists",
                           "Unsafe file", "Invalid command", "administrator", "not synchronized",
                           "No credentials", "Unrecognized, modified", "Operation not permitted",
                           "unable to allocate", "not in the sudoers", "not allowed", "authentication failures",
                           "sudo: account", "unable to open", "PAM account", "unknown user",
                           "Unsafe or empty", "AD operation failed", "Invalid configuration",
                           "DNS discovery failed", "Offline or no usable controller", "Access denied",
                           "adcli: couldn't", "Machine authentication failed", "Machine principal is missing",
                           "Cannot resolve", "PAM declined", "Authentication failure", "Permission denied",
                           "Cannot verify a unique domain group", "No such file or directory",
                           "Invalid sudo configuration", "Unsafe parent directory", "Invalid SSSD configuration",
                           "SSSD is still running", "No module named", "Connection refused", "AssertionError"):
                if marker in child.before:
                    print("Failure category —", marker, flush=True)
            raise RuntimeError
    finally:
        if child.isalive():
            child.close(force=True)


def lab():
    # A plain invocation from a checkout must never configure host interfaces.
    if (os.getpid() != 1 or os.getuid() != 0 or not Path("/.dockerenv").exists()
            or {name for _, name in socket.if_nameindex()} != {"lo"}):
        raise SystemExit("Require the isolated PID, mount, UTS and network namespaces in check-domain.sh.")
    scratch = Path(sys.argv[1]).resolve(strict=True)
    if scratch.parent != Path("/tmp") or not scratch.name.startswith("tmp."):
        raise SystemExit("Expected a fresh builder temporary directory.")
    dc, root = scratch / "dc", scratch / "root"
    print("Preparing network-isolated test roots.", flush=True)
    for folder in (dc, root):
        if folder.is_symlink() or not (folder / "etc/debian_version").is_file():
            raise SystemExit("Missing disposable test root.")
        quiet("mount", "-t", "proc", "proc", str(folder / "proc"))
        (folder / "etc/resolv.conf").unlink(missing_ok=True)
        (folder / "etc/resolv.conf").write_text("nameserver 192.0.2.10\nsearch ad.example.test\n")
        (folder / "etc/hosts").write_text("127.0.0.1 localhost\n192.0.2.10 dc1.ad.example.test dc1\n"
                                          "192.0.2.20 station.ad.example.test station\n")
    (root / "dev/pts").mkdir(exist_ok=True)
    quiet("mount", "--bind", "/dev/pts", str(root / "dev/pts"))
    socket.sethostname(b"station")
    for args in ("link set lo up", "link add lab0 type veth peer name lab1",
                 "addr add 192.0.2.10/24 dev lab0", "link set lab0 up", "link set lab1 up"):
        quiet("chroot", root, "ip", *args.split())
    print("Provisioning the disposable Samba DC.", flush=True)
    (dc / "etc/samba/smb.conf").unlink(missing_ok=True)
    quiet("chroot", dc, "samba-tool", "domain", "provision", "--realm=AD.EXAMPLE.TEST",
          "--domain=EXAMPLE", "--server-role=dc", "--dns-backend=SAMBA_INTERNAL",
          "--host-name=dc1", "--host-ip=192.0.2.10")
    admin, user = secret(), secret()
    quiet("chroot", dc, "python3", "-I", "-c", PROVISION, data=f"{admin}\n{user}\n".encode())
    print("Starting the disposable controller.", flush=True)
    server = subprocess.Popen(["chroot", dc, "/usr/sbin/samba", "-i"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(45):
            if server.poll() is not None:
                raise RuntimeError
            result = subprocess.run(["chroot", root, "dig", "-r", "+short", "+tries=1", "+timeout=1",
                                     "SRV", "_ldap._tcp.dc._msdcs.ad.example.test."],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4)
            if b"dc1.ad.example.test." in result.stdout.lower():
                try:
                    for port in (88, 389):
                        socket.create_connection(("192.0.2.10", port), timeout=1).close()
                    break
                except OSError:
                    pass
            time.sleep(1)
        else:
            raise RuntimeError
        exercise(root, admin, user)
    finally:
        server.send_signal(signal.SIGTERM)
        server.wait(timeout=30)


if __name__ == "__main__":
    try:
        lab()
    except Exception as error:
        print("Isolated check exception type", type(error).__name__, flush=True)
        raise SystemExit("Isolated Samba test failed. Terminal output suppressed.") from None
