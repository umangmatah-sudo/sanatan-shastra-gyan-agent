"""
One-time local OAuth 2.0 helper to generate YOUTUBE_REFRESH_TOKEN.
Prerequisites:
1. Enable YouTube Data API v3 in Google Cloud Console.
2. Set OAuth consent screen to Production (so refresh tokens do not expire in 7 days).
3. Create an OAuth 2.0 Desktop App client and download it as client_secret.json.
4. Run: python3 get_refresh_token.py
"""

from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]


def main() -> None:
    secret_file = Path("client_secret.json")
    if not secret_file.exists():
        raise FileNotFoundError(
            "Download your OAuth 2.0 Desktop credentials from Google Cloud Console "
            "and save them as client_secret.json in this directory."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(secret_file), SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

    print("\n=== Save these in GitHub Repository Secrets ===")
    print(f"YOUTUBE_CLIENT_ID     : {creds.client_id}")
    print(f"YOUTUBE_CLIENT_SECRET : {creds.client_secret}")
    print(f"YOUTUBE_REFRESH_TOKEN : {creds.refresh_token}")


if __name__ == "__main__":
    main()
