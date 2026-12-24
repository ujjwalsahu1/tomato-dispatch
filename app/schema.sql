CREATE TABLE IF NOT EXISTS actors(
    pk INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('restaurant','customer','rider','admin')),
    lat REAL NOT NULL, lng REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS slots(
    rider_id TEXT REFERENCES actors(id) NOT NULL, number INTEGER NOT NULL CHECK(number>0),
    PRIMARY KEY(rider_id,number)
);
CREATE TABLE IF NOT EXISTS positions(
    pk INTEGER PRIMARY KEY REFERENCES actors(pk), lat REAL NOT NULL, lng REAL NOT NULL,
    seen_at REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS geo USING rtree(pk, min_lat, max_lat, min_lng, max_lng);
CREATE TABLE IF NOT EXISTS orders(
    id TEXT PRIMARY KEY, customer_id TEXT NOT NULL REFERENCES actors(id),
    restaurant_id TEXT NOT NULL REFERENCES actors(id), rider_id TEXT REFERENCES actors(id),
    lat REAL NOT NULL, lng REAL NOT NULL, total INTEGER NOT NULL CHECK(total>0),
    idem TEXT NOT NULL, fingerprint TEXT NOT NULL, items TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN
      ('PLACED','ACCEPTED','READY','PICKED_UP','DELIVERED','CANCELLED')),
    paid INTEGER NOT NULL DEFAULT 0 CHECK(paid IN (0,1)),
    created_at REAL NOT NULL, stage_at REAL NOT NULL, assigned_at REAL,
    UNIQUE(customer_id,idem),
    CHECK(status IN ('PLACED','CANCELLED') OR paid=1),
    CHECK(status NOT IN ('PICKED_UP','DELIVERED') OR rider_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS stages ON orders(status,stage_at);
CREATE TABLE IF NOT EXISTS payments(
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL UNIQUE REFERENCES orders(id),
    amount INTEGER NOT NULL, paid_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs(
    order_id TEXT PRIMARY KEY REFERENCES orders(id), due_at REAL NOT NULL,
    round INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS due ON jobs(due_at);
CREATE TABLE IF NOT EXISTS offers(
    id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    rider_id TEXT NOT NULL, slot INTEGER NOT NULL, round INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('PENDING','ACCEPTED','EXPIRED','DONE','CANCELLED')),
    created_at REAL NOT NULL, expires_at REAL NOT NULL,
    FOREIGN KEY(rider_id,slot) REFERENCES slots(rider_id,number)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_order ON offers(order_id)
    WHERE state IN ('PENDING','ACCEPTED');
CREATE UNIQUE INDEX IF NOT EXISTS active_slot ON offers(rider_id,slot)
    WHERE state IN ('PENDING','ACCEPTED');
CREATE INDEX IF NOT EXISTS inbox ON offers(rider_id,state,expires_at);
CREATE INDEX IF NOT EXISTS attempts ON offers(order_id,round,rider_id);
CREATE TABLE IF NOT EXISTS events(
    seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    kind TEXT NOT NULL, at REAL NOT NULL, rider_id TEXT
);
CREATE INDEX IF NOT EXISTS history ON events(order_id,seq);
CREATE UNIQUE INDEX IF NOT EXISTS one_assignment_ever ON events(order_id)
    WHERE kind='ASSIGNED';
CREATE TABLE IF NOT EXISTS limits(
    subject TEXT PRIMARY KEY, window INTEGER NOT NULL, hits INTEGER NOT NULL
);

-- Each web walkthrough has one restaurant, one rider and one customer.
-- API evaluation actors never enter these groups.
CREATE TABLE IF NOT EXISTS demo_sessions(
    customer TEXT PRIMARY KEY REFERENCES actors(id),
    restaurant TEXT UNIQUE NOT NULL REFERENCES actors(id),
    rider TEXT UNIQUE NOT NULL REFERENCES actors(id),
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS demo_trips(
    order_id TEXT PRIMARY KEY REFERENCES orders(id),
    automatic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS customer_orders ON orders(customer_id, created_at DESC);
