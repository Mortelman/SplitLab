CREATE TABLE IF NOT EXISTS authors (
    login text PRIMARY KEY,
    password_hash text NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    digest text PRIMARY KEY,
    author text NOT NULL REFERENCES authors,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    id text PRIMARY KEY,
    owner text NOT NULL REFERENCES authors,
    origin text NOT NULL,
    path text NOT NULL,
    connected_at timestamptz,
    UNIQUE (owner, origin, path),
    UNIQUE (id, owner)
);
CREATE TABLE IF NOT EXISTS experiments (
    id uuid PRIMARY KEY,
    project text NOT NULL,
    owner text NOT NULL,
    FOREIGN KEY (project, owner) REFERENCES projects(id, owner),
    selector text NOT NULL,
    change jsonb NOT NULL,
    baseline float8 NOT NULL,
    delta float8 NOT NULL,
    days integer NOT NULL,
    target bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    stopped_at timestamptz,
    reason text,
    final jsonb
);
CREATE UNIQUE INDEX IF NOT EXISTS one_recruiting ON experiments(owner)
    WHERE started_at IS NOT NULL AND stopped_at IS NULL;
CREATE TABLE IF NOT EXISTS assignments (
    experiment_id uuid REFERENCES experiments,
    visitor_id uuid,
    variant char(1) NOT NULL CHECK (variant IN ('A','B')),
    assigned_at timestamptz NOT NULL DEFAULT now(),
    joined_at timestamptz,
    PRIMARY KEY (experiment_id,visitor_id)
);
CREATE TABLE IF NOT EXISTS events (
    event_id uuid PRIMARY KEY,
    experiment_id uuid NOT NULL,
    visitor_id uuid NOT NULL,
    FOREIGN KEY (experiment_id,visitor_id) REFERENCES assignments,
    kind text NOT NULL CHECK (kind IN ('join','click')),
    occurred_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS clicks ON events(experiment_id,visitor_id,occurred_at) WHERE kind='click';
CREATE TABLE IF NOT EXISTS diagnostics (
    experiment_id uuid REFERENCES experiments,
    issue text,
    PRIMARY KEY (experiment_id,issue)
);
