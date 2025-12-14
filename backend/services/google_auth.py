"""
Google OAuth Service
Handles authentication with Google for Gmail and People API access.
"""

import os
# Allow Google to reorder/modify scopes without raising error
os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

import json
from typing import Optional
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from google.auth.transport.requests import Request
from pathlib import Path

from backend.config import (
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    GOOGLE_REDIRECT_URI,
)

# OAuth scopes needed for Gmail and Contacts
SCOPES = [
    "openid",  # Required by Google OAuth
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]

# Token storage path (in production, use encrypted DB storage)
TOKEN_STORAGE_PATH = Path(__file__).parent.parent / "data" / "tokens"
TOKEN_STORAGE_PATH.mkdir(parents=True, exist_ok=True)


def get_oauth_config() -> dict:
    """Get OAuth client configuration."""
    return {
        "web": {
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [GOOGLE_REDIRECT_URI],
        }
    }


def create_auth_flow(state: Optional[str] = None) -> Flow:
    """Create OAuth flow for authorization."""
    flow = Flow.from_client_config(
        get_oauth_config(),
        scopes=SCOPES,
        redirect_uri=GOOGLE_REDIRECT_URI,
    )
    if state:
        flow.state = state
    return flow


def get_authorization_url() -> tuple[str, str]:
    """
    Generate the Google OAuth authorization URL.
    Returns: (authorization_url, state)
    """
    flow = create_auth_flow()
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # Force consent to get refresh token
    )
    return authorization_url, state


def exchange_code_for_tokens(code: str, state: str) -> Credentials:
    """
    Exchange authorization code for access and refresh tokens.
    """
    flow = create_auth_flow(state=state)
    flow.fetch_token(code=code)
    return flow.credentials


def save_user_tokens(user_id: str, credentials: Credentials) -> None:
    """Save user tokens to storage."""
    token_data = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "scopes": list(credentials.scopes) if credentials.scopes else SCOPES,
    }
    token_file = TOKEN_STORAGE_PATH / f"{user_id}.json"
    with open(token_file, "w") as f:
        json.dump(token_data, f)


def load_user_tokens(user_id: str) -> Optional[Credentials]:
    """Load user tokens from storage."""
    token_file = TOKEN_STORAGE_PATH / f"{user_id}.json"
    if not token_file.exists():
        return None
    
    with open(token_file, "r") as f:
        token_data = json.load(f)
    
    credentials = Credentials(
        token=token_data["token"],
        refresh_token=token_data.get("refresh_token"),
        token_uri=token_data["token_uri"],
        client_id=token_data["client_id"],
        client_secret=token_data["client_secret"],
        scopes=token_data.get("scopes", SCOPES),
    )
    
    # Refresh if expired
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        save_user_tokens(user_id, credentials)
    
    return credentials


def get_valid_credentials(user_id: str) -> Optional[Credentials]:
    """Get valid credentials for a user, refreshing if necessary."""
    credentials = load_user_tokens(user_id)
    if not credentials:
        return None
    
    if credentials.expired and credentials.refresh_token:
        try:
            credentials.refresh(Request())
            save_user_tokens(user_id, credentials)
        except Exception:
            return None
    
    return credentials if credentials.valid else None


def delete_user_tokens(user_id: str) -> bool:
    """Delete user tokens (logout)."""
    token_file = TOKEN_STORAGE_PATH / f"{user_id}.json"
    if token_file.exists():
        token_file.unlink()
        return True
    return False

