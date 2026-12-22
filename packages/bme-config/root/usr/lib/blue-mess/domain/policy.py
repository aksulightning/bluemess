"""Policy generation and checks. Only fixed paths and validated values reach files."""
import os
import re
import stat
import tempfile
from pathlib import Path

import host
from host import require

ROOT = Path("/")
OWNER = 0
DATA = Path("/usr/share/blue-mess/domain")
NSS = "etc/nsswitch.conf"
PAM = "usr/share/pam-configs/bme-domain"
COMMON = ("auth", "account", "password", "session", "session-noninteractive")
SHARED = (NSS, *("etc/pam.d/common-" + k for k in COMMON),
          *("var/lib/pam/" + k for k in COMMON), "var/lib/pam/seen")
SSSD = "etc/sssd/sssd.conf"
KRB = "etc/krb5.conf"
KEY = "etc/krb5.keytab"
SUDO = "etc/sudoers.d/bluemess-domain"
INIT = "etc/init.d/sssd"
VENDOR = "usr/share/blue-mess/vendor-init/sssd"
SDDM = "etc/sddm.conf.d/95-blue-mess-domain.conf"
LSB = "etc/insserv/overrides/sssd"
LEVEL = "etc/runlevels/default/sssd"
PUBLIC = "etc/blue-mess/domain.json"
PRIVATE = "var/lib/blue-mess/domain"
STATE = PRIVATE + "/state.json"
MIN_ID = 200000


def path(name):
    return ROOT / name


def check_parents(name):
    parent = ROOT
    for part in Path(name).parts[:-1]:
        parent /= part
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == OWNER and not info.st_mode & 0o022,
                f"Unsafe parent directory of /{name}. Check ownership, modes and symlinks.")


def regular(name, *, missing=False):
    check_parents(name)
    try:
        info = path(name).lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == OWNER,
            f"Unsafe file /{name}. Refusing links and files owned by another user.")
    return info


def read(name, default=None):
    if regular(name, missing=True) is None:
        return default
    return path(name).read_text(encoding="utf-8")


