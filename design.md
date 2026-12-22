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

A cleanup job deletes rows with status DELETED and updated_at older
than 90 days, which frees the name. Until then the PRIMARY KEY blocks it.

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
If a username is taken, generate about 10 variations (number suffixes).
A variation is dropped if the Bloom filter says "maybe present" and the
database confirms it exists. Show 3 that remain. These are hints;
signup makes the final check.

## 7. Failure Handling
| Failure | Handling |
|---|---|
| Server crashes while PENDING | A cleanup job checks entries older than 5 minutes: activate if the account exists, otherwise delete |
| Slow server finishes after expiry | Activate only if the row is still PENDING with the same account_id, otherwise fail the signup |
| Email is taken after username is reserved | Release the username and return an error |
| Redis is down | Check the database directly and rate limit checks to protect it (rate limiting not built in the prototype) |
| Bloom filter misses a name | The database constraint still rejects the duplicate |
| Database primary fails | Promote a synchronous replica; that shard's signups pause briefly |

## 8. Prototype Results
- Race test: 100 concurrent clients, same username:
  1 x 201 Created, 99 x 409 Conflict.
- Limitation: single PostgreSQL instance, so sharding and the
  PENDING flow are not tested.
- Bloom filter, /check and suggestions were tested manually through
  the API. Redis outage results are in the findings below.
- Normal-path /check latency (Redis up) was not measured, so the
  50 ms p99 target is unverified.

### Findings from the Redis outage test
Before the fix: /check took 5.1 s, suggestions were empty, and a name
created during the outage showed as available afterwards.

Changes: disabled Redis client retries, verified suggestions in the
database, and replayed missed filter writes after Redis returned.

After the fix (single run on a laptop, Redis stopped):
- /check: about 240 ms (target 50 ms is not met during an outage;
  the remaining delay is the 0.2 s Redis connect timeout)
- Suggestions: 3 returned
- Signup: works; a name created during the outage showed as taken
  after Redis restarted

Limitations:
- Missed writes are held in one server's memory and are lost if that
  server restarts. Production should feed the filter from the database
  change log.
- A circuit breaker (skip Redis for ~30 s after repeated failures)
  would remove the timeout delay. Not implemented.
- Rate limiting of /check during an outage is not implemented.

## 9. API Design

| Endpoint | Purpose | Responses |
|---|---|---|
| GET /check?field=username\|email&value=... | Availability hint | 200 `{available, suggestions?}` |
| POST /signup `{username, email}` | Create account | 201 `{account_id}`, 409 name taken |

- Names are trimmed and lowercased before any check.
- /check is a hint only. Another user can take the name before
  signup, so /signup always has the final say through the database.
- Production would also need: rate limits on /check (stops
  username enumeration), email verification, and idempotency keys
  so a retried signup does not create two accounts.

## 10. Trade-offs and Alternatives

### Bloom filter false positive rate (1% vs 10%)
A Bloom filter never gives a false "not present", but it can give a false
"maybe present". A higher false positive rate means a smaller filter but
more database lookups.

| | 1% | 10% |
|---|---|---|
| Memory for 20 billion entries (approx.) | about 24 GB | about 12 GB |
| Free names sent to the database | about 1 in 100 | about 1 in 10 |

Decision: 1%. The extra memory is small compared with the 4 TB lookup
data, and it keeps most /check requests off the database.

### Database: sharded PostgreSQL vs DynamoDB
Chosen: sharded PostgreSQL. A PRIMARY KEY gives simple, strict
uniqueness. The cost is that we manage routing, resharding and failover.
DynamoDB would reduce that work but ties the design to AWS.

### Bloom filter vs checking the database every time
Checking only the database is simpler and always correct, but at peak
(about 12,000 checks/s) it adds read load and latency. The filter
answers most "available" cases from memory. It is an optimization only:
the database still decides at signup.

### Deleted usernames
A 90-day cooldown prevents impersonation, but names stay unavailable
longer. A standard Bloom filter cannot remove entries, so deleted names
stay "maybe present" and the database decides.

## 11. Limitations and Future Work

### Not tested in the prototype
- Sharding: the prototype uses one PostgreSQL instance. Cross-shard
  signup (username and email on different shards) and the PENDING
  reservation flow are designed but not built.
- Scale: tested with about 100 concurrent requests, not 10 billion rows.
- Normal-path latency and p99 were not measured.
- Rate limiting on /check and email verification.

### Known weaknesses
- During a Redis outage, /check took about 240 ms (target 50 ms) because
  of the connect timeout.
- Missed Bloom filter writes are kept in one server's memory and are
  lost if it restarts.
- The filter cannot delete names, so it fills with old entries over time.

### Future work
- Circuit breaker: skip Redis for about 30 s after repeated failures.
- Feed the Bloom filter from the database change log (for example CDC).
- Rebuild the filter periodically from the database.
- Load test with a realistic data size and measure p99 latency.
- Rate limit /check to stop username enumeration.