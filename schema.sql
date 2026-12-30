
-- =====================================================
-- ResQFlow Database
-- Physical Disaster Relief Management System
-- Database: SQLite
-- =====================================================

PRAGMA foreign_keys = ON;


-- =====================================================
-- 1. USERS
-- Stores all system accounts:
-- Donors, Ward Offices and Admins
-- =====================================================

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    full_name TEXT NOT NULL,

    email TEXT NOT NULL UNIQUE COLLATE NOCASE,

    password_hash TEXT NOT NULL,

    phone TEXT,

    role TEXT NOT NULL
        CHECK (role IN ('donor', 'ward', 'admin')),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    is_active INTEGER NOT NULL DEFAULT 1
        CHECK (is_active IN (0, 1))
);


-- =====================================================
-- 2. WARDS
-- Stores ward office information and verification status
-- Each ward account belongs to one ward office
-- =====================================================

CREATE TABLE IF NOT EXISTS wards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    user_id INTEGER NOT NULL UNIQUE,

    office_name TEXT NOT NULL,

    ward_number TEXT NOT NULL,

    municipality TEXT NOT NULL,

    district TEXT NOT NULL,

    province TEXT NOT NULL,

    address TEXT,

    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Verified', 'Rejected')),

    verified_by INTEGER,

    verified_at TEXT,

    rejection_reason TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (user_id)
        REFERENCES users(id),

    FOREIGN KEY (verified_by)
        REFERENCES users(id)
);


-- =====================================================
-- 3. RELIEF REQUESTS
-- One request can contain multiple requested items
-- =====================================================

CREATE TABLE IF NOT EXISTS relief_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    ward_id INTEGER NOT NULL,

    affected_families INTEGER NOT NULL
        CHECK (affected_families > 0),

    affected_people INTEGER
        CHECK (affected_people IS NULL OR affected_people > 0),

    urgency TEXT NOT NULL
        CHECK (urgency IN ('Low', 'Medium', 'High', 'Critical')),

    description TEXT,

    status TEXT NOT NULL DEFAULT 'Pending'
        CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Cancelled')),

    reviewed_by INTEGER,

    reviewed_at TEXT,

    rejection_reason TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (ward_id)
        REFERENCES wards(id),

    FOREIGN KEY (reviewed_by)
        REFERENCES users(id)
);


-- =====================================================
-- 4. REQUEST ITEMS
-- Stores individual goods required in each request
-- Example: Rice 100 kg, Water 200 litres
-- =====================================================

CREATE TABLE IF NOT EXISTS request_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    request_id INTEGER NOT NULL,

    category TEXT NOT NULL
        CHECK (category IN (
            'Food',
            'Clothes',
            'Hygiene',
            'Shelter',
            'Medical Supplies',
            'Others'
        )),

    item_name TEXT NOT NULL,

    quantity_requested REAL NOT NULL
        CHECK (quantity_requested > 0),

    unit TEXT NOT NULL,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (request_id)
        REFERENCES relief_requests(id)
        ON DELETE CASCADE
);


-- =====================================================
-- 5. DONATIONS
-- Every row represents one individual item donation
-- Each row receives its own Donation ID
-- =====================================================

CREATE TABLE IF NOT EXISTS donations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    donor_id INTEGER NOT NULL,

    request_item_id INTEGER NOT NULL,

    quantity REAL NOT NULL
        CHECK (quantity > 0),

    status TEXT NOT NULL DEFAULT 'Submitted'
        CHECK (status IN (
            'Submitted',
            'Approved',
            'Rejected',
            'Assigned'
        )),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    reviewed_by INTEGER,

    reviewed_at TEXT,

    rejection_reason TEXT,

    FOREIGN KEY (donor_id)
        REFERENCES users(id),

    FOREIGN KEY (request_item_id)
        REFERENCES request_items(id),

    FOREIGN KEY (reviewed_by)
        REFERENCES users(id)
);


-- =====================================================
-- 6. DELIVERIES
-- One delivery can contain multiple donations
-- Each delivery receives its own Delivery ID
-- =====================================================

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    donor_id INTEGER NOT NULL,

    status TEXT NOT NULL DEFAULT 'Prepared'
        CHECK (status IN (
            'Prepared',
            'In Transit',
            'Delivered',
            'Cancelled'
        )),

    delivery_note TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    delivered_at TEXT,

    FOREIGN KEY (donor_id)
        REFERENCES users(id)
);


-- =====================================================
-- 7. DELIVERY ITEMS
-- Connects individual donations to combined deliveries
-- One donation can belong to only one delivery
-- =====================================================

CREATE TABLE IF NOT EXISTS delivery_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,

    delivery_id INTEGER NOT NULL,

    donation_id INTEGER NOT NULL UNIQUE,

    FOREIGN KEY (delivery_id)
        REFERENCES deliveries(id)
        ON DELETE CASCADE,

    FOREIGN KEY (donation_id)
        REFERENCES donations(id)
);


-- =====================================================
-- INDEXES
-- Improve database searching and filtering
-- =====================================================

CREATE INDEX IF NOT EXISTS idx_users_role
ON users(role);

CREATE INDEX IF NOT EXISTS idx_wards_status
ON wards(status);

CREATE INDEX IF NOT EXISTS idx_requests_ward
ON relief_requests(ward_id);

CREATE INDEX IF NOT EXISTS idx_requests_status
ON relief_requests(status);

CREATE INDEX IF NOT EXISTS idx_request_items_request
ON request_items(request_id);

