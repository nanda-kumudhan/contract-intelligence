"""Create private local PostgreSQL configuration without printing credentials."""

import os
from pathlib import Path
import secrets

path = Path(__file__).resolve().parent.parent / ".env.db"
password = secrets.token_hex(24)
contents = ("POSTGRES_USER=contract_intelligence\n"
            "POSTGRES_DB=contract_intelligence\n"
            f"POSTGRES_PASSWORD={password}\n"
            f"DATABASE_URL=postgresql+psycopg://contract_intelligence:{password}"
            "@127.0.0.1:55432/contract_intelligence\n")
try:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    print("Existing .env.db preserved; credentials have not been regenerated.")
else:
    with os.fdopen(descriptor, "w") as file:
        file.write(contents)
    print("Created ignored .env.db with mode 0600; credentials have not been printed.")
