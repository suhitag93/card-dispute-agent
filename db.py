"""Shared Snowflake connection helper.

Reads settings from a .env file (see .env.example). Two ways to connect:
  1. SNOWFLAKE_CONNECTION_NAME -> a named connection in ~/.snowflake/connections.toml
  2. SNOWFLAKE_ACCOUNT / SNOWFLAKE_USER / ... environment variables
"""
import os

import snowflake.connector
from dotenv import load_dotenv

load_dotenv()

DATABASE = "DISPUTE_AGENT"
SCHEMA = "CORE"

_ENV_KEYS = ["account", "user", "password", "authenticator", "role", "warehouse",
             "private_key_file", "token"]


def get_connection(use_db: bool = True):
    """Open a Snowflake connection. use_db=False is for the very first run,
    before DISPUTE_AGENT exists."""
    extra = {"database": DATABASE, "schema": SCHEMA} if use_db else {}
    name = os.getenv("SNOWFLAKE_CONNECTION_NAME")
    if name:
        return snowflake.connector.connect(connection_name=name, **extra)
    params = {k: os.getenv(f"SNOWFLAKE_{k.upper()}") for k in _ENV_KEYS}
    params = {k: v for k, v in params.items() if v}
    if "account" not in params:
        raise RuntimeError("No Snowflake settings found. Copy .env.example to .env and fill it in.")
    if params.get("authenticator") == "username_password_mfa":
        params["client_request_mfa_token"] = True   # approve the MFA push once, then it's cached
    if params.get("authenticator") == "externalbrowser":
        params["client_store_temporary_credential"] = True  # sign in once; token cached in Keychain
        params.pop("password", None)
    return snowflake.connector.connect(**params, **extra)
