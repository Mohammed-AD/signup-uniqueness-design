import random
import uuid
from contextlib import asynccontextmanager
import psycopg
import redis
from fastapi import FastAPI, HTTPException
from redis.backoff import NoBackoff
from redis.retry import Retry
from typing import Annotated, Literal
from pydantic import BaseModel, StringConstraints

DSN = "host=127.0.0.1 port=5432 dbname=signup user=postgres password=devpassword"
r = redis.Redis(host="127.0.0.1", port=6379, socket_timeout=0.2,
                socket_connect_timeout=0.2, retry=Retry(NoBackoff(), 0))
missed = set()  # values that could not be added to the filter
TABLES = {"username": "usernames", "email": "emails"}


def add_to_filter(field, value):
    try:
        r.execute_command("BF.ADD", f"bf:{field}", value)
    except redis.RedisError:
        missed.add((field, value))  # retry later


def maybe_taken(field, value):
    try:
        for item in list(missed):  # catch up before trusting the filter
            r.execute_command("BF.ADD", f"bf:{item[0]}", item[1])
            missed.discard(item)
        return bool(r.execute_command("BF.EXISTS", f"bf:{field}", value))
    except redis.RedisError:
        return True  # ask the database


def in_database(field, value):
    with psycopg.connect(DSN) as conn:
        query = f"SELECT 1 FROM {TABLES[field]} WHERE {field} = %s"
        return conn.execute(query, (value,)).fetchone() is not None


@asynccontextmanager
async def lifespan(app):
    # Create the filters and load existing rows
    for field, table in TABLES.items():
        try:
            r.execute_command("BF.RESERVE", f"bf:{field}", 0.01, 1_000_000)
        except redis.RedisError:
            pass  # filter already exists
        with psycopg.connect(DSN) as conn:
            for (value,) in conn.execute(f"SELECT {field} FROM {table}"):
                add_to_filter(field, value)
    yield


app = FastAPI(lifespan=lifespan)


class Signup(BaseModel):
    username: Annotated[str, StringConstraints(
        strip_whitespace=True, to_lower=True, min_length=3, max_length=30)]
    email: Annotated[str, StringConstraints(
        strip_whitespace=True, to_lower=True, min_length=3, max_length=254)]


def suggest(name):
    options = {f"{name[:25]}_{random.randint(1, 9999)}" for _ in range(10)}
    return [o for o in options
        if not (maybe_taken("username", o) and in_database("username", o))][:3]


@app.get("/check")
def check(field: Literal["username", "email"], value: str):
    value = value.strip().lower()
    taken = maybe_taken(field, value) and in_database(field, value)
    result = {"available": not taken}
    if taken and field == "username":
        result["suggestions"] = suggest(value)
    return result


@app.post("/signup", status_code=201)
def signup(data: Signup):
    username = data.username.strip().lower()
    email = data.email.strip().lower()
    account_id = uuid.uuid4()
    try:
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
    add_to_filter("username", username)
    add_to_filter("email", email)
    return {"account_id": str(account_id)}