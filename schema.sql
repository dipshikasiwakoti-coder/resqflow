CREATE TABLE IF NOT EXISTS organizations (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Verified', 'Rejected'))
);

CREATE TABLE IF NOT EXISTS donations (
    id INTEGER PRIMARY KEY,
    donor_name TEXT NOT NULL,
    phone TEXT,
    category TEXT NOT NULL
        CHECK (category IN ('money', 'clothes', 'food', 'medicine', 'shelter', 'hygiene', 'other')),
    item TEXT,
    quantity REAL CHECK (quantity > 0),   -- rupees if money
    unit TEXT,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Confirmed', 'Received')),
    donated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    organization_id INTEGER NOT NULL REFERENCES organizations(id),
    ward TEXT NOT NULL,
    category TEXT NOT NULL,
    item TEXT NOT NULL,
    quantity REAL NOT NULL CHECK (quantity > 0),
    unit TEXT NOT NULL,
    families INTEGER NOT NULL CHECK (families > 0),
    estimated_cost INTEGER NOT NULL CHECK (estimated_cost > 0),
    urgency TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Cancelled',
                          'Reported delivered', 'Verified', 'Disputed')),
    reject_reason TEXT,
    proof_path TEXT
);