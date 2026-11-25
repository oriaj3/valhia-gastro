"""Servicio de autenticación y hashing seguro de contraseñas para administradores."""

import hashlib
import hmac
import secrets

from sqlmodel import Session, select

from core.db.models import AdminUser

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 200_000


def hash_password(password: str) -> str:
    """Genera un hash PBKDF2-SHA256 con sal aleatoria."""
    salt = secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _ITERATIONS,
    )
    return f"{_ALGORITHM}${_ITERATIONS}${salt}${derived.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    """Verifica una contraseña en texto plano frente a su hash almacenado."""
    try:
        algorithm, iter_str, salt, expected_hex = password_hash.split("$", 3)
        if algorithm != _ALGORITHM:
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return hmac.compare_digest(derived.hex(), expected_hex)


def create_admin_user(session: Session, username: str, password: str) -> AdminUser:
    """Crea un usuario administrador de forma idempotente si no existe."""
    existing = session.exec(
        select(AdminUser).where(AdminUser.username == username)
    ).first()
    if existing is not None:
        return existing

    user = AdminUser(
        username=username,
        password_hash=hash_password(password),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def authenticate_user(session: Session, username: str, password: str) -> AdminUser | None:
    """Valida las credenciales de un administrador y devuelve el usuario o None."""
    user = session.exec(
        select(AdminUser).where(AdminUser.username == username)
    ).first()
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user
