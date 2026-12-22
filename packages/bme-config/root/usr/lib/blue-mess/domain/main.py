"""Blue Mess AD lifecycle. Invoked with /usr/bin/python3 -I -B -S."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import tempfile
import time

# Isolated Python omits even the directory of this package-owned program.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import host
import policy as p
from host import Problem, require

MODES = {p.PAM: 0o644, p.SSSD: 0o600, p.KRB: 0o644, p.SUDO: 0o440,
         p.INIT: 0o755, p.SDDM: 0o644, p.LSB: 0o644, p.PUBLIC: 0o644}
STAGE = p.PRIVATE + "/enrollment.keytab"
BACKUP = p.PRIVATE + "/before.json"


def encoded(value):
    return json.dumps(value, sort_keys=True, indent=2) + "\n"


def load(name):
    if name == p.STATE and not os.path.lexists(p.path(p.PRIVATE)):
        return None
    value = p.read(name)
    if value is None:
        return None
    try:
        return json.loads(value)
    except ValueError as exc:
        raise Problem(f"Invalid /{name}. Inspect local backups.") from exc


def save(state, phase=None):
    if phase:
        state["phase"] = phase
    p.atomic(p.STATE, encoded(state))


def lock():
    p.check_parents(p.PRIVATE)
    p.path(p.PRIVATE).mkdir(mode=0o700, exist_ok=True)
    p.check_parents(p.STATE)
    require(stat.S_IMODE(p.path(p.PRIVATE).stat().st_mode) == 0o700,
            "Restrict the domain state directory to root (0700).")
    fd = os.open(p.path(p.PRIVATE), os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        os.close(fd)
        raise Problem("Another domain operation is running.", 6) from exc
    return fd


def unchanged(state, name):
    current = p.read(name)
    expected = state["owned"].get(name)
    allowed = [None, expected]
    if state.get("writing") == name:
        allowed.append(state["proposed"])
    require(current in allowed,
            f"Administrator changes in /{name}. Inspect and reconcile before continuing.", 6)
    return current


def put(state, name, value):
    """Journal both sides before each rename, including a possible removal."""
    old = unchanged(state, name)
    require(not state.get("writing"), "Incomplete file transaction. Run repair.", 6)
    if old is None and value is None:
        if name in state["owned"]:
            del state["owned"][name]
            save(state)
        return
    if old == value and stat.S_IMODE(p.path(name).stat().st_mode) == MODES[name]:
        return
    state.update(writing=name, proposed=value)
    save(state)
    if value is None:
        p.path(name).unlink(missing_ok=True)
    else:
        p.atomic(name, value, MODES[name], p.validate_sudo if name == p.SUDO else None)
    if value is None:
        state["owned"].pop(name, None)
    else:
        state["owned"][name] = value
    del state["writing"], state["proposed"]
    save(state)


def resume(state):
    name = state.get("writing")
    if name:
        require(name in MODES, "Unexpected transaction path.")
        current = unchanged(state, name)
        if current == state["proposed"]:
            if current is None:
                state["owned"].pop(name, None)
            else:
                state["owned"][name] = current
        del state["writing"], state["proposed"]
        save(state)


def publish(state):
    summary = {k: state[k] for k in ("domain", "server", "short", "groups", "uid", "phase")}
    put(state, p.PUBLIC, encoded(summary))


def check_fresh(short):
    for name in (p.PUBLIC, p.SSSD, p.KEY, p.PAM, p.SUDO, p.LSB, p.VENDOR, p.SDDM, STAGE):
        require(not os.path.lexists(p.path(name)), f"Existing /{name}. Refusing to take ownership.", 6)
    require(not list(p.path("etc/sssd/conf.d").glob("*.conf"))
            and not list(p.path("var/lib/sss/db").glob("cache_*.ldb"))
            and not list(p.path("etc/runlevels").glob("*/sssd"))
            and not host.ok("pgrep", "-x", "sssd")
            and not host.output("dpkg-divert", "--listpackage", "/" + p.INIT),
            "An SSSD provider, cache, service or diversion already exists. Review it first.", 6)
    for k in p.COMMON:
        stack = p.read("etc/pam.d/common-" + k)
        require(stack and "pam_sss.so" not in stack and "pam_unix.so" in stack,
                "Require a local Debian PAM stack without an existing SSSD policy.")
    require("pam_elogind.so" in p.read("etc/pam.d/common-session") and skeleton(),
            "Check libpam-elogind, the Blue Mess skeleton and the login shell.")
    p.local_names(short)
    nss = p.read(p.NSS)
    p.nss(nss, nss, True)
    p.validate_sudo()


def skeleton():
    return all(p.path("etc/skel/" + name).is_file()
               for name in (".profile", ".ashrc", ".xinitrc", ".config/openbox/rc.xml",
                            ".config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"))


def sync_nss(state, enable):
    original = load(BACKUP)[p.NSS]
    current = p.read(p.NSS)
    updated = p.nss(current, original, enable, packages=state.get("installing", False))
    if not enable and current == state.get("nss") and state.get("clean_nss"):
        updated = original
    if updated != current:
        require(p.read(p.NSS) == current, "NSS changed during update. Retry.", 6)
        p.atomic(p.NSS, updated, stat.S_IMODE(p.path(p.NSS).stat().st_mode))
    if state.get("installing"):
        state["installing"] = False
        save(state)
    if enable:
        state["clean_nss"] = current == original or (
            state.get("clean_nss") and current == state.get("nss"))
        state["nss"] = updated
        save(state)


def diversion(add):
    return host.ok("dpkg-divert", "--package", "bme-config", "--add" if add else "--remove",
                   "--rename", "--divert", "/" + p.VENDOR, "/" + p.INIT)


def supervise(state):
    # The Debian package supplies an LSB init script. Preserve it for removal
    # and keep invoke-rc.d, upgrades and OpenRC on one service entry point.
    owner = host.output("dpkg-divert", "--listpackage", "/" + p.INIT)
    if not owner:
        vendor = p.read(p.INIT, "")
        rc, verification = host.run("dpkg", "--verify", "sssd-common")
        require("### BEGIN INIT INFO" in vendor and "sssd" in vendor and
                host.output("dpkg-query", "-S", "/" + p.INIT).startswith("sssd-common:") and
                not rc and "/" + p.INIT not in verification and not host.ok("pgrep", "-x", "sssd"),
                "Unrecognized, modified or running Debian SSSD service. Inspect the package first.")
        require(not os.path.lexists(p.path(p.VENDOR)), "Vendor diversion destination occupied.")
        p.check_parents(p.VENDOR)
        state["divert"] = True
        save(state)
        require(diversion(True), "Could not divert the Debian SSSD init script.")
    else:
        require(owner == "bme-config" and state.get("divert"), "Unexpected SSSD diversion.")
    put(state, p.LSB, (p.DATA / "sssd.insserv").read_text())
    put(state, p.INIT, (p.DATA / "sssd").read_text())


def level(enable):
    link = p.path(p.LEVEL)
    p.check_parents(p.LEVEL)
    if os.path.lexists(link):
        require(link.is_symlink() and link.resolve() == p.path(p.INIT).resolve(),
                "Unexpected OpenRC sssd link.", 6)
    if enable != link.is_symlink():
        require(host.ok("rc-update", "add" if enable else "del", "sssd", "default"),
                "Unable to update the OpenRC default runlevel.")


def start():
    require(host.ok("sssctl", "config-check"), "Invalid SSSD configuration. Run sssctl config-check.")
    level(True)
    action = "restart" if host.ok("rc-service", "sssd", "status") else "start"
    require(host.ok("rc-service", "sssd", action, limit=60) and host.ok("rc-service", "sssd", "status"),
            "SSSD start failed. Inspect /var/log/sssd locally.")


def key_principals(name, state):
    info = p.regular(name)
    require(info.st_size and not info.st_mode & 0o077, "Unsafe or empty machine keytab.", 5)
    listing = host.output("klist", "-k", str(p.path(name)))
    principals = sorted(set(re.findall(r"^\s*\d+\s+(\S+)\s*$", listing, re.M)))
    require(state["machine"] + "$@" + state["domain"].upper() in principals,
            "Machine principal is missing. Check the keytab locally.", 5)
    return principals


def enroll(state, dc, user):
    save(state, "joining")
    host.remote("join", state, dc, user, p.path(STAGE))
    principals = key_principals(STAGE, state)
    state["principals"] = principals
    save(state)
    # /var may be on another filesystem. Use a private, same-filesystem
    # temporary keytab and link without replacing an existing target.
    p.check_parents(p.KEY)
    with tempfile.TemporaryDirectory(dir=p.path("etc"), prefix=".bme-ad-") as directory:
        temp = Path(directory) / "keytab"
        with temp.open("xb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(p.path(STAGE).read_bytes())
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, p.path(p.KEY))
    p.path(STAGE).unlink()
    require(host.testjoin(state["domain"], dc),
            "Machine authentication failed after join. Check account, clock and DNS.", 5)


def verify_user(state, name):
    for attempt in range(10):
        uid, group = p.resolve_user(state, name)
        if uid is not None and group and host.ok("id", str(uid)):
            state["uid"] = uid
            return
        if attempt != 9:
            time.sleep(2)
    raise Problem("Cannot resolve the verification user and primary group. Check conflicts, SSSD and --test-user.")


def sudo_change(state, groups):
    p.validate_sudo()
    old = state["groups"]
    rules = p.sudoers(groups)
    state["sudo_pending"] = groups
    save(state)
    try:
        put(state, p.SUDO, rules or None)
        p.validate_sudo()
    except (Problem, OSError):
        resume(state)
        put(state, p.SUDO, p.sudoers(old) or None)
        del state["sudo_pending"]
        save(state)
        raise
    state["groups"] = state.pop("sudo_pending")
    save(state)


def authorize(state, action, name):
    require(not state.get("writing") and "sudo_pending" not in state,
            "Interrupted authorization update. Inspect policy and run repair.", 6)
    groups = state["groups"].copy()
    fq = p.group_name(name, state["domain"])
    if action == "allow":
        require(host.ok("rc-service", "sssd", "status"), "SSSD is not running.")
        fq, gid = p.resolve_group(fq, state)
        require(fq not in groups or groups[fq] == gid,
                "GID changed. Review membership and deny the old mapping before granting access.")
        if fq not in groups:
            host.confirm(f"Grant password-required full sudo to {fq} (GID {gid})?")
        groups[fq] = gid
    elif fq in groups:
        host.confirm(f"Remove the managed sudo grant for {fq}?")
        del groups[fq]
    sudo_change(state, groups)
    publish(state)
    print("Managed sudo policy verified. Start a new session after group changes.")


def check_owned(state):
    for name in state["owned"]:
        require(name in MODES, "Invalid ownership record.")
        unchanged(state, name)
    if state.get("principals") and os.path.lexists(p.path(p.KEY)):
        require(key_principals(p.KEY, state) == state["principals"],
                "Keytab principals changed. Preserve unrelated keys and reconcile manually.", 6)


def stop_service(state):
    if state.get("divert"):
        owner = host.output("dpkg-divert", "--listpackage", "/" + p.INIT)
        if owner == "bme-config":
            if host.ok("rc-service", "sssd", "status"):
                require(host.ok("rc-service", "sssd", "stop", limit=60), "Could not stop SSSD.")
            require(not host.ok("pgrep", "-x", "sssd"), "SSSD is still running. Check service ownership.")
            level(False)
            if p.INIT in state["owned"]:
                put(state, p.INIT, None)
            if p.LSB in state["owned"]:
                put(state, p.LSB, None)
            require(diversion(False), "Could not restore the vendor init script.")
        else:
            require(not owner and p.INIT not in state["owned"], "Check the SSSD diversion manually.")


def remove_cache(domain):
    # Some Debian versions assign the database directory to sssd. Walk
    # directory descriptors without following links, including at the leaf.
    fd = os.open(p.ROOT, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for directory in ("var", "lib", "sss", "db"):
            child = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        for prefix in ("cache_", "timestamps_"):
            name = prefix + host.dns_name(domain) + ".ldb"
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                require(stat.S_ISREG(info.st_mode), "Unsafe SSSD cache file.")
                os.unlink(name, dir_fd=fd)
            except FileNotFoundError:
                pass
    except FileNotFoundError:
        pass
    finally:
        os.close(fd)


def cleanup(state):
    resume(state)
    check_owned(state)
    save(state, "cleaning")
    if p.SUDO in state["owned"]:
        put(state, p.SUDO, None)
        p.validate_sudo()
    if state.get("pam") or state.get("installing") or any("pam_sss.so" in p.read("etc/pam.d/common-" + k, "") for k in p.COMMON):
        p.update_pam(False, state, state.get("quality_pending", False))
    sync_nss(state, False)
    stop_service(state)
    if state.get("principals"):
        if p.regular(p.KEY, missing=True):
            p.path(p.KEY).unlink()
        # A fresh join refuses existing caches. Remove only this domain's
        # credential databases, after shutdown, without following symlinks.
        remove_cache(state["domain"])
    if p.regular(STAGE, missing=True):
        p.path(STAGE).unlink()
    for name in (p.SDDM, p.PAM, p.SSSD, p.KRB, p.PUBLIC):
        if name in state["owned"]:
            put(state, name, None)
    p.path(p.STATE).unlink()
    print("Local integration removed. Packages, local accounts and user homes were retained.")


def configure_sddm(state):
    if not p.path("usr/bin/sddm").exists():
        return
    configs = [p.path("etc/sddm.conf"), *p.path("etc/sddm.conf.d").glob("*.conf")]
    for config in configs:
        if config == p.path(p.SDDM) or not config.exists():
            continue
        if re.search(r"^[ \t]*(?:Current|ThemeDir)[ \t]*=[ \t]*\S", config.read_text(), re.M):
            print("Keeping the custom SDDM theme. Verify manual account entry.")
            return
    put(state, p.SDDM, "[Theme]\nCurrent=blue-mess-domain\n")


def join(args):
    require(not load(p.STATE), "Already configured or interrupted. Run status and repair first.", 6)
    machine = host.workstation()
    check_fresh(args.short_names)
    packages = host.plan(host.PACKAGES)
    baseline = {name: p.read(name) for name in p.SHARED}
    state = dict(domain=args.domain, machine=machine, server=args.server, short=args.short_names,
                 login_dn=args.login_group_dn, groups={}, uid=None, owned={}, installing=bool(packages),
                 quality_pending=not host.installed("libpam-pwquality"))
    p.atomic(BACKUP, encoded(baseline))
    save(state, "preparing")
    try:
        host.install(packages)
        require(all(host.installed(pkg) for pkg in host.PACKAGES), "Missing AD dependency after install.")
        # libpam-sss and libnss-sss may activate their own policy during dpkg
        # configuration. Reconcile this before requesting domain credentials.
        p.update_pam(False, state, state["quality_pending"])
        state["quality_pending"] = False
        sync_nss(state, False)
        save(state)
        dc = host.discover(args.domain, args.server)
        require(host.synced(), "Chrony is not synchronized within 5 seconds. Check chronyc tracking.", 4)
        print(f"Join {machine} to {args.domain} through {dc}.")
        host.confirm("This may update an existing computer account. Confirm this unique machine name?")
        require(not list(p.path("etc/sssd/conf.d").glob("*.conf")), "Existing SSSD configuration fragments.")
        p.path("etc/sssd").mkdir(mode=0o755, exist_ok=True)
        if p.read(p.KRB) is None:
            put(state, p.KRB, p.kerberos(args.domain))
        supervise(state)
        put(state, p.SSSD, p.sssd(state))
        require(host.ok("sssctl", "config-check"), "Check SSSD settings with sssctl config-check.")
        enroll(state, dc, args.user)
        sync_nss(state, True)
        start()
        verify_user(state, args.test_user or args.user)
        put(state, p.PAM, p.pam_profile(args.domain))
        state["pam"] = True
        save(state)
        p.update_pam(True, state)
        configure_sddm(state)
        if args.allow_domain_admins:
            authorize(state, "allow", "Domain Admins")
        save(state, "active")
        publish(state)
    except (Problem, OSError, KeyboardInterrupt, UnicodeError) as error:
        print("Join incomplete. Rolling back local integration.", file=sys.stderr)
        if state["phase"] in ("joining", "active"):
            print("A remote computer object may remain. Ask the domain operator to verify it.", file=sys.stderr)
        try:
            cleanup(state)
        except (Problem, OSError, UnicodeError) as problem:
            print("Local cleanup incomplete. Keep a local admin shell and run repair.", file=sys.stderr)
            if isinstance(problem, Problem):
                print(problem, file=sys.stderr)
        raise error
    login = "short name" if state["short"] else "user@" + state["domain"]
    print(f"Joined {args.domain}. Machine credentials and NSS verified. Log in using {login}.")
    print("Verify a second local console and domain login before closing this shell.")


def repair(state):
    resume(state)
    if state["phase"] != "active":
        host.confirm("Remove incomplete local integration? Remote computer objects will be left alone.")
        cleanup(state)
        return
    check_owned(state)
    require(p.regular(p.KEY, missing=True), "Machine keytab missing. Repair will not reset credentials.", 5)
    require(not list(p.path("etc/sssd/conf.d").glob("*.conf")), "Review foreign SSSD snippets manually.")
    host.confirm("Reconcile managed configuration and restart SSSD without rejoining?")
    if "sudo_pending" in state:
        # Never reinstate a revoked privilege or finish an interrupted grant.
        pending = state.pop("sudo_pending")
        retained = {k: gid for k, gid in state["groups"].items() if pending.get(k) == gid}
        sudo_change(state, retained)
    supervise(state)
    if p.KRB in state["owned"]:
        put(state, p.KRB, p.kerberos(state["domain"]))
    put(state, p.SSSD, p.sssd(state))
    put(state, p.PAM, p.pam_profile(state["domain"]))
    configure_sddm(state)
    sync_nss(state, True)
    p.update_pam(True, state)
    start()
    verify_user(state, state["uid"])
    for fq, gid in state["groups"].items():
        require(p.resolve_group(fq, state)[1] == gid,
                "Sudo group mapping changed. Deny the grant and review it.")
    sudo_change(state, state["groups"])
    publish(state)
    print("Local policy reconciled. Run sudo bluemess-domain test for online verification.")


def leave(state, args):
    resume(state)
    check_owned(state)
    if not args.local_only:
        require(state["phase"] == "active", "Incomplete operation. Check the AD object and use --local-only.")
        dc = host.discover(state["domain"], state["server"], fallback=True)
        require(host.synced() and host.testjoin(state["domain"], dc),
                "Cannot verify membership. Check the clock and credentials, or use leave --local-only.", 5)
        host.confirm(f"Delete computer {state['machine']} in {state['domain']} and remove local integration?")
        save(state, "leaving")
        try:
            host.remote("delete-computer", state, dc, args.user or "Administrator")
        except Problem:
            save(state, "active")
            print("Remote deletion not confirmed. Local settings retained. Check AD or use --local-only.",
                  file=sys.stderr)
            raise
        print("Remote deletion succeeded. If cleanup is interrupted, run repair.")
    else:
        host.confirm("Remove managed local integration and credentials, keeping all user homes?")
        print("Remote computer object untouched. Arrange removal in AD if needed.")
    cleanup(state)


def diagnostic(state, args, root):
    failed = []
    domain, server = state["domain"], state["server"]

    def check(label, result, tip, code=3):
        print(label + (": OK" if result else ": FAILED. " + tip))
        if not result:
            failed.append(code)

    if not args.sanitized:
        print("Domain:", domain, "\nRealm:", domain.upper())
    if state["phase"] != "active" or state.get("writing") or "sudo_pending" in state:
        print("Partially configured. Run sudo bluemess-domain repair.")
        return 6
    dc = None
    try:
        dc = host.discover(domain, server, fallback=True)
        if not args.sanitized:
            print("Reachable controller:", dc)
    except Problem as exc:
        print(exc)
        failed.append(exc.code)
    clock = host.synced()
    check("Clock", clock, "Check chronyc tracking and time sources.", 4)
    check("SSSD process", host.ok("pgrep", "-x", "sssd"), "Check rc-service sssd status.")
    check("OpenRC default", p.path(p.LEVEL).is_symlink() and p.path(p.LEVEL).exists(),
          "Re-register SSSD with repair.")
    nss = p.databases(p.read(p.NSS))
    check("NSS", all(nss.get(k, [])[:1] == ["files"] and "sss" in nss[k]
                     for k in ("passwd", "group")), "Check files and sss sources.")
    check("PAM", p.pam_active(domain), "Review pam-auth-update and the Blue Mess profile.")
    check("Home creation", skeleton() and "pam_mkhomedir.so" in p.read("etc/pam.d/common-session", ""),
          "Review /etc/skel and common-session.")
    uid, group = p.resolve_user(state, getattr(args, "user", None) or state["uid"])
    check("Domain user", uid is not None, "Check the login name, local conflicts and SSSD cache.")
    check("Domain primary group", group, "Check NSS and AD group mapping.")
    verified = False
    if root:
        try:
            check_owned(state)
            require(all(p.regular(name, missing=True) and
                        stat.S_IMODE(p.path(name).stat().st_mode) == MODES[name]
                        for name in state["owned"]), "Missing managed file or wrong mode.")
            require(not list(p.path("etc/sssd/conf.d").glob("*.conf")), "Unmanaged SSSD snippets.")
            check("Managed files", True, "")
        except (Problem, OSError):
            check("Managed files", False, "Check permissions, edits and keytab principals before repair.")
        check("SSSD configuration", host.ok("sssctl", "config-check"), "Run sssctl config-check locally.")
        check("OpenRC service", host.ok("rc-service", "sssd", "status"), "Review SSSD logs.")
        try:
            p.validate_sudo()
            require(p.read(p.SUDO, "") == p.sudoers(state["groups"]), "Unexpected rules.")
            for fq, gid in state["groups"].items():
                require(p.resolve_group(fq, state)[1] == gid, "Group changed.")
            check("Sudo policy", True, "")
        except (OSError, Problem):
            check("Sudo policy", False, "Run visudo -c and review managed GIDs.")
        if not p.regular(p.KEY, missing=True):
            check("Machine keytab", False, "Missing credentials. Repair never resets the account.", 5)
        elif dc and clock:
            verified = host.testjoin(domain, dc)
            check("Machine authentication", verified,
                  "Possible invalid machine credentials. Check AD account, KDC and keytab.", 5)
    else:
        print("Limited checks. Run with sudo for machine authentication, SSSD configuration and sudo policy.")
    if not dc:
        print("Membership unverified. Offline or discovery failed.")
    elif 5 in failed:
        print("Membership unverified. Machine authentication failure.")
    elif 3 in failed:
        print("Local configuration or identity check failed.")
    elif verified:
        print("Membership: joined (verified by adcli).")
    else:
        print("Configured. Membership not verified.")
    return 5 if 5 in failed else (failed[0] if failed else 0)


def parse(argv):
    class Parser(argparse.ArgumentParser):
        def error(self, message):
            raise Problem("Invalid command or arguments. Run bluemess-domain help.", 2)
    cli = Parser(prog="bluemess-domain", allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)

    def command(name):
        return sub.add_parser(name, allow_abbrev=False)

    for name in ("discover", "join"):
        item = command(name)
        item.add_argument("domain", type=host.dns_name)
        item.add_argument("--server", default="")
    item.add_argument("--user", default="Administrator")
    item.add_argument("--test-user")
    item.add_argument("--short-names", action="store_true")
    item.add_argument("--allow-domain-admins", action="store_true")
    item.add_argument("--login-group-dn", default="")
    for name in ("status", "test"):
        item = command(name)
        item.add_argument("--sanitized", action="store_true")
    item.add_argument("--user")
    command("repair")
    removal = command("leave").add_mutually_exclusive_group()
    removal.add_argument("--local-only", action="store_true")
    removal.add_argument("--user")
    sudo = command("sudo")
    sudo.add_argument("change", choices=("list", "allow", "deny"))
    sudo.add_argument("group", nargs="?")
    args = cli.parse_args(argv)
    if args.action == "sudo":
        require((args.change == "list") == (args.group is None), "Specify a group for allow or deny only.", 2)
    if getattr(args, "server", ""):
        args.server = host.controller(args.server, args.domain)
    if args.action == "join":
        p.login_filter(args.login_group_dn, args.domain)
        args.user = host.account(args.user, args.domain)
        if args.test_user is not None:
            args.test_user = host.account(args.test_user, args.domain)
    return args


def dispatch(args):
    root = os.geteuid() == 0
    readonly = args.action in ("status", "test") or (args.action == "sudo" and args.change == "list")
    if args.action == "discover":
        if not host.installed("bind9-dnsutils"):
            require(root, "Missing bind9-dnsutils. Retry discovery with sudo.", 1)
            host.workstation()
            fd = lock()
            try:
                host.install(host.plan(["bind9-dnsutils"]))
            finally:
                os.close(fd)
        print("Reachable controller:", host.discover(args.domain, args.server))
        return 0
    require(root or readonly, "This operation requires root. Run with sudo.", 1)
    fd = None if readonly else lock()
    try:
        if args.action == "join":
            join(args)
            return 0
        state = load(p.STATE if root else p.PUBLIC)
        if not state:
            require(not os.path.lexists(p.path(p.SSSD)) and not os.path.lexists(p.path(p.PUBLIC))
                    and not os.path.lexists(p.path(p.KEY)),
                    "Partial or unmanaged configuration. Inspect SSSD and the keytab locally.", 6)
            raise Problem("Blue Mess Active Directory: not configured.", 3)
        domain = host.dns_name(state["domain"])
        if state["server"]:
            host.controller(state["server"], domain)
        if getattr(args, "user", None) is not None:
            args.user = host.account(args.user, domain)
        if args.action in ("status", "test"):
            return diagnostic(state, args, root)
        if args.action == "leave":
            leave(state, args)
        elif args.action == "repair":
            repair(state)
        else:
            require(state["phase"] == "active", "Incomplete operation. Run repair.", 6)
            if args.change == "list":
                for fq, gid in sorted(state["groups"].items()):
                    print(f"{fq} (GID {gid})")
                if not state["groups"]:
                    print("No managed sudo grants.")
            else:
                authorize(state, args.change, args.group)
        return 0
    finally:
        if fd is not None:
            os.close(fd)


def interrupted(signum, frame):
    raise KeyboardInterrupt


def main(argv):
    os.umask(0o077)
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, interrupted)
    try:
        return dispatch(parse(argv))
    except Problem as exc:
        print(exc, file=sys.stderr)
        return exc.code
    except KeyboardInterrupt:
        print("Interrupted. Check status and run repair before retrying.", file=sys.stderr)
        return 130
    except (OSError, UnicodeError, KeyError, TypeError, ValueError):
        print("Unreadable or invalid local configuration. Check file permissions and protected state.",
              file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
