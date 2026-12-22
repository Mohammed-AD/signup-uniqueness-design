# Username/Email Uniqueness at 10 Billion Accounts

System design for checking whether a username or email is taken during
signup, in milliseconds, with no duplicates under concurrent requests.

- Design document: [design.md](design.md)
- AI chat history: [chat-history.html](chat-history.html)
- Prototype: [prototype/](prototype/), single-node, not production code

## What the prototype covers
- POST /signup: inserts account, username and email in one transaction.
  PostgreSQL PRIMARY KEYs reject duplicates.
- GET /check: Redis Bloom filter first, PostgreSQL to confirm.
  Returns suggestions if a username is taken.
- Redis outage handling: falls back to the database.

It does not cover sharding, the PENDING reservation flow, rate
limiting or a circuit breaker. See design.md section 12.

## Requirements
Python 3.13, Docker Desktop (Compose v2)

## Run it
```powershell
cd prototype
docker compose up -d
python -m pip install -r requirements.txt
python -m uvicorn app:app
```

In a second terminal (in `prototype`):

```powershell
python test_race.py
```
Expected: `Counter({409: 99, 201: 1})`

Try the API at http://127.0.0.1:8000/docs

## Redis outage test
```powershell
docker compose stop redis
# call /check and /signup, then:
docker compose start redis
```

## Reset everything
```powershell
docker compose down -v
```
(Needed if you change schema.sql, which only loads on first start.)