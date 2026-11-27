# Security policy

Please report vulnerabilities privately through GitHub's "Report a vulnerability" button
(Security tab → Advisories), not in public issues. Expect a first answer within 7 days.

Supported versions: the latest release on `main`.

Scope notes: `lowlat-probe` runs in user mode, opens capture devices through Windows APIs and
writes result files. It does not install drivers or change system settings.
