"""Supabase Storage, PostgreSQL, pgvector, and Auth service package."""

from services.supabase.auth import (
    ACTIVE_USER_ID,
    AuthenticatedUser,
    ensure_user_profile,
    get_active_user_id,
    get_current_user,
    login_with_email,
    require_user_id,
    signup_with_email,
    verify_supabase_token,
)
from services.supabase.client import (
    close_pg_pool,
    get_pg_pool,
    get_storage_bucket,
    get_supabase_admin_client,
    get_supabase_anon_client,
    is_supabase_auth_configured,
    is_supabase_configured,
    validate_supabase_configuration,
)
from services.supabase.storage import SupabaseStorageService, supabase_storage

__all__ = [
    "ACTIVE_USER_ID",
    "AuthenticatedUser",
    "SupabaseStorageService",
    "close_pg_pool",
    "ensure_user_profile",
    "get_active_user_id",
    "get_current_user",
    "get_pg_pool",
    "get_storage_bucket",
    "get_supabase_admin_client",
    "get_supabase_anon_client",
    "is_supabase_auth_configured",
    "is_supabase_configured",
    "login_with_email",
    "require_user_id",
    "signup_with_email",
    "supabase_storage",
    "validate_supabase_configuration",
    "verify_supabase_token",
]
