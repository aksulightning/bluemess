"""Bounded host commands, AD discovery and optional packages for bluemess-domain."""
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

PACKAGES = ("sssd-ad", "sssd-tools", "libnss-sss", "libpam-sss",
            "adcli", "krb5-user", "bind9-dnsutils")
FORBIDDEN = {
    "systemd", "systemd-sysv", "sysvinit-core", "busybox-init", "init",
    "libpam-systemd", "dbus-user-session", "sssd", "sssd-ipa", "sssd-proxy",
    "sssd-ldap", "samba", "samba-ad-dc", "krb5-kdc", "krb5-admin-server", "slapd",
}
PATH = "/usr/sbin:/usr/bin:/sbin:/bin"


class Problem(Exception):
    def __init__(self, message, code=3):
        super().__init__(message)
        self.code = code


def require(condition, message, code=3):
    if not condition:
        raise Problem(message, code)


def run(*args, limit=20, interactive=False, display=False):
    # No shell, inherited credential cache, user configuration or trace flags.
    env = {"PATH": PATH, "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive",
           "KRB5CCNAME": "MEMORY:bluemess-domain"}
    if os.geteuid() == 0:
        env["HOME"] = "/root"
    try:
        # Only adcli has a terminal for authentication. Do not pipe its prompts
        # through Python or put a password in the environment or an argument.
        if interactive:
            require(sys.stdin.isatty() and sys.stderr.isatty(),
                    "Run adcli enrollment from a local interactive terminal.")
        result = subprocess.run(
            args, env=env, timeout=limit, check=False,
            stdin=None if interactive else subprocess.DEVNULL,
            stdout=None if interactive or display else subprocess.PIPE,
            stderr=None if interactive or display else subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace")
        return result.returncode, result.stdout or ""
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""


def ok(*args, **options):
    return run(*args, **options)[0] == 0


def output(*args, **options):
    rc, value = run(*args, **options)
    return "" if rc else value.strip()


def confirm(message):
    require(sys.stdin.isatty(), "An interactive terminal is required for confirmation.")
    try:
        answer = input(message + " [y/N] ")
    except EOFError:
        answer = ""
    require(answer.strip().lower() in ("y", "yes"), "Cancelled.", 1)


def dns_name(value):
    name = value.lower()
    labels = name.split(".")
    require(value.isascii() and len(name) <= 253 and len(labels) >= 2 and
            not labels[-1].isdigit() and
            all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                for x in labels), "Expected a DNS domain or controller FQDN.", 2)
    return name


def controller(value, domain):
    name = dns_name(value)
    require(name.endswith("." + domain), "Controller must be inside the specified domain.", 2)
    return name


def account(value, domain):
    name, sep, suffix = value.partition("@")
    require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", name) and
            (not sep or suffix.lower() == domain),
            "Use an account name or account@domain for this domain.", 2)
    return name


def installed(package):
    return output("dpkg-query", "-W", "-f=${db:Status-Status}", package) == "installed"


def plan(packages):
    missing = [p for p in packages if not installed(p)]
    if not missing:
        return []
    require(os.geteuid() == 0, "Missing " + ", ".join(missing) + ". Retry with sudo.")
    rc, problems = run("dpkg", "--audit")
    require(not rc and not problems.strip() and ok("apt-get", "check", limit=60),
            "Repair unfinished package operations before continuing (dpkg --audit, apt-get check).")

    def available():
        return all(re.search(r"Candidate:[ \t]+(?!\(none\))\S", output("apt-cache", "policy", name))
                   for name in missing)

    if not available():
        confirm("Missing package candidates. Refresh signed APT indexes?")
        require(ok("apt-get", "-o", "APT::Update::Error-Mode=any", "update", display=True, limit=None)
                and available(), "Missing package candidates. Check configured signed Sid repositories.")
    args = ["apt-get", "--no-install-recommends", "--no-remove",
            "-o", "APT::Install-Suggests=false", "-o", "APT::Get::AllowUnauthenticated=false",
            "install", *missing]
    rc, simulation = run(args[0], "-s", *args[1:], limit=120)
    require(not rc and not re.search(r"^(Remv|Purg) ", simulation, re.M),
            "Unsafe or unsatisfiable APT plan. Review apt-get -s --no-install-recommends install "
            + " ".join(missing))
    additions = set()
    for line in simulation.splitlines():
        if line.startswith("Inst "):
            name = line.split()[1].split(":")[0]
            require(name not in FORBIDDEN and not re.match(r"Inst \S+ \[", line),
                    f"Refusing installation or upgrade of {name}. Review Sid dependencies separately.")
            additions.add(name)
    require(set(missing) <= additions, "Incomplete APT simulation. Inspect your package state.")
    print("New packages:", " ".join(sorted(additions)))
    confirm("Install this optional client stack from configured signed repositories?")
    return args


