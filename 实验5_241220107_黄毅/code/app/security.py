"""口令散列与会话令牌（沿用实验三的实现思路，纯标准库）。"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 120_000
_SALT_BYTES = 16
_TOKEN_BYTES = 32


def hash_password(password: str) -> str:
    """生成口令密文：算法$轮数$盐$散列。"""
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                 _ITERATIONS)
    return f"{_ALGORITHM}${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验口令；格式不合法或散列不符都返回 False。"""
    parts = stored.split("$")
    if len(parts) != 4 or parts[0] != _ALGORITHM:
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                 iterations)
    return hmac.compare_digest(digest.hex(), parts[3])


def new_token() -> str:
    """登录令牌：32 字节随机值的无填充 Base64URL（43 个字符）。"""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def token_digest(token: str) -> str:
    """令牌只保存散列，数据库被读走也无法直接冒用会话。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bootstrap_token_matches(presented: str, expected: str | None) -> bool:
    """常量时间核对初始化令牌；未配置时一律不通过。"""
    if not expected or not presented:
        return False
    return hmac.compare_digest(presented.encode("utf-8"),
                               expected.encode("utf-8"))
