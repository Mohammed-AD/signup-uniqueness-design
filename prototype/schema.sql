CREATE TABLE accounts (
    account_id  UUID PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE usernames (
    username    TEXT PRIMARY KEY,
    account_id  UUID NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('PENDING','ACTIVE','DELETED')),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE emails (
    email       TEXT PRIMARY KEY,
    account_id  UUID NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('PENDING','ACTIVE','DELETED')),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);