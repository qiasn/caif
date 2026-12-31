"""Local owner password for the unified server, independent of the K1 token."""
from getpass import getpass
from pathlib import Path
import os
import stat


def check_directory(path):
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("The owner password directory must be private and owner-controlled.")


def read_password(path):
    check_directory(path)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError("The owner password must be a regular private file with mode 0600.")
        raw = handle.read(1025)
    if len(raw) > 1024:
        raise ValueError("Owner password file is too long.")
    password = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    validate(password)
    return password


def validate(password):
    if len(password) < 12 or len(password.encode("utf-8")) > 1022 or any(c in password for c in "\r\n\0"):
        raise ValueError("Use one line with at least 12 characters and at most 1022 UTF-8 bytes.")


def setup_password(path):
    check_directory(path)
    password = getpass("BAI owner password: ")
    validate(password)
    if password != getpass("Confirm BAI owner password: "):
        raise ValueError("The two entries differ.")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as handle:
        handle.write(password.encode("utf-8") + b"\n")
        handle.flush()
        os.fsync(handle.fileno())


def load_password(path):
    try:
        path.lstat()
    except FileNotFoundError:
        password = getpass("Set a local BAI owner phrase: ")
        validate(password)
        return password
    return read_password(path)
