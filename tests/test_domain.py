"""No live DNS, AD, package manager or authentication calls in the lifecycle fixtures."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = ROOT / "packages/bme-config/root"
DATA = PAYLOAD / "usr/share/blue-mess/domain"
CLI = PAYLOAD / "usr/bin/bluemess-domain"
LIB = PAYLOAD / "usr/lib/blue-mess/domain"
SHELL = shlex.split(os.environ.get("BME_TEST_SHELL", "dash"))
spec = importlib.util.spec_from_file_location("domain_main", LIB / "main.py")
app = importlib.util.module_from_spec(spec)
with patch.object(sys, "dont_write_bytecode", True), patch.object(sys, "path", sys.path.copy()):
    spec.loader.exec_module(app)
p, host = app.p, app.host

DOMAIN = "ad.example.test"
DC = "dc1." + DOMAIN
NSS = "passwd: files other  # local first\ngroup: files\nshadow: files\nhosts: files dns\n"
VENDOR = "#!/bin/sh\n### BEGIN INIT INFO\n# Provides: sssd\n### END INIT INFO\n"
USER = "testuser@ad.example.test:x:210001:210002::/home/210001@ad.example.test:/usr/bin/ash"
GROUP = "Domain Users@ad.example.test:x:210002:"
ADMIN = "Linux Admins@ad.example.test:x:211111:"


class Arguments(unittest.TestCase):
    def test_shell_help_version_and_bad_commands(self):
        for command in ["help", "--help", "--version", "invalid"]:
            result = subprocess.run(SHELL + [str(CLI), command], text=True, capture_output=True)
            self.assertEqual(result.returncode, 2 if command == "invalid" else 0)
        self.assertIn("-I -B -S", CLI.read_text())

    def test_reject_unsafe_and_malformed_inputs(self):
        for argv in (["join"], ["join", "-invalid"], ["join", "ad..test"],
                     ["join", "ad.example.test\n"], ["join", "example.test;cmd"],
                     ["join", DOMAIN, "--user", "-root"], ["join", DOMAIN, "--password", "unused"],
                     ["join", DOMAIN, "--user", "u@other.test"], ["join", DOMAIN, "--short"],
                     ["join", DOMAIN, "--server", "dc.other.test"],
                     ["join", DOMAIN, "--login-group-dn", "CN=*)(*,DC=ad,DC=example,DC=test"],
                     ["leave", "--local-only", "--user", "user"], ["sudo", "allow"],
                     ["sudo", "list", "extra"], ["status", "junk"]):
            with self.subTest(argv=argv), self.assertRaises(host.Problem) as failure:
                app.parse(argv)
            self.assertEqual(failure.exception.code, 2)
        for group in ("", "user\nALL", "../etc", "-s", "42", "other@else.test", "a:b"):
            with self.assertRaises(host.Problem):
                p.group_name(group, DOMAIN)

    def test_group_metacharacters_never_become_policy(self):
        group = p.group_name("Linux, # % = Ops!", DOMAIN)
        self.assertEqual(p.sudoers({group: 250002}), "%#250002 ALL=(ALL:ALL) PASSWD: ALL\n")
        for gid in (0, 27, -1, "1234 ALL", 2**32):
            with self.assertRaises(host.Problem):
                p.sudoers({group: gid})

    def test_adcli_owns_both_terminal_streams(self):
        with patch.object(host.subprocess, "run") as process, patch.object(sys, "stdin") as stdin, \
                patch.object(sys, "stderr") as stderr:
            stdin.isatty.return_value = stderr.isatty.return_value = True
            process.return_value = subprocess.CompletedProcess([], 0)
            host.remote("join", {"domain": DOMAIN, "machine": "STATION"}, DC, "joiner", "/example")
            for stream in ("stdin", "stdout", "stderr"):
                self.assertIsNone(process.call_args.kwargs[stream])
            self.assertIn("--prompt-password", process.call_args.args[0])

    def test_non_root_cannot_modify(self):
        with patch.object(os, "geteuid", return_value=1000):
            for args in (["join", DOMAIN], ["leave"], ["repair"], ["sudo", "deny", "Group"]):
                with self.assertRaises(host.Problem) as failure:
                    app.dispatch(app.parse(args))
                self.assertEqual(failure.exception.code, 1)

    def test_payload_is_inert_by_default(self):
        for manifest in ("target", "installer"):
            self.assertFalse(set(host.PACKAGES) & set((ROOT / "manifests" / (manifest + ".txt")).read_text().splitlines()))
        self.assertFalse((PAYLOAD / p.INIT).exists())
        self.assertFalse((PAYLOAD / p.PAM).exists())
        self.assertFalse((PAYLOAD / p.SDDM).exists())
        service = (DATA / "sssd").read_text()
        self.assertIn("supervisor=supervise-daemon", service)
        self.assertNotIn("INIT INFO", service)
        self.assertNotIn("systemctl", service)
        self.assertIn("BEGIN INIT INFO", (DATA / "sssd.insserv").read_text())
        self.assertIn("sddm.login(account.text, secret.text", (
            PAYLOAD / "usr/share/sddm/themes/blue-mess-domain/Main.qml").read_text())

    def test_nss_retains_custom_rules_and_comments(self):
        value = NSS + "netgroup: other sss\ninitgroups: files other\n"
        changed = p.nss(value, value, True)
        self.assertIn("files other sss  # local first", changed)
        self.assertEqual(p.nss(changed, value, True), changed)
        self.assertIn("netgroup: other sss", p.nss(changed, value, False))
        self.assertIn("initgroups: files other sss", changed)
        with self.assertRaises(host.Problem):
            p.nss("passwd: sss files\ngroup: files\n", value, True)


class Discovery(unittest.TestCase):
    def test_srv_targets_are_prioritized_and_scoped(self):
        records = "5 1 389 dc2.ad.example.test.\n0 0 389 dc1.ad.example.test.\n"
        records += "0 0 389 dc.other.test.\n2 0 25 dc3.ad.example.test.\n"
        with patch.object(host, "output", return_value=records):
            self.assertEqual(host.srv("ldap", DOMAIN, 389), [DC, "dc2." + DOMAIN])

    def test_failover_explicit_server_and_service_failures(self):
        other = "dc2." + DOMAIN
        with patch.object(host.shutil, "which", return_value="/usr/bin/dig"), \
                patch.object(host, "srv", return_value=[DC, other]) as srv, \
                patch.object(host, "addresses", side_effect=lambda dc: [dc]), \
                patch.object(host, "output", return_value="domain-name = " + DOMAIN), \
                patch.object(host, "reachable", side_effect=lambda hosts, port: hosts == [other]) as reach:
            messages = []
            self.assertEqual(host.discover(DOMAIN, report=messages.append), other)
            self.assertTrue(any("389" in m for m in messages))
            with self.assertRaises(host.Problem):
                host.discover(DOMAIN, DC, report=messages.append)
            self.assertEqual(host.discover(DOMAIN, DC, fallback=True, report=messages.append), other)
            reach.side_effect = lambda hosts, port: port == 389
            with self.assertRaises(host.Problem):
                host.discover(DOMAIN, report=messages.append)
            self.assertTrue(any("88" in m for m in messages))
            srv.return_value = []
            with self.assertRaisesRegex(host.Problem, "DNS"):
                host.discover(DOMAIN, report=messages.append)

    def test_refuse_removals_init_servers_and_upgrades(self):
        with patch.object(os, "geteuid", return_value=0), patch.object(host, "installed", return_value=False), \
                patch.object(host, "output", return_value="Candidate: 1.0") as policy, \
                patch.object(host, "run") as apt, patch.object(host, "confirm") as ask:
            def simulate(plan):
                apt.side_effect = lambda *cmd, **kw: (0, plan if "-s" in cmd else "")

            for hazard in ("Remv openrc-init", "Remv elogind", "Inst systemd-sysv (1)",
                           "Inst samba (1)", "Inst systemd:amd64 (1)", "Inst login [1] (2)"):
                simulate("Inst adcli (1)\n" + hazard)
                with self.assertRaises(host.Problem):
                    host.plan(["adcli"])
            ask.assert_not_called()
            simulate("Inst adcli (1)\n")
            with contextlib.redirect_stdout(io.StringIO()):
                args = host.plan(["adcli"])
            self.assertIn("--no-remove", args)
            self.assertIn("--no-install-recommends", args)
            self.assertIn("-s", apt.call_args.args)
            policy.return_value = "Candidate: (none)"
            with self.assertRaises(host.Problem):
                host.plan(["adcli"])


class Lifecycle(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.calls = []
        self.failure = ""
        self.running = False
        self.offline = False
        self.diverted = False
        self.mapping = ADMIN
        self.buff = io.StringIO()
        for obj, attr, value in ((p, "ROOT", self.root), (p, "DATA", DATA), (p, "OWNER", os.getuid()),
                                (os, "geteuid", lambda: 0), (host, "run", self.run_command),
                                (host, "confirm", lambda message: None),
                                (host, "discover", self.discover), (app.time, "sleep", lambda delay: None),
                                (app, "skeleton", lambda: True), (host, "workstation", lambda: "STATION")):
            item = patch.object(obj, attr, value)
            item.start()
            self.addCleanup(item.stop)
        for entry in ("etc/sssd/conf.d", "usr/share/blue-mess/vendor-init", "etc/blue-mess",
                      "etc/insserv/overrides", "etc/runlevels/default", "var/lib/blue-mess",
                      "var/lib/pam", "usr/share/pam-configs", "etc/sudoers.d", "var/lib/sss/db"):
            p.path(entry).mkdir(parents=True, exist_ok=True)
        for name, value in ((p.NSS, NSS), (p.INIT, VENDOR),
                            ("etc/sudoers", "root ALL=(ALL) ALL\n@includedir /etc/sudoers.d\n"),
                            ("etc/passwd", "root:x:0:0::/root:/usr/bin/ash\nlocal:x:1000:1000::/home/local:/usr/bin/ash\n"),
                            ("etc/group", "root:x:0:\nsudo:x:27:local,ops\n"),
                            ("usr/bin/sddm", ""), ("etc/sddm.conf.d/90-blue-mess.conf",
                             (PAYLOAD / "etc/sddm.conf.d/90-blue-mess.conf").read_text())):
            self.write(name, value)
        self.pam(False)

    def write(self, name, value):
        target = p.path(name)
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_text(value)

    def discover(self, *args, **kwargs):
        if self.offline:
            raise host.Problem("Offline", 4)
        return DC

    def pam(self, enabled):
        for kind in p.COMMON:
            stack = kind + " required pam_unix.so\n"
            if kind == "session":
                stack += "session optional pam_elogind.so\n"
            if enabled and kind != "session-noninteractive":
                section = p.pam_profile(DOMAIN).split(kind.capitalize() + ":\n", 1)[1]
                for line in section.splitlines():
                    if not line.startswith("\t"):
                        break
                    stack += kind + line + "\n"
            self.write("etc/pam.d/common-" + kind, stack)

    def run_command(self, *args, **kw):
        self.calls.append(args)
        cmd = args[0]
        if cmd == "dpkg-query":
            return 0, "sssd-common: /etc/init.d/sssd" if args[1] == "-S" else "installed"
        if cmd == "dpkg-divert":
            if "--listpackage" in args:
                return 0, "bme-config" if self.diverted else ""
            self.diverted = "--add" in args
            src, dst = p.path(p.INIT), p.path(p.VENDOR)
            if not self.diverted:
                src, dst = dst, src
            src.rename(dst)
        elif cmd == "pam-auth-update":
            if "--enable" in args and self.failure == "pam":
                return 1, ""
            self.pam("--enable" in args)
        elif cmd == "adcli":
            if args[1] == "join":
                self.assertTrue(kw["interactive"])
                self.assertIn("--prompt-password", args)
                self.assertNotIn("--stdin-password", args)
                self.assertIn("--login-user=joiner", args)
                key = Path(next(a.split("=", 1)[1] for a in args if a.startswith("--host-keytab=")))
                key.write_bytes(b"synthetic fixture")
                key.chmod(0o600)
            if self.failure == args[1]:
                return 1, ""
        elif cmd == "klist":
            return 0, "  3 STATION$@AD.EXAMPLE.TEST\n"
        elif cmd == "chronyc":
            return int(self.failure == "clock"), ""
        elif cmd == "sssctl":
            return int(self.failure == "config"), ""
        elif cmd == "rc-update":
            if "add" in args:
                p.path(p.LEVEL).symlink_to(p.path(p.INIT))
            else:
                p.path(p.LEVEL).unlink()
        elif cmd == "rc-service" or cmd == "pgrep":
            if args[-1] in ("start", "restart"):
                if self.failure == "restart":
                    return 1, ""
                self.running = True
            elif args[-1] == "stop":
                self.running = False
            else:
                return int(not self.running), ""
        elif cmd == "visudo":
            if "-cf" in args:
                self.assertTrue(Path(args[-1]).name.startswith("."))
                return int(self.failure == "visudo"), ""
        elif cmd == "getent":
            if self.failure == "lookup":
                return 2, ""
            if args[-2] == "passwd":
                return 0, USER
            if args[-1] == "210002":
                return 0, GROUP
            return 0, self.mapping
        elif cmd not in ("id", "dpkg"):
            self.fail(f"unexpected external command: {cmd}")
        return 0, ""

    def call(self, *args):
        with contextlib.redirect_stdout(self.buff), contextlib.redirect_stderr(self.buff):
            return app.dispatch(app.parse(list(args)))

    def join(self, *extra):
        self.call("join", DOMAIN, "--user", "joiner", "--test-user", "testuser", *extra)

    def test_join_verify_repair_leave_and_existing_home(self):
        self.write("home/210001@ad.example.test/.profile", "personal settings")
        self.write(p.KRB, "existing Kerberos realms\n")
        self.join("--server", DC, "--login-group-dn", "CN=LinuxUsers,OU=Groups,DC=ad,DC=example,DC=test")
        config = p.read(p.SSSD)
        self.assertNotIn("config_file_version", config)
        for text in ("ad_gpo_access_control = enforcing", "ad_access_filter = (memberOf:",
                     "use_fully_qualified_names = true", "enumerate = false", "ad_server = " + DC + ", _srv_"):
            self.assertIn(text, config)
        self.assertTrue(p.pam_active(DOMAIN))
        self.assertIn("Current=blue-mess-domain", p.read(p.SDDM))
        self.assertFalse(p.path(p.SUDO).exists())
        for name in (p.STATE, app.BACKUP, p.SSSD, p.KEY):
            self.assertEqual(stat.S_IMODE(p.path(name).stat().st_mode), 0o600)
        self.assertNotIn("synthetic fixture", p.read(p.STATE))
        self.assertNotIn("joiner", p.read(p.PUBLIC))
        with self.assertRaises(host.Problem):
            self.join()
        self.buff = io.StringIO()
        self.assertEqual(self.call("test", "--sanitized"), 0)
        self.assertNotIn(DOMAIN, self.buff.getvalue())
        self.assertIn("joined (verified", self.buff.getvalue())
        p.path(p.SSSD).chmod(0o644)
        p.path(p.LEVEL).unlink()
        self.write(p.NSS, NSS)
        self.pam(False)
        self.running = False
        self.assertNotEqual(self.call("test"), 0)
        self.call("repair")
        self.assertEqual(self.call("status"), 0)
        self.assertEqual(sum(cmd[:2] == ("adcli", "join") for cmd in self.calls), 1)
        self.call("leave", "--user", "joiner")
        self.assertIn("delete-computer", [c[1] for c in self.calls if c[0] == "adcli"])
        self.assertEqual(p.read(p.KRB), "existing Kerberos realms\n")
        self.assertEqual(p.read("home/210001@ad.example.test/.profile"), "personal settings")
        self.assert_clean()

    def assert_clean(self):
        for name in (p.SSSD, p.SUDO, p.STATE, p.PUBLIC, p.PAM, p.LSB, p.SDDM, p.KEY, app.STAGE):
            self.assertFalse(p.path(name).exists(), name)
        self.assertFalse(self.running or self.diverted or p.path(p.LEVEL).is_symlink())
        self.assertEqual(p.read(p.INIT), VENDOR)
        self.assertEqual(p.read(p.NSS), NSS)
        self.assertFalse(p.pam_active(DOMAIN))
        self.assertIn("pam_unix.so", p.read("etc/pam.d/common-auth"))

    def test_short_names_and_sudo_lifecycle(self):
        self.join("--short-names")
        config = p.read(p.SSSD)
        self.assertIn("use_fully_qualified_names = false", config)
        self.assertIn("filter_users = local, ops, root", config)
        self.assertIn("filter_groups = root, sudo", config)
        self.failure = "visudo"
        with self.assertRaises(host.Problem):
            self.call("sudo", "allow", "Linux Admins")
        self.assertFalse(p.path(p.SUDO).exists())
        self.failure = ""
        self.call("sudo", "allow", "Linux Admins")
        self.call("sudo", "allow", "Linux Admins@" + DOMAIN)
        self.assertEqual(p.read(p.SUDO), "%#211111 ALL=(ALL:ALL) PASSWD: ALL\n")
        self.assertEqual(p.path(p.SUDO).stat().st_mode & 0o777, 0o440)
        p.path(p.SUDO).unlink()
        self.call("repair")
        self.assertTrue(p.path(p.SUDO).is_file())
        self.mapping = ADMIN.replace("211111", "27")
        with self.assertRaises(host.Problem):
            self.call("sudo", "allow", "Linux Admins")
        self.call("sudo", "deny", "Linux Admins")
        self.assertFalse(p.path(p.SUDO).exists())

    def test_explicit_domain_admins_only_and_missing_dropin(self):
        self.mapping = ADMIN.replace("Linux Admins", "Domain Admins")
        self.join("--allow-domain-admins")
        self.assertIn("%#211111", p.read(p.SUDO))
        p.path(p.SUDO).unlink()
        self.call("sudo", "deny", "Domain Admins")
        self.assertNotIn(p.SUDO, app.load(p.STATE)["owned"])
        self.assertEqual(self.call("test"), 0)

    def test_unreachable_and_failed_remote_delete(self):
        self.join()
        self.failure = "delete-computer"
        with self.assertRaises(host.Problem):
            self.call("leave")
        self.assertTrue(self.running)
        self.offline = True
        self.assertEqual(self.call("status"), 4)
        self.calls.clear()
        self.call("leave", "--local-only")
        self.assertFalse(any(c[0] == "adcli" for c in self.calls))
        self.assert_clean()

    def test_rollback_all_stages(self):
        for error in ("clock", "config", "join", "testjoin", "restart", "lookup", "pam"):
            with self.subTest(error=error):
                self.failure = error
                with self.assertRaises(host.Problem):
                    self.join()
                self.assert_clean()
                self.assertFalse(p.path(p.KRB).exists())
        self.assertIn("remote computer object may remain", self.buff.getvalue())

    def test_recovery_after_interruption(self):
        self.join()
        state = app.load(p.STATE)
        state.update(writing=p.SUDO, proposed="%#211111 ALL=(ALL:ALL) PASSWD: ALL\n")
        app.save(state, "joining")
        self.write(p.SUDO, state["proposed"])
        self.assertEqual(self.call("status"), 6)
        self.call("repair")
        self.assert_clean()

    def test_preserve_admin_modifications_and_refuse_links(self):
        p.path(p.KEY).symlink_to(self.root / "missing")
        with self.assertRaises(host.Problem):
            self.join()
        p.path(p.KEY).unlink()
        self.write("etc/sddm.conf.d/site.conf", "[Theme]\nCurrent=custom\n")
        self.join()
        self.assertFalse(p.path(p.SDDM).exists())
        previous = p.read(p.SSSD)
        self.write(p.SSSD, previous + "# admin\n")
        with self.assertRaises(host.Problem):
            self.call("repair")
        with self.assertRaises(host.Problem):
            self.call("leave")
        self.assertTrue(p.read(p.SSSD).endswith("# admin\n"))
        self.write(p.SSSD, previous)
        self.write(p.NSS, p.read(p.NSS) + "services: files other\n")
        self.call("leave", "--local-only")
        self.assertIn("services: files other", p.read(p.NSS))

    def test_unprivileged_checks_cannot_claim_verified_membership(self):
        self.join()
        self.buff = io.StringIO()
        self.calls.clear()
        with patch.object(os, "geteuid", return_value=1000):
            self.assertEqual(self.call("status"), 0)
            self.call("sudo", "list")
        self.assertNotIn("joined (verified", self.buff.getvalue())
        self.assertFalse(any(c[0] in ("adcli", "visudo", "sssctl") for c in self.calls))
        self.failure = "testjoin"
        self.assertEqual(self.call("test"), 5)

    def test_no_state_and_interrupted_sudo_revocation(self):
        with self.assertRaisesRegex(host.Problem, "not configured"):
            self.call("status")
        self.join()
        self.call("sudo", "allow", "Linux Admins")
        state = app.load(p.STATE)
        state["sudo_pending"] = {}
        app.save(state)
        self.assertEqual(self.call("test"), 6)
        self.call("repair")
        self.assertFalse(p.path(p.SUDO).exists())

    def test_automatic_package_edits_and_cache_scope(self):
        def package_install(args):
            self.write(p.NSS, NSS.replace("group: files", "group: files sss") + "automount: sss\n")
            self.pam(True)
        with patch.object(host, "plan", return_value=["apt-get"]), patch.object(host, "install", package_install):
            self.join()
        self.assertNotIn("automount:", p.read(p.NSS))
        self.write("var/lib/sss/db/cache_ad.example.test.ldb", "fixture")
        self.write("var/lib/sss/db/cache_other.test.ldb", "other fixture")
        self.call("leave", "--local-only")
        self.assertFalse(p.path("var/lib/sss/db/cache_ad.example.test.ldb").exists())
        self.assertEqual(p.read("var/lib/sss/db/cache_other.test.ldb"), "other fixture")
        self.assert_clean()

    def test_serialization_and_unmanaged_providers(self):
        fd = app.lock()
        try:
            with self.assertRaisesRegex(host.Problem, "Another domain"):
                self.join()
        finally:
            os.close(fd)
        self.write("etc/sssd/conf.d/other.conf", "preserve")
        with self.assertRaises(host.Problem):
            self.join()
        self.assertEqual(p.read("etc/sssd/conf.d/other.conf"), "preserve")


class DebianProfile(unittest.TestCase):
    def test_isolated_debian_profile_round_trip(self):
        # A separate debconf database AND an alternate PAM root. Never run
        # on the host stack or with a helper that ignores the root argument.
        tool = Path("/usr/sbin/pam-auth-update")
        unix = Path("/usr/share/pam-configs/unix")
        if (not tool.is_file() or not unix.is_file() or not shutil.which("debconf-communicate")
                or "'--root'" not in tool.read_text()):
            self.skipTest("Requires Debian pam-auth-update with --root and debconf")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            etc = root / "etc/pam.d"
            modules = root / "usr/share/pam-configs"
            for folder in (etc, modules, root / "var/lib/pam"):
                folder.mkdir(parents=True)
            env = dict(PATH=host.PATH, DEBIAN_FRONTEND="noninteractive",
                       DEBCONF_SYSTEMRC=str(root / "debconf.conf"))
            (root / "debconf.conf").write_text(
                "Config: config\nTemplates: templates\n\n" + "\n".join(
                    f"Name: {k}\nDriver: File\nFilename: {root}/{k}.dat\n"
                    for k in ("config", "templates")))
            templates = root / "test.templates"
            templates.write_text("Template: libpam-runtime/profiles\nType: multiselect\n"
                                 "Choices-C: ${profile_names}\nChoices: ${profiles}\n"
                                 "Description: Test profiles\n\nTemplate: libpam-runtime/override\n"
                                 "Type: boolean\nDefault: false\nDescription: Test override\n")
            subprocess.run(["debconf-communicate", "libpam-runtime"], env=env, text=True,
                           input=f"X_LOADTEMPLATEFILE {templates} libpam-runtime\n",
                           check=True, capture_output=True)
            shutil.copyfile(unix, modules / "unix")
            (modules / "elogind").write_text("Name: Fixture session\nDefault: yes\nPriority: 0\n"
                                            "Session-Type: Additional\nSession:\n  optional pam_elogind.so\n")
            for kind in p.COMMON:
                shutil.copyfile("/usr/share/pam/common-" + kind, etc / ("common-" + kind))
            command = [str(tool), "--root", tmp]

            def update(*arguments):
                subprocess.run(command + list(arguments), env=env, check=True, capture_output=True, timeout=20)

            # Bootstrap stock templates exclusively inside this empty test root.
            update("--force", "--enable", "unix", "elogind")
            with patch.object(p, "ROOT", root), patch.object(p, "OWNER", os.getuid()), patch.object(p, "DATA", DATA):
                self.assertFalse(p.pam_active(DOMAIN))
                (modules / "bme-domain").write_text(p.pam_profile(DOMAIN))
                update("--disable", "sss", "--enable", "bme-domain")
                self.assertTrue(p.pam_active(DOMAIN))
                auth = p.read("etc/pam.d/common-auth")
                self.assertIn("success=4", auth)
                self.assertLess(auth.index("pam_unix.so"), auth.index("pam_localuser.so"))
                self.assertNotIn("pam_mkhomedir.so", p.read("etc/pam.d/common-session-noninteractive"))
                update("--disable", "sss", "bme-domain")
                for kind in p.COMMON:
                    stack = p.read("etc/pam.d/common-" + kind)
                    self.assertIn("pam_unix.so", stack)
                    self.assertNotIn("pam_sss.so", stack)
                self.assertIn("pam_elogind.so", p.read("etc/pam.d/common-session"))
