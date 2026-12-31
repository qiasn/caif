"""Local admin capability. GUI navigation is independent of permission checks."""
import hmac
import os
from pathlib import Path
import secrets
import stat

ADVISOR_OPERATIONS = frozenset({"run","run_first","run_research","score","save"})


def token_path(library):
    p=Path(library)
    return p.with_name(p.name+".admin-token")


def admin_token(library):
    path=token_path(library)
    try:
        fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd,"w") as output:
            output.write(secrets.token_urlsafe(32)+"\n")
    return read_admin_token(library)


def has_admin(headers,expected):
    supplied=headers.get_all("X-K1-Admin",[])
    return len(supplied)==1 and supplied[0].isascii() and hmac.compare_digest(supplied[0],expected)


def read_admin_token(library):
    fd=os.open(token_path(library),os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd) as source:
        info=os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("Admin key must be an owner-only file.")
        value=source.read(128).strip()
    if len(value)!=43 or not value.isascii():
        raise ValueError("Invalid admin key file.")
    return value


def reset_admin_token(library):
    from tempfile import NamedTemporaryFile
    path=token_path(library)
    if path.exists() or path.is_symlink():
        read_admin_token(library)  # Refuse to replace an unsafe destination.
    with NamedTemporaryFile(dir=path.parent, prefix=".k1-key-", mode="w", delete=False) as out:
        temporary=Path(out.name)
        try:
            os.fchmod(out.fileno(),0o600)
            out.write(secrets.token_urlsafe(32)+"\n")
            out.flush()
            os.fsync(out.fileno())
            os.replace(temporary,path)
        finally:
            temporary.unlink(missing_ok=True)
    return path
