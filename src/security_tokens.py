"""Shared token strength checks for admin and control secrets."""

MIN_TOKEN_LENGTH = 16


def token_is_insecure(token: str | None) -> bool:
    """Reject empty, placeholder, or short tokens (case-insensitive 'change-me')."""
    if not token:
        return True
    if "change-me" in token.lower():
        return True
    return len(token) < MIN_TOKEN_LENGTH