def atomic(name, value, mode=0o600, validate=None):
    """Stage in the same trusted directory. Hidden temporary sudo files are ignored."""
    regular(name, missing=True)
    target = path(name)
    fd, temp = tempfile.mkstemp(prefix=".bme-domain.", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(value)
            stream.flush()
            os.fchmod(fd, mode)
            os.fsync(fd)
        if validate:
            validate(temp)
        os.replace(temp, target)
        dfd = os.open(target.parent, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        Path(temp).unlink(missing_ok=True)


def login_filter(dn, domain):
    if not dn:
        return ""
    # No LDAP filter operators, escapes, wildcards, controls or INI comments.
    suffix = "".join(",DC=" + part for part in domain.split("."))
    require(dn.lower().endswith(suffix.lower()) and re.fullmatch(
        r"CN=[a-z0-9_][a-z0-9_. -]*(?:,(?:OU|CN)=[a-z0-9_][a-z0-9_. -]*)*",
        dn[:-len(suffix)], re.I | re.ASCII) and len(dn) <= 1024,
        "Expected an unescaped group DN in this domain, e.g. CN=LinuxUsers,OU=Groups,DC=ad,DC=example,DC=test.", 2)
    return "ad_access_filter = (memberOf:1.2.840.113556.1.4.1941:=" + dn + ")\n"


def local_names(short):
    users, groups = {"root"}, {"root"}
    for db, names in (("passwd", users), ("group", groups)):
        for row in read("etc/" + db).splitlines():
            if not row or row.startswith("#"):
                continue
            fields = row.split(":")
            require(len(fields) >= 4 and fields[2].isdigit() and int(fields[2]) < MIN_ID,
                    "Local UID/GID overlaps the reserved SSSD range or a local entry is invalid.")
            if db == "passwd":
                require(int(fields[3]) < MIN_ID, "Local primary GID overlaps the SSSD range.")
            elif short:
                users.update(name.lower() for name in fields[3].split(",") if name)
            names.add(fields[0].lower())
    if short:
        require(all(re.fullmatch(r"[a-z0-9_][a-z0-9_.-]*\$?", n) for n in users | groups),
                "A local account cannot be safely filtered. Use qualified names.")
    else:
        require(not any("@" in n or "\\" in n for n in users | groups),
                "A local name overlaps qualified names. Resolve the conflict first.")
    return sorted(users), sorted(groups)


def sssd(params):
    domain = host.dns_name(params["domain"])
    users, groups = local_names(params["short"])
    lines = f"""[sssd]
config_file_version = 2
services = nss, pam
domains = {domain}

[nss]
"""
    if params["short"]:
        lines += "filter_users = " + ", ".join(users) + "\n"
        lines += "filter_groups = " + ", ".join(groups) + "\n"
    lines += f"""
[pam]
offline_credentials_expiration = 7

[domain/{domain}]
id_provider = ad
auth_provider = ad
access_provider = ad
ad_domain = {domain}
ad_enabled_domains = {domain}
ad_hostname = {params['machine'].lower()}.{domain}
ad_gpo_access_control = enforcing
ad_gpo_map_interactive = +greetd
ad_machine_account_password_renewal_opts = 86400:750:300:adcli
krb5_realm = {domain.upper()}
krb5_validate = true
ldap_id_mapping = true
min_id = {MIN_ID}
cache_credentials = true
enumerate = false
use_fully_qualified_names = {str(not params['short']).lower()}
override_homedir = /home/%U@%d
override_shell = /usr/bin/ash
"""
    if params["server"]:
        lines += "ad_server = " + host.controller(params["server"], domain) + ", _srv_\n"
    return lines + login_filter(params["login_dn"], domain)


def kerberos(domain):
    return ("[libdefaults]\n default_realm = " + domain.upper() +
            "\n dns_lookup_kdc = true\n dns_lookup_realm = false\n rdns = false\n"
            "[domain_realm]\n ." + domain + " = " + domain.upper() +
            "\n " + domain + " = " + domain.upper() + "\n")


def pam_profile(domain):
    return (DATA / "pam").read_text().replace("@DOMAIN", "@" + host.dns_name(domain))


def pam_active(domain):
    for kind in ("auth", "account", "password", "session"):
        stack = read("etc/pam.d/common-" + kind, "")
        modules = [line.split() for line in stack.splitlines() if line.startswith(kind)]
        if not any("pam_unix.so" in line for line in modules):
            return False
        if sum("pam_sss.so" in line for line in modules) != 1:
            return False
        pos = next(i for i, line in enumerate(modules) if "pam_sss.so" in line)
        if not any("pam_localuser.so" in line for line in modules[max(0, pos - 2):pos]):
            return False
        if kind in ("auth", "password") and "/home/*@" + domain not in modules[pos - 1]:
            return False
        if kind == "account" and ("required" not in modules[pos] or
                                  "/home/*@" + domain not in modules[pos - 1]):
            return False
        if kind == "session" and (not any("pam_elogind.so" in line for line in modules) or
                                  not any("pam_mkhomedir.so" in line and "umask=0077" in line
                                          and "skel=/etc/skel" in line for line in modules)):
            return False
    return True


def update_pam(enable, params, disable_quality=False):
    for filename in SHARED[1:]:
        regular(filename, missing=True)
    args = ["pam-auth-update", "--disable", "sss"]
    if disable_quality:
        args.append("pwquality")
    args.extend(["--enable" if enable else "--disable", "bme-domain"])
    require(host.ok(*args, limit=60), "PAM profile update failed. Inspect pam-auth-update.")
    if enable:
        require(pam_active(params["domain"]), "PAM declined the profile. Check local changes and elogind.")
    else:
        require(not any("pam_sss.so" in read("etc/pam.d/common-" + k, "") for k in COMMON),
                "PAM has local changes. Review common-* and disable only the managed profile.")
    for kind in ("auth", "account", "session"):
        require("pam_unix.so" in read("etc/pam.d/common-" + kind, ""),
                "Missing local Unix PAM module. Check the protected backups.")


def databases(value):
    rows = {}
    for line in value.splitlines():
        content = line.partition("#")[0]
        if ":" in content:
            key, sources = content.split(":", 1)
            key = key.strip()
            require(key not in rows, "Duplicate NSS database. Check nsswitch.conf.")
            rows[key] = sources.split()
    return rows


def nss(value, original, enable, *, packages=False):
    """Undo package-added sources outside the login databases. Preserve comments,
    ordering, lookup actions and independently configured providers."""
    prior = databases(original)
    current = databases(value)
    needed = {"passwd", "group"} | ({"initgroups"} & current.keys())
    if enable:
        for db in needed:
            require(current.get(db, [])[:1] == ["files"] and
                    current[db].count("sss") <= 1, f"Require files first, without duplicate sss, in NSS {db}.")
    lines = []
    for line in value.splitlines(keepends=True):
        body, comment, tail = line.rstrip("\n").partition("#")
        prefix, colon, sources = body.partition(":")
        db = prefix.strip()
        if not colon or (not packages and db not in needed):
            lines.append(line)
            continue
        present = "sss" in current[db]
        want = (enable and db in needed) or "sss" in prior.get(db, [])
        if want == present:
            lines.append(line)
            continue
        if want:
            sources = sources.rstrip() + " sss" + sources[len(sources.rstrip()):]
        else:
            require(not re.search(r"\bsss\s*\[", sources),
                    "NSS has a custom sss lookup action. Review it manually.")
            sources = re.sub(r"(?<!\S)sss(?=\s|$)", "", sources, count=1)
            if db not in prior and not sources.strip() and not comment:
                continue
            if not comment:
                sources = sources.rstrip()
        lines.append(prefix + ":" + sources + comment + tail + ("\n" if line.endswith("\n") else ""))
    return "".join(lines)


def group_name(value, domain):
    name, sep, suffix = value.rpartition("@")
    if not sep:
        name = value
    require(name and len(name) <= 256 and name == name.strip() and name.isprintable()
            and not name.startswith("-") and not name.isdecimal() and not set(name) & set("@:\\/")
            and (not sep or suffix.lower() == domain),
            "Use a group name, optionally qualified with this domain.", 2)
    return name.lower() + "@" + domain


def getent(db, key, *, sss=False):
    flags = ["-s", "sss"] if sss else []
    result = host.output("getent", *flags, db, str(key), limit=12)
    if not result or "\n" in result:
        return []
    fields = result.split(":")
    if len(fields) != (7 if db == "passwd" else 4) or not fields[2].isdigit():
        return []
    return fields


def resolve_group(name, params):
    domain = params["domain"]
    fq = group_name(name, domain)
    entry = getent("group", fq, sss=True)
    require(entry and group_name(entry[0], domain) == fq and int(entry[2]) >= MIN_ID
            and getent("group", entry[2])[:3] == entry[:3]
            and getent("group", entry[0])[:3] == entry[:3],
            "Cannot verify a unique domain group. Check its qualified name, SSSD and local conflicts.")
    local_names(params["short"])
    return fq, int(entry[2])


def resolve_user(params, user):
    domain = params["domain"]
    if isinstance(user, int):
        query = str(user)
    else:
        name = host.account(user, domain)
        query = name if params["short"] else name + "@" + domain
    pw = getent("passwd", query)
    if not pw or int(pw[2]) < MIN_ID or not pw[3].isdigit() or int(pw[3]) < MIN_ID:
        return None, False
    if (pw[5:] != ["/home/" + pw[2] + "@" + domain, "/usr/bin/ash"] or
            getent("passwd", pw[2], sss=True) != pw):
        return None, False
    gr = getent("group", pw[3], sss=True)
    return int(pw[2]), bool(gr and gr[:3] == getent("group", pw[3])[:3])


def sudoers(groups):
    # A name, even one containing a newline or a sudo wildcard, is never syntax.
    rules = []
    for gid in sorted(set(groups.values())):
        require(type(gid) is int and MIN_ID <= gid < 2**32 - 1, "Invalid managed GID.")
        rules.append(f"%#{gid} ALL=(ALL:ALL) PASSWD: ALL\n")
    return "".join(rules)


def validate_sudo(candidate=None):
    if candidate is None:
        require(re.search(r"^\s*[@#]includedir\s+\"?/etc/sudoers\.d/?\"?\s*$",
                          read("etc/sudoers", ""), re.M),
                "Check the /etc/sudoers.d include with visudo.")
    args = ["visudo", "-c"] if candidate is None else ["visudo", "-cf", candidate]
    require(host.ok(*args), "Invalid sudo configuration. Check visudo -c as a local administrator.")
