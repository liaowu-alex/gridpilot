"""Provision password-based demo accounts locally. No alternate session or login routes."""

import os
import secrets
import stat

from werkzeug.security import generate_password_hash


def provision_passwords(con, path):
    """Migrate only passwordless, known demo rows inside the bootstrap transaction."""
    rows = con.execute(
        "SELECT id, username, email FROM accounts "
        "WHERE password_hash='' AND (id=1 OR demo_seed IN (1,2,3)) ORDER BY id"
    ).fetchall()
    if not rows:
        return
    lines = []
    for uid, username, email in rows:
        password = secrets.token_urlsafe(18)
        con.execute(
            "UPDATE accounts SET password_hash=?, version=version+1 WHERE id=?",
            (generate_password_hash(password), uid),
        )
        lines.append(f"{username}\t{email or ''}\t{password}\n")

    # Never import passwords from disk. A removed handout must not reset a password.
    # Append only when a later upgrade adds another passwordless example.
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as output:
        fd = output.fileno()
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
        ):
            raise RuntimeError("测试账号文件必须是当前用户的本地普通文件")
        os.fchmod(fd, 0o600)
        if not info.st_size:
            output.write("用户名\t邮箱\t初始密码\n")
        output.writelines(lines)
        output.flush()
        os.fsync(fd)
