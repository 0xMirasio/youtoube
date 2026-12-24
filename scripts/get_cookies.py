#!/usr/bin/env python3
"""Export the youtube.com cookies of the local Firefox profile to a cookies.txt file.

Usage: get_cookies.py [--vps]   (--vps also installs the file on the server)
Cookie values are never printed. Private windows are not saved to disk, so they cannot be read.
"""
import glob, os, shutil, sqlite3, subprocess, sys, tempfile
from pathlib import Path

PROFILES = ["~/.mozilla/firefox/*", "~/snap/firefox/common/.mozilla/firefox/*",
            "/mnt/c/Users/*/AppData/Roaming/Mozilla/Firefox/Profiles/*"]
OUTPUT = Path(__file__).resolve().parent.parent / "data" / "youtube_cookies.txt"
REMOTE = "/opt/youtoube/data/youtube_cookies.txt"


def read(profile):
    with tempfile.TemporaryDirectory() as tmp:  # work on a copy: Firefox locks the database
        for name in ("cookies.sqlite", "cookies.sqlite-wal"):
            if os.path.exists(f"{profile}/{name}"):
                shutil.copy(f"{profile}/{name}", tmp)
        con = sqlite3.connect(f"{tmp}/cookies.sqlite")
        rows = con.execute("SELECT host, path, isSecure, expiry, name, value FROM moz_cookies "
                           "WHERE (host='youtube.com' OR host LIKE '%.youtube.com') AND originAttributes=''").fetchall()
        con.close()
    return rows


def signed_in(rows):
    return any(r[4] == "LOGIN_INFO" for r in rows)


found = [read(p) for pattern in PROFILES for p in glob.glob(os.path.expanduser(pattern))
         if os.path.exists(f"{p}/cookies.sqlite")]
rows = max(found, key=lambda r: (signed_in(r), len(r)), default=[])
if not rows:
    sys.exit("No youtube.com cookie found in Firefox")

lines = ["# Netscape HTTP Cookie File"]
for host, path, secure, expiry, name, value in rows:
    expiry = expiry // 1000 if expiry > 10**11 else expiry  # recent Firefox stores milliseconds
    lines.append("\t".join([host, "TRUE" if host.startswith(".") else "FALSE", path,
                            "TRUE" if secure else "FALSE", str(expiry), name, value]))
text = "\n".join(lines) + "\n"
print(f"{len(rows)} cookies, signed in: {signed_in(rows)}")

if "--vps" in sys.argv:
    subprocess.run(["ssh", "-o", "BatchMode=yes", "vps", f"umask 077; cat > {REMOTE}"], input=text.encode(), check=True)
    print(f"installed on vps:{REMOTE}")
else:
    OUTPUT.parent.mkdir(exist_ok=True)
    fd = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(text)
    print(f"written to {OUTPUT}")
