"""Script policy for the trusted workbench HTML template.

Only template script tags receive the response nonce. User content is inserted
after that substitution and must never be granted a nonce by HTML rewriting.
"""

import secrets


def new_script_nonce() -> str:
    return secrets.token_urlsafe(24)


def workbench_script_policy(nonce: str) -> str:
    return f"script-src 'self' 'nonce-{nonce}'; object-src 'none'; base-uri 'self'"
