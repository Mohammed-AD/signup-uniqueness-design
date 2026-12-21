# Username/Email Uniqueness at 10 Billion Accounts

## 1. Problem Statement
Check during signup whether a username or email is taken, in milliseconds,
and guarantee that two users never get the same one.

## 2. Requirements
### Functional
- Check availability of a username or email.
- Create an account with a unique username and email.

### Non-functional
- Uniqueness is strict, even under concurrent requests.
- Availability check p99 latency under 50 ms.
- Signup stays correct if the cache fails.

## 3. Assumptions and Scale Estimates
- Existing accounts: 10 billion
- New signups: 10 million/day, about 116/s (peak 10x: about 1,200/s)
- Availability checks: 10 per signup, about 1,200/s (peak: about 12,000/s)
- Lookup rows: 20 billion (usernames + emails)
- Storage: 20 billion x 200 bytes = 4 TB (12 TB with 3 replicas),
  excluding account profile data
- Bloom filter: 20 billion entries at 1% false positives = about 24 GB,
  split across several nodes

## 4. High-Level Architecture

```mermaid
flowchart TD
    U[User] --> LB[Load Balancer]
    LB --> API[Signup API]
    API --> BF[(Redis Bloom Filter)]
    API --> DB[(Sharded Database)]
```

- Bloom filter says "not present": show "available".
- Bloom filter says "maybe present": check the database.
- The database makes the final decision at signup.

### Deleted accounts
A deleted username stays reserved for 90 days to prevent impersonation.
After that, anyone can claim it.

## 5. Data Model and Sharding

```sql
CREATE TABLE usernames (
    username    TEXT PRIMARY KEY,  -- lowercased by the API
    account_id  UUID NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('PENDING','ACTIVE','DELETED')),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- The emails table has the same structure.
```

- Shard key: hash(username) for usernames, hash(email) for emails.
- The same name always goes to the same shard, so the
  PRIMARY KEY guarantees global uniqueness.
- 1,024 logical shards on 16 primary servers, each with 2 replicas.
- Adding servers means moving logical shards, without changing the hash.
- Signup writes and confirmation checks go to the primary,
  because replicas can lag.

### Why Sharded PostgreSQL
Simple and strict uniqueness. The trade-off is that we must
manage routing, resharding and failover ourselves. DynamoDB would
reduce that work but ties the design to AWS.

## 6. Username Suggestions
If a username is taken, generate about 10 variations (number or
underscore suffixes), check them in the Bloom filter and show 3
that are not present. These are hints; signup makes the final check.

## 7. Failure Handling
| Failure | Handling |
|---|---|
| Server crashes while PENDING | A cleanup job checks entries older than 5 minutes: activate if the account exists, otherwise delete |
| Slow server finishes after expiry | Activate only if the row is still PENDING with the same account_id, otherwise fail the signup |
| Email is taken after username is reserved | Release the username and return an error |
| Redis is down | Check the database directly and rate limit checks to protect it |
| Bloom filter misses a name | The database constraint still rejects the duplicate |
| Database primary fails | Promote a synchronous replica; that shard's signups pause briefly |

## 8. Prototype Results
- Race test: 100 concurrent clients, same username:
  1 x 201 Created, 99 x 409 Conflict.
- Limitation: single PostgreSQL instance, so sharding and the
  PENDING flow are not tested.