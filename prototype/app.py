import uuid

import psycopg
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

DSN = "host=127.0.0.1 port=5432 dbname=signup user=postgres password=devpassword"
app = FastAPI()


class Signup(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    email: str = Field(min_length=3, max_length=254)


@app.post("/signup", status_code=201)
def signup(data: Signup):
    username = data.username.strip().lower()
    email = data.email.strip().lower()
    account_id = uuid.uuid4()
    try:
        # One transaction: all three inserts succeed or none do
        with psycopg.connect(DSN) as conn:
            conn.execute("INSERT INTO accounts (account_id) VALUES (%s)", (account_id,))
            conn.execute(
                "INSERT INTO usernames (username, account_id, status) VALUES (%s, %s, 'ACTIVE')",
                (username, account_id))
            conn.execute(
                "INSERT INTO emails (email, account_id, status) VALUES (%s, %s, 'ACTIVE')",
                (email, account_id))
    except psycopg.errors.UniqueViolation as e:
        field = "username" if e.diag.table_name == "usernames" else "email"
        raise HTTPException(409, f"{field} already taken")
    return {"account_id": str(account_id)}