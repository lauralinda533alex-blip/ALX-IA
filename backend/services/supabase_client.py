from supabase import create_client

from .config import SUPABASE_SERVICE_KEY, SUPABASE_URL

# Cliente com service key: ignora RLS. Por isso TODAS as queries filtram por user_id.
db = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)


def get_user(token: str):
    res = db.auth.get_user(token)
    return res.user if res else None
