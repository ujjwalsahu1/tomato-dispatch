"""Start a single API worker with writable storage on a freshly mounted volume."""
import os
from pathlib import Path


def main():
    if os.geteuid() == 0:
        import pwd
        user = pwd.getpwnam("tomato")
        # A volume mounted at runtime can replace the directory from the image.
        # Only change the dedicated mount point, never its contents recursively.
        data = Path("/data")
        if data.is_symlink():
            raise RuntimeError("Unexpected data mount")
        data.mkdir(exist_ok=True)
        os.chown(data, user.pw_uid, user.pw_gid, follow_symlinks=False)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    os.umask(0o077)
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")),
                access_log=False, server_header=False)


if __name__ == "__main__":
    main()