CREATE INDEX IF NOT EXISTS idx_donations_donor
ON donations(donor_id);

CREATE INDEX IF NOT EXISTS idx_donations_item
ON donations(request_item_id);

CREATE INDEX IF NOT EXISTS idx_donations_status
ON donations(status);

CREATE INDEX IF NOT EXISTS idx_deliveries_donor
ON deliveries(donor_id);

CREATE INDEX IF NOT EXISTS idx_deliveries_status
ON deliveries(status);


-- =====================================================
-- TRIGGERS
-- Prevent donations from exceeding approved requirements
-- =====================================================

CREATE TRIGGER IF NOT EXISTS check_donation_before_insert

BEFORE INSERT ON donations

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (
            SELECT 1
            FROM request_items ri
            JOIN relief_requests rr
                ON rr.id = ri.request_id
            JOIN wards w
                ON w.id = rr.ward_id
            WHERE ri.id = NEW.request_item_id
              AND rr.status = 'Approved'
              AND w.status = 'Verified'
        )

        THEN RAISE(ABORT, 'This relief requirement is not available.')

    END;


    SELECT CASE

        WHEN (
            COALESCE((
                SELECT SUM(quantity)
                FROM donations
                WHERE request_item_id = NEW.request_item_id
                  AND status != 'Rejected'
            ), 0) + NEW.quantity
        ) > (
            SELECT quantity_requested
            FROM request_items
            WHERE id = NEW.request_item_id
        )

        THEN RAISE(ABORT, 'Donation exceeds the remaining requirement.')

    END;

END;


-- =====================================================
-- Prevent updates from exceeding the requirement
-- =====================================================

CREATE TRIGGER IF NOT EXISTS check_donation_before_update

BEFORE UPDATE OF quantity, request_item_id, status ON donations

WHEN NEW.status != 'Rejected'

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (
            SELECT 1
            FROM request_items ri
            JOIN relief_requests rr
                ON rr.id = ri.request_id
            JOIN wards w
                ON w.id = rr.ward_id
            WHERE ri.id = NEW.request_item_id
              AND rr.status = 'Approved'
              AND w.status = 'Verified'
        )

        THEN RAISE(ABORT, 'This relief requirement is not available.')

    END;


    SELECT CASE

        WHEN (
            COALESCE((
                SELECT SUM(quantity)
                FROM donations
                WHERE request_item_id = NEW.request_item_id
                  AND status != 'Rejected'
                  AND id != OLD.id
            ), 0) + NEW.quantity
        ) > (
            SELECT quantity_requested
            FROM request_items
            WHERE id = NEW.request_item_id
        )

        THEN RAISE(ABORT, 'Donation exceeds the remaining requirement.')

    END;

END;


-- =====================================================
-- DELIVERY VALIDATION
-- Only approved donations from the same donor
-- can be combined into a prepared delivery
-- =====================================================

CREATE TRIGGER IF NOT EXISTS check_delivery_item_before_insert

BEFORE INSERT ON delivery_items

BEGIN

    SELECT CASE

        WHEN NOT EXISTS (
            SELECT 1
            FROM donations d
            JOIN deliveries dl
                ON dl.id = NEW.delivery_id
            WHERE d.id = NEW.donation_id
              AND d.donor_id = dl.donor_id
              AND d.status = 'Approved'
              AND dl.status = 'Prepared'
        )

        THEN RAISE(ABORT, 'Invalid donation for this delivery.')

    END;

END;


-- =====================================================
-- Mark donation as Assigned when added to a delivery
-- =====================================================

CREATE TRIGGER IF NOT EXISTS assign_donation_after_insert

AFTER INSERT ON delivery_items

BEGIN

    UPDATE donations

    SET status = 'Assigned'

    WHERE id = NEW.donation_id;

END;


-- =====================================================
-- Restore donation status if removed from a delivery
-- =====================================================

CREATE TRIGGER IF NOT EXISTS restore_donation_after_delete

AFTER DELETE ON delivery_items

BEGIN

    UPDATE donations

    SET status = 'Approved'

    WHERE id = OLD.donation_id
      AND status = 'Assigned';

END;


-- =====================================================
-- Prevent removing donations from completed deliveries
-- =====================================================

CREATE TRIGGER IF NOT EXISTS prevent_delete_from_delivered

BEFORE DELETE ON delivery_items

WHEN EXISTS (
    SELECT 1
    FROM deliveries
    WHERE id = OLD.delivery_id
      AND status = 'Delivered'
)

BEGIN

    SELECT RAISE(ABORT, 'Completed deliveries cannot be modified.');

END;


-- =====================================================
-- Automatically record delivery completion time
-- =====================================================

CREATE TRIGGER IF NOT EXISTS set_delivery_completed_time

AFTER UPDATE OF status ON deliveries

WHEN NEW.status = 'Delivered'
 AND OLD.status != 'Delivered'

BEGIN

    UPDATE deliveries

    SET delivered_at = CURRENT_TIMESTAMP,
        updated_at = CURRENT_TIMESTAMP

    WHERE id = NEW.id;

END;


-- =====================================================
-- Update delivery modification time
-- =====================================================

CREATE TRIGGER IF NOT EXISTS update_delivery_timestamp

AFTER UPDATE OF status ON deliveries

WHEN NEW.status != 'Delivered'

BEGIN

    UPDATE deliveries

    SET updated_at = CURRENT_TIMESTAMP

    WHERE id = NEW.id;

END;
