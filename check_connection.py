"""Quick test: can we reach Snowflake with the settings in .env?"""
from db import get_connection

conn = get_connection(use_db=False)
account, user, role, wh, region = conn.cursor().execute(
    "SELECT CURRENT_ACCOUNT(), CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_REGION()"
).fetchone()
print(f"Connected: account={account} user={user} role={role} warehouse={wh} region={region}")
if not wh:
    print("No warehouse is active. Set SNOWFLAKE_WAREHOUSE in .env (trial accounts have COMPUTE_WH).")
conn.close()
