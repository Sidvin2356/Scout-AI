"""Gmail OAuth 2.0 desktop authentication with minimal `gmail.send` scope."""

from __future__ import annotations

from pathlib import Path
from typing import Any

GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def load_gmail_credentials(
    credentials_path: Path | str,
    token_path: Path | str,
    *,
    interactive: bool = True,
) -> Any:
    """Load, refresh, or interactively acquire Gmail OAuth credentials (send scope only)."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds_file = Path(credentials_path)
    tok_file = Path(token_path)
    scopes = [GMAIL_SEND_SCOPE]

    creds = None
    if tok_file.is_file():
        creds = Credentials.from_authorized_user_file(str(tok_file), scopes)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        tok_file.parent.mkdir(parents=True, exist_ok=True)
        tok_file.write_text(creds.to_json(), encoding="utf-8")
        return creds

    if not interactive:
        raise FileNotFoundError(
            f"Valid Gmail OAuth token not found at {tok_file}. Run OAuth login interactively first."
        )
    if not creds_file.is_file():
        raise FileNotFoundError(
            f"Gmail OAuth client credentials file not found at {creds_file}. "
            "Download a Desktop App OAuth client JSON from Google Cloud Console and place it there."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(creds_file), scopes)
    creds = flow.run_local_server(port=0)
    tok_file.parent.mkdir(parents=True, exist_ok=True)
    tok_file.write_text(creds.to_json(), encoding="utf-8")
    return creds


def build_gmail_service(credentials_path: Path | str, token_path: Path | str) -> Any:
    """Build an authenticated Gmail v1 API client."""
    from googleapiclient.discovery import build

    creds = load_gmail_credentials(credentials_path, token_path, interactive=True)
    return build("gmail", "v1", credentials=creds, cache_discovery=False)
