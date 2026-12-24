"""Generate a development key once. Never echo secrets or replace .env."""
import os
import secrets
from pathlib import Path

if __name__ == "__main__":
    template = Path(".env.example").read_text()
    try:
        with os.fdopen(os.open(".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(template.replace("GENERATE_ME", secrets.token_hex(32)))
        print("Created .env for isolated evaluation. Never commit it.")
    except FileExistsError:
        print("Leaving existing .env unchanged.")
