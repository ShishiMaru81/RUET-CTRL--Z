"""Prepare the Railway volume before starting the unprivileged API process."""

import os
import sys


def main() -> None:
    mount_path = "/data"
    if os.environ.get("RAILWAY_VOLUME_MOUNT_PATH") != mount_path:
        raise SystemExit("Night Watch requires the Railway volume mounted at /data")

    uid = gid = 10001
    volume = os.open(mount_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(volume, uid, gid)
        os.fchmod(volume, 0o750)
    finally:
        os.close(volume)

    os.setgroups([])
    os.setresgid(gid, gid, gid)
    os.setresuid(uid, uid, uid)
    if os.getresuid() != (uid, uid, uid) or os.getresgid() != (gid, gid, gid):
        raise SystemExit("Night Watch could not drop startup privileges")

    print(f"Night Watch API starting as UID {uid}, GID {gid}")
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])


if __name__ == "__main__":
    main()
