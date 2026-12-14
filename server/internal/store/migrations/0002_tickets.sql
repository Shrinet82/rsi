-- Milestone 3: areas, tickets, links, comments and the activity log (product_design.md Draft 3 section 5).
CREATE TABLE areas (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,          -- renameable: learning data keys by area id
  description TEXT NOT NULL DEFAULT '',
  default_assignee_id INTEGER REFERENCES users(id),
  archived INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE tickets (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  body TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'blocked', 'done', 'wont_do')),
  area_id INTEGER REFERENCES areas(id),
  priority TEXT CHECK (priority IN ('P1', 'P2', 'P3')),
  assignee_id INTEGER REFERENCES users(id),
  reporter_id INTEGER NOT NULL REFERENCES users(id),
  source TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web')),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX tickets_assignee ON tickets(assignee_id, status);
CREATE INDEX tickets_area ON tickets(area_id, status);
CREATE INDEX tickets_updated ON tickets(updated_at);

CREATE TABLE ticket_links (
  from_id INTEGER NOT NULL REFERENCES tickets(id),
  to_id INTEGER NOT NULL REFERENCES tickets(id),
  kind TEXT NOT NULL CHECK (kind IN ('relates', 'blocks', 'duplicates', 'parent_of')),
  created_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  PRIMARY KEY (from_id, to_id, kind),
  CHECK (from_id != to_id)
);
CREATE INDEX ticket_links_to ON ticket_links(to_id);

CREATE TABLE comments (
  id INTEGER PRIMARY KEY,
  ticket_id INTEGER NOT NULL REFERENCES tickets(id),
  author_id INTEGER REFERENCES users(id),
  is_agent INTEGER NOT NULL DEFAULT 0,
  body TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX comments_ticket ON comments(ticket_id, id);

CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  ticket_id INTEGER REFERENCES tickets(id),
  actor_id INTEGER,
  actor_kind TEXT NOT NULL CHECK (actor_kind IN ('user', 'agent', 'system')),
  kind TEXT NOT NULL,
  field TEXT,
  old TEXT,
  new TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX events_ticket ON events(ticket_id, id);
