# Active Directory workstations

This optional client targets Microsoft AD and Samba AD on an installed
Blue Mess amd64 workstation. An isolated Samba lab verified joining, PAM, first homes, sudo and removal.
Desktop sign-in on an enrolled workstation, offline authentication, GPO
denials and Microsoft AD still need verification.
Schedule a maintenance window and retain a tested local administrator.
Use an isolated lab before enrolling a production machine.

## Quick start

Keep an authenticated local sudo shell open on a recovery console. Confirm
that local sign-in and `sudo -v` work on another VT. Give each workstation a
unique hostname with a short part of 1–15 letters, digits or hyphens.
Use a letter somewhere in the name and avoid an initial or final hyphen.
Do not reuse another computer's AD name. Joining can change that computer
account's machine password.

```sh
sudo bluemess-domain join ad.example.test
bluemess-domain status
bluemess-domain test
sudo bluemess-domain test --user testuser
```

Read the package plan before approving it. Confirm the machine name and
enter the domain password only at adcli's terminal prompt. The default join
identity is `Administrator`. Prefer an account delegated computer creation
or the appropriate rights on a prestaged object. For example, on a fresh
workstation use

```sh
sudo bluemess-domain discover ad.example.test
sudo bluemess-domain join ad.example.test --user joiner --test-user testuser \
    --server dc1.ad.example.test
```

`--test-user` selects the account used to verify NSS and primary group
resolution. It defaults to the joining identity. Supply an ordinary test
user when the joiner is a service account. Neither operation tests that
user's password. The verified UID is used for later checks. If that account
is retired, use `test --user` to distinguish a stale probe from a broken join.

## System and network prerequisites

- Install the updated `bme-config` package on a Blue Mess desktop with
  native OpenRC PID 1, elogind, chrony, sudo, the ash shell and the stock
  Debian managed PAM stacks. The installer remains offline. Both manifests
  and the default runlevels are unchanged.
- Have the client use a resolver that knows the AD zones. Check
  `_ldap._tcp.dc._msdcs.ad.example.test` and `_kerberos._tcp.ad.example.test`
  SRV records, and A or AAAA records for controller names. Discovery checks
  in-domain records, the workstation resolver, TCP 389 and TCP 88. When
  adcli is present it also checks the domain reported by the controller.
  It tries up to eight controllers in priority order. `--server` selects a
  specific in-domain FQDN for discovery and enrollment. SSSD prefers it and
  retains SRV failover. The utility never changes DNS, DHCP or firewall rules.
- Plan for DNS on UDP/TCP 53, Kerberos on UDP/TCP 88, LDAP and DC location
  on TCP/UDP 389, password operations on TCP/UDP 464, SMB on TCP 445 for
  policy, global catalog on TCP 3268 where used, and time service on UDP
  123 to the configured source. Successful port probes alone cannot verify
  GPO, Kerberos authentication or directory permissions.
- Use `chronyc tracking` and `chronyc sources`. Enrollment requires
  `chronyc -n waitsync 1 5` to succeed. Check the DC clock too.
  NetworkManager, DHCP and static addressing are all supported.

For example, Dnsmasq can supply DHCP while Samba's internal DNS resolves
the AD zone. On an isolated example DHCP server the following options
advertise the AD DNS server and suffix. Replace the documentation address
with your lab resolver. Keep DNS listeners from competing on the same socket.

```ini
dhcp-option=option:dns-server,192.0.2.10
dhcp-option=option:domain-name,ad.example.test
```

Renew the client lease, check `nmcli device show` locally and repeat
`bluemess-domain discover ad.example.test`. Other DHCP and DNS products work
when they supply equivalent records. Public resolvers alone cannot resolve
a private AD zone.

## Package and service ownership

