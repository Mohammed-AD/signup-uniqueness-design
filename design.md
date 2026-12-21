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