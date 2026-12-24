"""Operator-only command to mint an expiring admin token locally."""
from app.auth import token
from app.config import validate
from app.db import init, transaction, uid

if __name__ == "__main__":
    validate()
    init()
    subject = uid()
    with transaction(True) as db:
        db.execute("INSERT INTO actors(id,role,lat,lng) VALUES(?,'admin',0,0)", (subject,))
    print(token(subject, "admin"))