The ISO uses the existing signed snapshot. The installed system uses its
configured signed APT sources, normally rolling Sid. Discovery needs
`bind9-dnsutils`. Joining requests `sssd-ad`, `sssd-tools`, `libnss-sss`,
`libpam-sss`, `adcli`, `krb5-user` and `bind9-dnsutils`. Sid pulls the
common, AD and Kerberos libraries, including Samba client libraries.
The `python3-systemd` binding used by the tools does not select systemd
as PID 1. No domain controller or realmd is used.

The utility checks dpkg, APT and package candidates. It offers an index
refresh if needed. The simulated plan rejects removals, upgrades, alternate
init systems, the full SSSD metapackage and unrelated servers. Review any
required Sid upgrades separately. Installation uses `--no-remove` without
recommendations or suggestions. Debian maintainer scripts can enable NSS
and PAM modules during installation. Blue Mess saves the prior configuration
first, reconciles those changes and uses `pam-auth-update` to enable its
profile. It leaves packages installed on failure and removal.

SSSD uses the AD provider, Kerberos machine authentication and the NSS and
PAM responders. Enumeration stays off. A native `openrc-run` wrapper
supervises the foreground daemon. The Debian init script is preserved
through `dpkg-divert` and restored on leave. LSB metadata stays in the
insserv override. Inspect service state and manage it with

```sh
rc-service sssd status
sudo rc-service sssd restart
sudo rc-service sssd stop
sudo rc-service sssd start
rc-update show default
```

The workstation uses AD DNS and the uppercase Kerberos realm. Existing
`/etc/krb5.conf` is preserved. If missing, a minimal DNS-based configuration
is created. The default keytab and SSSD configuration must be dedicated
to this enrollment. The client refuses other SSSD providers, caches, active
SSSD PAM profiles or a pre-existing keytab. Do not remove an existing
provider to bypass the check. Plan a separate migration for such machines.
Automatic computer password renewal uses adcli. Verify the first scheduled
renewal and keytab access on the specific Sid version.

## Login and desktop

On new installations type `testuser@ad.example.test` in the SDDM account
field after enrollment. Agetty accepts the same name when selected.
On tty1 use `bluemess-desktop start` or enable `bluemess-desktop auto-start true`
as the signed-in user for later tty1 logins. SDDM starts the Blue Mess
Xsession directly. The stock embedded theme presents only a list of users.
A managed theme selection adds manual login for both local and domain
accounts on the next greeter start. A custom theme must support typing a
username. No login manager is switched or restarted during enrollment.

The managed Debian profile keeps Unix authentication first, skips domain
fallback for local accounts and checks SSSD account policy for the managed
home namespace. On the first interactive session `pam_mkhomedir` creates
`/home/<numeric-UID>@<domain>` with a restrictive umask and `/etc/skel`.
Numeric IDs avoid using directory-supplied paths and keep homes distinct
from short local names. Existing homes are preserved. The normal profile,
Openbox, XFCE settings, session bus and elogind seat policy apply. No extra
device, power or administrative groups are assigned. SSH requires a separate
server with PAM enabled, the common stacks and suitable server policy.
For SSH clients, `ssh -l testuser@ad.example.test workstation.ad.example.test`
avoids ambiguity in the destination.

`--short-names` is a join-time opt-in. Use `testuser` at either greeter and
the usual `sudo` password prompt. The client requires files first in NSS
and reserves IDs from 200000 upward for SSSD. Short mode filters local
account names, local group names and names recorded as local group members.
Keep directory and local names disjoint, including names used by site sudo
rules and other providers. Run repair after local account changes to refresh
the filters. Use qualified names in mixed environments.

AD account policy and GPO enforcement remain enabled. An optional extra
restriction requires membership in a specified group, including nested
membership. Use a simple unescaped DN in the joined domain. For example

```sh
sudo bluemess-domain join ad.example.test --user joiner \
    --login-group-dn 'CN=LinuxUsers,OU=Groups,DC=ad,DC=example,DC=test'
```

