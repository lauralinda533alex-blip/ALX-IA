from fastapi import Header, HTTPException

from .config import ALLOWED_EMAILS
from .supabase_client import get_user


def current_user(authorization: str = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sem autenticação")
    token = authorization.split(" ", 1)[1]
    try:
        user = get_user(token)
    except Exception:
        raise HTTPException(401, "Token inválido")
    if not user:
        raise HTTPException(401, "Token inválido")
    if ALLOWED_EMAILS and (user.email or "").lower() not in ALLOWED_EMAILS:
        raise HTTPException(403, "Utilizador não autorizado")
    return user