def install(args):
    if args:
        require(ok(*args, "-y", display=True, limit=None),
                "Package installation failed. Check dpkg --audit and the signed Sid sources.")


def srv(service, domain, port):
    query = f"_{service}._tcp."
    if service == "ldap":
        query += "dc._msdcs."
    records = []
    for line in output("dig", "-r", "+timeout=3", "+tries=1", "+short",
                       "SRV", query + domain + ".", limit=5).splitlines():
        fields = line.split()
        if len(fields) != 4 or fields[2] != str(port) or not fields[0].isdigit():
            continue
        try:
            target = controller(fields[3].removesuffix("."), domain)
            records.append((int(fields[0]), target))
        except (Problem, ValueError):
            continue
    return list(dict.fromkeys(host for _, host in sorted(records)))


def addresses(name):
    result = []
    for line in output("getent", "ahosts", name, limit=5).splitlines():
        try:
            ip = ipaddress.ip_address(line.split()[0])
        except (ValueError, IndexError):
            continue
        if not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local):
            result.append(str(ip))
    return list(dict.fromkeys(result))[:4]


def reachable(ips, port):
    for ip in ips:
        try:
            with socket.create_connection((ip, port), timeout=2):
                return True
        except OSError:
            pass
    return False


def discover(domain, server="", *, report=print, fallback=False):
    require(shutil.which("dig", path=PATH), "Install bind9-dnsutils or run sudo bluemess-domain discover DOMAIN.")
    ldap = srv("ldap", domain, 389)
    kdc = srv("kerberos", domain, 88)
    report("LDAP SRV: " + ("OK" if ldap else "missing"))
    report("Kerberos SRV: " + ("OK" if kdc else "missing"))
    require(ldap and kdc, "DNS discovery failed. Check AD DNS, DHCP and the domain's SRV records.", 4)
    candidates = [server] if server else []
    if not server or fallback:
        candidates += [dc for dc in ldap if dc != server]
    # Only advertised services on the requested domain. Bound failed probes
    # even when a large forest publishes hundreds of records.
    for dc in candidates[:8]:
        ips = addresses(dc)
        if not ips:
            report("Controller name unresolved. Check A/AAAA records and NSS hosts.")
            continue
        report("Controller hostname resolution: OK")
        if not reachable(ips, 389):
            report("LDAP unreachable. Check TCP 389 and routing.")
            continue
        report("LDAP TCP: OK")
        if not reachable(ips, 88):
            report("Kerberos unreachable. Check TCP 88 and routing.")
            continue
        if dc not in kdc and not any(reachable(addresses(k), 88) for k in kdc[:3]):
            report("Advertised Kerberos services are unreachable.")
            continue
        report("Kerberos TCP: OK")
        if shutil.which("adcli", path=PATH):
            info = output("adcli", "info", "--domain-controller=" + dc, limit=12)
            if not re.search(r"^\s*domain-name\s*=\s*" + re.escape(domain) + r"\s*$", info, re.I | re.M):
                report("AD discovery did not confirm the requested domain. Check LDAP and DC records.")
                continue
        return dc
    raise Problem("Offline or no usable controller. Check VPN, DNS and AD service reachability.", 4)


def synced():
    return ok("chronyc", "-n", "waitsync", "1", "5", limit=8)


def testjoin(domain, dc):
    return ok("adcli", "testjoin", "--domain=" + domain, "--domain-controller=" + dc,
              "--host-keytab=/etc/krb5.keytab", limit=30)


def remote(action, params, dc, user, keytab=None):
    domain = params["domain"]
    machine = params["machine"]
    args = ["adcli", action, "--domain=" + domain, "--domain-controller=" + dc,
            "--login-user=" + account(user, domain), "--prompt-password"]
    if action == "join":
        args += ["--login-type=user", "--computer-name=" + machine,
                 "--host-fqdn=" + machine.lower() + "." + domain, "--host-keytab=" + str(keytab)]
    else:
        args.append(machine)
    require(ok(*args, interactive=True, limit=None),
            "AD operation failed. Check credentials, clock, account delegation and computer object rights.", 5)


def workstation():
    require(Path("/proc/1/exe").resolve().name == "openrc-init" and
            not Path("/etc/runlevels/default/bme-media").is_symlink() and
            Path("/usr/bin/bluemess-desktop").is_file() and Path("/usr/bin/ash").is_file(),
            "Use the installed Blue Mess OpenRC workstation, outside the live installer.")
    name = socket.gethostname().split(".")[0]
    require(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,13}[A-Za-z0-9])?", name)
            and re.search(r"[a-zA-Z]", name) and name.lower() != "localhost",
            "Set a unique, non-numeric workstation hostname of 1–15 letters, digits or hyphens.")
    return name.upper()