A successful online password login primes the SSSD cache. Offline credentials
expire seven days after the last successful online authentication. Cached
identity and policy may lag changes or revocations. Offline authentication
does not issue fresh network tickets. Test the actual account and policy
before relying on disconnected sign-in.

## Delegating sudo

Prefer a dedicated security group such as `LinuxAdmins`. Full sudo requires
an explicit grant and the invoking user's password under the existing sudo
policy. The join option `--allow-domain-admins` also requires confirmation.

```sh
sudo bluemess-domain sudo allow LinuxAdmins
sudo bluemess-domain sudo allow 'Domain Admins@ad.example.test'
bluemess-domain sudo list
sudo bluemess-domain sudo deny 'Domain Admins'
sudo bluemess-domain sudo deny LinuxAdmins
```

Only a verified SSSD group with matching forward and reverse NSS lookups
can be added. `/etc/sudoers.d/bluemess-domain` uses numeric GIDs. Group
text never enters the sudoers grammar. The client checks the candidate and
the complete policy with `visudo`. List reports managed grants only.
Deny removes that grant, including when a group no longer resolves. Other
sudo rules remain effective. Review `sudo -l` from a new session. Allow for
AD replication, SSSD caches, existing processes and sudo timestamps. Do not
reuse mapped GIDs. Revoke a grant before changing mapping or deleting its
group. Locked-down deployments should use narrower site-specific sudo rules.

## Status, repair and recovery

Ordinary users can inspect public state, service presence, resolution,
connectivity and the PAM stack. Run diagnostics with sudo for the actual
machine credential test, SSSD configuration, service and sudo checks.

```sh
sudo bluemess-domain status
sudo bluemess-domain test --user testuser --sanitized
sudo bluemess-domain repair
```

Normal output may identify local infrastructure. Sanitized diagnostics omit
domain and controller names. Review even sanitized text before sharing.
Logs, keytabs, caches and configuration backups stay local. Never post raw
logs or credentials. Exit codes are 0 for successful applicable checks,
1 for missing privileges or cancellation, 2 for arguments, 3 for missing
configuration or local failures, 4 for network or time failures, 5 for AD
or credential failures, 6 for conflicts or partial state, and 130 for
interruption. A limited check cannot attest membership.

| Symptom | Local checks and action |
| --- | --- |
| Missing SRV records or unresolved controller | Inspect the DNS suffix, VPN routes and resolver. Query the two SRV names with `dig`. |
| LDAP or KDC unreachable | Check the reported service and controller with the network administrator. Keep firewall policy intact. |
| Join denied | Check delegated object rights, existing computer name, password and time. |
| Machine verification fails | Inspect `sudo adcli testjoin`, keytab permissions and the computer object locally. Repair never resets credentials. |
| Missing user or group | Check `id testuser@ad.example.test`, `getent passwd testuser@ad.example.test` and `getent group 'domain admins@ad.example.test'`. Look for ID and short-name conflicts. |
| Login denied after successful lookup | Check `sssctl config-check`, local SSSD logs, GPO permissions, the optional group filter and common-account. Do not disable policy enforcement. |
| Desktop or home missing | Inspect `/etc/skel`, ownership, common-session, elogind and `bluemess-session-check`. |
| Local file changed | Compare managed files with protected state. Preserve site edits and reconcile ownership before rerunning repair. |

The locked, root-only directory `/var/lib/blue-mess/domain` contains
`before.json` with the pre-install NSS and PAM files and `state.json`
with the phase and expected managed content. The backup remains until the
next enrollment. It contains no copy of the keytab. File updates are staged
and renamed. Repair can replace missing managed files, fix modes, refresh
NSS and PAM, register and restart SSSD, and revalidate sudo grants. It
declines foreign changes. It offers local cleanup after an interrupted join
or leave. Check remote state separately, especially after interruption during
a computer-account operation.

Keep an independent local administrator session open. If login breaks,
use that shell or a trusted rescue environment with the installed root
mounted and a chroot. Blue Mess normally locks the root password.
From the installed root, check `visudo -c` and verify `pam_unix.so` in
the common stacks. If emergency disconnection is necessary, run
`pam-auth-update --disable bme-domain sss`, check that Unix and elogind
remain enabled and verify `files` still leads passwd and group. Compare
only the affected files against `before.json` if automatic profile updates
are declined. Avoid a forced PAM rewrite or wholesale restore over later
edits. Test a new local login and sudo before closing the rescue shell.
Then use repair or local-only leave as appropriate.

## Leaving

```sh
sudo bluemess-domain leave --user joiner
sudo bluemess-domain leave --local-only
```

Choose one command. Normal leave verifies membership before requesting
confirmation and deletion rights. An unsuccessful deletion retains local
integration. Local-only cleanup does not contact a controller for deletion.
Arrange removal of the remote object separately. Both paths preserve user
homes, packages, local accounts, other providers and unrelated sudo rules.
Use a local session and log out domain users first. Removal clears the
managed keytab and this domain's SSSD credential databases.

## Verification before deployment

Run `build/check.sh` in the documented builder. Its fixtures use simulated
AD and services and a disposable Debian PAM root when available. Run
`docker run --rm --privileged -v "$PWD:/src" bme-builder build/check-domain.sh`
for the separate signed snapshot package test. It checks dependency
coexistence, the vendor diversion, SSSD configuration, PAM and visudo
inside a disposable root. It then provisions a separate temporary Samba
DC and exercises a real adcli join, SSSD identity lookup, PAM, first home,
sudo authorization and removal on a network with only test interfaces.
The two chroots share the same kernel clock. The test starts SSSD directly
and substitutes the workstation and clock checks. Temporary credentials
stay in the isolated lab and the controller is never installed on the client.
Only fixed test milestones and failure categories are printed.

For acceptance use disposable VMs on a private virtual switch isolated from
production. Provision an independent Samba AD DC for `ad.example.test` with
AD DNS, synchronized clocks, a delegated joiner, two ordinary users and a
dedicated admin group. Use a second DC for failover. Repeat on Microsoft AD
where available. Use freshly generated lab credentials only at interactive
prompts. Never bridge this test to a developer network.

1. Install Blue Mess offline using the repository VM workflow. Check PID 1,
   local sudo, desktop login and absence of SSSD before attaching the lab NIC.
2. Test missing SRV records, unreachable controllers, blocked LDAP, clock
   skew, rejected credentials and insufficient rights. Check local access
   after every failure. Restore the lab conditions and enroll.
3. Exercise qualified login from agetty and SDDM, home ownership, desktop
   defaults, logout, per-user settings, SSH if installed and reboot. Test
   explicit GPO denial. Check that the selected group alone receives sudo.
4. Prime the cache, isolate the client, test cached and local login and
   reconnection. Stop one lab DC, exercise failover and restart SSSD.
   Check account password renewal over the configured interval.
5. Exercise repair, revoke sudo, leave online, rejoin with short names,
   exercise collisions and local-only removal. Confirm that user files and
   local administrators survive. Verify the remote object separately.

## References

- Debian Sid [SSSD AD](https://packages.debian.org/sid/sssd-ad),
  [common files](https://packages.debian.org/sid/amd64/sssd-common/filelist)
  and [tools](https://packages.debian.org/sid/sssd-tools)
- [adcli commands and delegation](https://manpages.debian.org/unstable/adcli/adcli.8.en.html)
- [SSSD AD provider and GPO](https://manpages.debian.org/unstable/sssd-ad/sssd-ad.5.en.html)
- [Debian PAM profiles](https://manpages.debian.org/unstable/libpam-runtime/pam-auth-update.8.en.html)
- [sudoers group syntax](https://manpages.debian.org/unstable/sudo/sudoers.5.en.html)
