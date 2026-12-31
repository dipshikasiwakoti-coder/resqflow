
import os
import sqlite3
from pathlib import Path
from functools import wraps
from getpass import getpass

import click
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, abort
)
from werkzeug.security import generate_password_hash, check_password_hash


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATABASE = BASE_DIR / "resqflow_new.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")

if not app.config["SECRET_KEY"]:
    raise RuntimeError(
        "SECRET_KEY is missing. Set it in PowerShell before starting ResQFlow."
    )


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


# --------------------------------------------------
# LOGIN AND ROLE PROTECTION
# --------------------------------------------------

def login_required(role=None):
    def decorator(view_function):
        @wraps(view_function)
        def wrapped_view(*args, **kwargs):
            if "user_id" not in session:
                flash("Please log in first.", "error")
                return redirect(url_for("home"))

            if role and session.get("role") != role:
                abort(403)

            return view_function(*args, **kwargs)

        return wrapped_view
    return decorator


def get_logged_in_user():
    if "user_id" not in session:
        return None

    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE id = ? AND is_active = 1",
        (session["user_id"],)
    ).fetchone()
    db.close()
    return user


# --------------------------------------------------
# HOME AND GENERAL PAGES
# --------------------------------------------------

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/about")
def about():
    return render_template("about.html")



@app.route("/transparency")
def transparency():
    db = get_db()

    deliveries = db.execute("""
        SELECT
            deliveries.id,
            deliveries.created_at,
            deliveries.delivered_at,
            users.full_name AS donor_name
        FROM deliveries
        JOIN users ON users.id = deliveries.donor_id
        WHERE deliveries.status = 'Delivered'
        ORDER BY deliveries.delivered_at DESC
    """).fetchall()

    delivery_items = {}

    for delivery in deliveries:
        delivery_items[delivery["id"]] = db.execute("""
            SELECT
                request_items.item_name,
                request_items.category,
                donations.quantity,
                request_items.unit,
                wards.office_name,
                wards.ward_number,
                wards.municipality,
                wards.district
            FROM delivery_items
            JOIN donations
                ON donations.id = delivery_items.donation_id
            JOIN request_items
                ON request_items.id = donations.request_item_id
            JOIN relief_requests
                ON relief_requests.id = request_items.request_id
            JOIN wards
                ON wards.id = relief_requests.ward_id
            WHERE delivery_items.delivery_id = ?
        """, (delivery["id"],)).fetchall()

    db.close()

    return render_template(
        "transparency.html",
        deliveries=deliveries,
        delivery_items=delivery_items
    )

# --------------------------------------------------
# REGISTRATION
# --------------------------------------------------

def register_user(role):
    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    if not all([full_name, email, password, confirm_password]):
        flash("Please complete all required fields.", "error")
        return None

    if password != confirm_password:
        flash("Passwords do not match.", "error")
        return None

    if len(password) < 8:
        flash("Password must contain at least 8 characters.", "error")
        return None

    db = get_db()

    try:
        cursor = db.execute("""
            INSERT INTO users
            (full_name, email, password_hash, phone, role)
            VALUES (?, ?, ?, ?, ?)
        """, (
            full_name,
            email,
            generate_password_hash(password),
            phone,
            role
        ))

        user_id = cursor.lastrowid

        if role == "ward":
            office_name = request.form.get("office_name", "").strip()
            ward_number = request.form.get("ward_number", "").strip()
            municipality = request.form.get("municipality", "").strip()
            district = request.form.get("district", "").strip()
            province = request.form.get("province", "").strip()
            address = request.form.get("address", "").strip()

            if not all([
                office_name, ward_number, municipality,
                district, province, address
            ]):
                db.rollback()
                flash("Please complete all ward office details.", "error")
                return None

            db.execute("""
                INSERT INTO wards
                (user_id, office_name, ward_number, municipality,
                 district, province, address)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id, office_name, ward_number, municipality,
                district, province, address
            ))

        db.commit()
        return user_id

    except sqlite3.IntegrityError:
        db.rollback()
        flash("This email address is already registered.", "error")
        return None

    finally:
        db.close()


@app.route("/donor/register", methods=["GET", "POST"])
def donor_register():
    if request.method == "POST":
        user_id = register_user("donor")

        if user_id:
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("donor_login"))

    return render_template("donor_register.html")


@app.route("/ward/register", methods=["GET", "POST"])
def ward_register():
    if request.method == "POST":
        user_id = register_user("ward")

        if user_id:
            flash(
                "Ward registration submitted. You can log in after registration, "
                "but your account must be verified before submitting requests.",
                "success"
            )
            return redirect(url_for("ward_login"))

    return render_template("ward_register.html")


# --------------------------------------------------
# LOGIN AND LOGOUT
# --------------------------------------------------

def authenticate_user(expected_role):
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    db = get_db()
    user = db.execute("""
        SELECT * FROM users
        WHERE email = ? AND role = ? AND is_active = 1
    """, (email, expected_role)).fetchone()
    db.close()

    if user and check_password_hash(user["password_hash"], password):
        session.clear()
        session["user_id"] = user["id"]
        session["role"] = user["role"]
        session["full_name"] = user["full_name"]
        return True

    flash("Invalid email or password.", "error")
    return False


@app.route("/donor/login", methods=["GET", "POST"])
def donor_login():
    if request.method == "POST":
        if authenticate_user("donor"):
            return redirect(url_for("donor_dashboard"))

    return render_template("donor_login.html")


@app.route("/ward/login", methods=["GET", "POST"])
def ward_login():
    if request.method == "POST":
        if authenticate_user("ward"):
            return redirect(url_for("ward_dashboard"))

    return render_template("ward_login.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        if authenticate_user("admin"):
            return redirect(url_for("admin_dashboard"))

    return render_template("admin_login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


# --------------------------------------------------
# DONOR DASHBOARD
# --------------------------------------------------


@app.route("/donor/dashboard")
@login_required("donor")
def donor_dashboard():
    db = get_db()

    approved_needs = db.execute("""
        SELECT
            request_items.id AS item_id,
            request_items.category,
            request_items.item_name,
            request_items.quantity_requested,
            request_items.unit,
            relief_requests.id AS request_id,
            relief_requests.urgency,
            relief_requests.affected_families,
            relief_requests.affected_people,
            wards.id AS ward_id,
            wards.office_name,
            wards.ward_number,
            wards.municipality,
            wards.district,
            COALESCE((
                SELECT SUM(d.quantity)
                FROM donations d
                WHERE d.request_item_id = request_items.id
                  AND d.status != 'Rejected'
            ), 0) AS pledged_quantity
        FROM request_items
        JOIN relief_requests
            ON relief_requests.id = request_items.request_id
        JOIN wards ON wards.id = relief_requests.ward_id
        WHERE relief_requests.status = 'Approved'
          AND wards.status = 'Verified'
        ORDER BY
            CASE relief_requests.urgency
                WHEN 'Critical' THEN 1
                WHEN 'High' THEN 2
                WHEN 'Medium' THEN 3
                ELSE 4
            END,
            relief_requests.created_at DESC
    """).fetchall()

    recent_donations = db.execute("""
        SELECT id, quantity, status, created_at
        FROM donations
        WHERE donor_id = ?
        ORDER BY created_at DESC
        LIMIT 5
    """, (session["user_id"],)).fetchall()

    user = get_logged_in_user()
    db.close()

    return render_template(
        "donor_dashboard.html",
        user=user,
        approved_needs=approved_needs,
        recent_donations=recent_donations
    )



# --------------------------------------------------
# DONATE TO AN APPROVED NEED
# --------------------------------------------------


@app.route("/donor/donate/<int:item_id>", methods=["GET", "POST"])
@login_required("donor")
def donate(item_id):
    db = get_db()

    item = db.execute("""
        SELECT
            request_items.*,
            relief_requests.urgency,
            wards.office_name,
            wards.ward_number,
            wards.municipality,
            wards.district,
            relief_requests.status AS request_status,
            wards.status AS ward_status,
            COALESCE((
                SELECT SUM(d.quantity)
                FROM donations d
                WHERE d.request_item_id = request_items.id
                  AND d.status != 'Rejected'
            ), 0) AS pledged_quantity
        FROM request_items
        JOIN relief_requests
            ON relief_requests.id = request_items.request_id
        JOIN wards ON wards.id = relief_requests.ward_id
        WHERE request_items.id = ?
    """, (item_id,)).fetchone()

    if not item or item["request_status"] != "Approved" or item["ward_status"] != "Verified":
        db.close()
        abort(404)

    remaining = item["quantity_requested"] - item["pledged_quantity"]

    if request.method == "POST":
        try:
            quantity = int(request.form.get("quantity", "0"))

            if remaining <= 0:
                flash("This item has already received all the requested quantity.", "error")

            elif quantity <= 0 or quantity > remaining:
                flash(
                    f"Enter a quantity between 1 and {remaining}.",
                    "error"
                )

            else:
                cursor = db.execute("""
                    INSERT INTO donations (donor_id, request_item_id, quantity)
                    VALUES (?, ?, ?)
                """, (session["user_id"], item_id, quantity))

                donation_id = cursor.lastrowid
                db.commit()

                flash(
                    f"Donation successful! Your Donation ID is #{donation_id}.",
                    "success"
                )

                db.close()
                return redirect(url_for("my_donations"))

        except ValueError:
            flash("Please enter a valid whole-number quantity.", "error")

        except sqlite3.IntegrityError as error:
            db.rollback()
            flash(f"Donation could not be recorded: {error}", "error")

    db.close()

    return render_template(
        "donate.html",
        item=item,
        remaining=remaining
    )


# --------------------------------------------------
# DONOR'S DONATION HISTORY
# --------------------------------------------------

@app.route("/donor/my-donations")
@login_required("donor")
def my_donations():
    db = get_db()

    donations = db.execute("""
        SELECT
            donations.id,
            donations.quantity,
            donations.status,
            donations.created_at,
            request_items.item_name,
            request_items.category,
            request_items.unit,
            wards.office_name,
            wards.ward_number,
            deliveries.id AS delivery_id,
            deliveries.status AS delivery_status
        FROM donations
        JOIN request_items
            ON request_items.id = donations.request_item_id
        JOIN relief_requests
            ON relief_requests.id = request_items.request_id
        JOIN wards ON wards.id = relief_requests.ward_id
        LEFT JOIN delivery_items
            ON delivery_items.donation_id = donations.id
        LEFT JOIN deliveries
            ON deliveries.id = delivery_items.delivery_id
        WHERE donations.donor_id = ?
        ORDER BY donations.created_at DESC
    """, (session["user_id"],)).fetchall()

    db.close()
    return render_template("my_donations.html", donations=donations)


# --------------------------------------------------
# CREATE A DELIVERY FROM DONATIONS
# --------------------------------------------------

@app.route("/donor/create-delivery", methods=["POST"])
@login_required("donor")
def create_delivery():
    donation_ids = request.form.getlist("donation_ids")

    if not donation_ids:
        flash("Select at least one donation.", "error")
        return redirect(url_for("my_donations"))

    try:
        donation_ids = list(dict.fromkeys(int(value) for value in donation_ids))
    except ValueError:
        flash("Invalid donation selection.", "error")
        return redirect(url_for("my_donations"))

    db = get_db()

    try:
        placeholders = ",".join("?" for _ in donation_ids)

        eligible = db.execute(f"""
            SELECT id
            FROM donations
            WHERE donor_id = ?
              AND status = 'Approved'
              AND id IN ({placeholders})
        """, [session["user_id"]] + donation_ids).fetchall()

        if len(eligible) != len(donation_ids):
            raise ValueError(
                "One or more selected donations are not approved or belong to another donor."
            )

        cursor = db.execute("""
            INSERT INTO deliveries (donor_id, status)
            VALUES (?, 'Prepared')
        """, (session["user_id"],))

        delivery_id = cursor.lastrowid

        for donation_id in donation_ids:
            db.execute("""
                INSERT INTO delivery_items (delivery_id, donation_id)
                VALUES (?, ?)
            """, (delivery_id, donation_id))

        db.commit()
        flash(f"Delivery created successfully. Delivery ID: {delivery_id}", "success")

    except (ValueError, sqlite3.IntegrityError) as error:
        db.rollback()
        flash(str(error), "error")

    finally:
        db.close()

    return redirect(url_for("my_donations"))


# --------------------------------------------------
# WARD DASHBOARD
# --------------------------------------------------

@app.route("/ward/dashboard")
@login_required("ward")
def ward_dashboard():
    db = get_db()

    ward = db.execute(
        "SELECT * FROM wards WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()

    if not ward:
        db.close()
        abort(404)

    requests = db.execute("""
        SELECT *
        FROM relief_requests
        WHERE ward_id = ?
        ORDER BY created_at DESC
    """, (ward["id"],)).fetchall()

    db.close()

    return render_template(
        "ward_dashboard.html",
        ward=ward,
        requests=requests
    )


# --------------------------------------------------
# WARD SUBMITS A RELIEF REQUEST
# --------------------------------------------------

@app.route("/ward/submit-needs", methods=["GET", "POST"])
@login_required("ward")
def submit_needs():
    db = get_db()

    ward = db.execute(
        "SELECT * FROM wards WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()

    if not ward:
        db.close()
        abort(404)

    if ward["status"] != "Verified":
        db.close()
        flash("Your ward office must be verified before submitting requests.", "error")
        return redirect(url_for("ward_dashboard"))

    if request.method == "POST":
        try:
            affected_families = int(request.form.get("affected_families", "0"))
            people_value = request.form.get("affected_people", "").strip()
            affected_people = int(people_value) if people_value else None
            urgency = request.form.get("urgency", "")
            description = request.form.get("description", "").strip()

            if affected_families <= 0:
                raise ValueError("Affected families must be greater than zero.")

            if affected_people is not None and affected_people <= 0:
                raise ValueError("Affected people must be greater than zero.")

            if urgency not in ["Low", "Medium", "High", "Critical"]:
                raise ValueError("Choose a valid urgency level.")

            items = []

            for index in range(1, 11):
                category = request.form.get(f"category_{index}", "").strip()
                item_name = request.form.get(f"item_name_{index}", "").strip()
                quantity_value = request.form.get(f"quantity_{index}", "").strip()
                unit = request.form.get(f"unit_{index}", "").strip()

                if not any([category, item_name, quantity_value, unit]):
                    continue

                if not all([category, item_name, quantity_value, unit]):
                    raise ValueError(
                        f"Complete all fields for item row {index}, or leave it empty."
                    )

                if category not in [
                    "Food", "Clothes", "Hygiene",
                    "Shelter", "Medical Supplies", "Others"
                ]:
                    raise ValueError(f"Invalid category in item row {index}.")

                quantity = int(quantity_value)

                if quantity <= 0:
                    raise ValueError("Item quantities must be greater than zero.")

                items.append((category, item_name, quantity, unit))

            if not items:
                raise ValueError("Add at least one relief item.")

            cursor = db.execute("""
                INSERT INTO relief_requests
                (ward_id, affected_families, affected_people, urgency, description)
                VALUES (?, ?, ?, ?, ?)
            """, (
                ward["id"], affected_families,
                affected_people, urgency, description
            ))

            request_id = cursor.lastrowid

            for category, item_name, quantity, unit in items:
                db.execute("""
                    INSERT INTO request_items
                    (request_id, category, item_name, quantity_requested, unit)
                    VALUES (?, ?, ?, ?, ?)
                """, (request_id, category, item_name, quantity, unit))

            db.commit()
            db.close()

            flash("Relief request submitted for admin review.", "success")
            return redirect(url_for("request_history"))

        except (ValueError, sqlite3.IntegrityError) as error:
            db.rollback()
            flash(str(error), "error")

    db.close()
    return render_template("submit_needs.html", ward=ward)


# --------------------------------------------------
# WARD REQUEST HISTORY
# --------------------------------------------------

@app.route("/ward/request-history")
@login_required("ward")
def request_history():
    db = get_db()

    ward = db.execute(
        "SELECT id FROM wards WHERE user_id = ?",
        (session["user_id"],)
    ).fetchone()

    if not ward:
        db.close()
        abort(404)

    requests_list = db.execute("""
        SELECT *
        FROM relief_requests
        WHERE ward_id = ?
        ORDER BY created_at DESC
    """, (ward["id"],)).fetchall()

    items = {}

    for relief_request in requests_list:
        items[relief_request["id"]] = db.execute("""
            SELECT *
            FROM request_items
            WHERE request_id = ?
        """, (relief_request["id"],)).fetchall()

    db.close()

    return render_template(
        "request_history.html",
        requests=requests_list,
        items=items
    )


# --------------------------------------------------
# ADMIN DASHBOARD
# --------------------------------------------------

@app.route("/admin/dashboard")
@login_required("admin")
def admin_dashboard():
    db = get_db()

    counts = {
        "pending_wards": db.execute(
            "SELECT COUNT(*) FROM wards WHERE status = 'Pending'"
        ).fetchone()[0],

        "pending_requests": db.execute(
            "SELECT COUNT(*) FROM relief_requests WHERE status = 'Pending'"
        ).fetchone()[0],

        "pending_donations": db.execute(
            "SELECT COUNT(*) FROM donations WHERE status = 'Submitted'"
        ).fetchone()[0],

        "active_deliveries": db.execute(
            "SELECT COUNT(*) FROM deliveries WHERE status IN ('Prepared', 'In Transit')"
        ).fetchone()[0]
    }

    db.close()
    return render_template("admin_dashboard.html", counts=counts)


# --------------------------------------------------
# ADMIN: VERIFY WARD OFFICES
# --------------------------------------------------

@app.route("/admin/wards")
@login_required("admin")
def admin_wards():
    db = get_db()

    wards = db.execute("""
        SELECT wards.*, users.full_name, users.email, users.phone
        FROM wards
        JOIN users ON users.id = wards.user_id
        ORDER BY
            CASE wards.status
                WHEN 'Pending' THEN 1
                WHEN 'Verified' THEN 2
                ELSE 3
            END,
            wards.created_at DESC
    """).fetchall()

    db.close()
    return render_template("admin_wards.html", wards=wards)


@app.route("/admin/ward/<int:ward_id>/review", methods=["POST"])
@login_required("admin")
def review_ward(ward_id):
    action = request.form.get("action")
    reason = request.form.get("rejection_reason", "").strip()

    if action not in ["Verified", "Rejected"]:
        abort(400)

    if action == "Rejected" and not reason:
        flash("Provide a reason when rejecting a ward.", "error")
        return redirect(url_for("admin_wards"))

    db = get_db()

    ward = db.execute(
        "SELECT id FROM wards WHERE id = ?",
        (ward_id,)
    ).fetchone()

    if not ward:
        db.close()
        abort(404)

    db.execute("""
        UPDATE wards
        SET status = ?,
            verified_by = ?,
            verified_at = CURRENT_TIMESTAMP,
            rejection_reason = ?
        WHERE id = ?
    """, (
        action,
        session["user_id"],
        reason if action == "Rejected" else None,
        ward_id
    ))

    db.commit()
    db.close()

    flash(f"Ward office marked as {action.lower()}.", "success")
    return redirect(url_for("admin_wards"))


# --------------------------------------------------
# ADMIN: REVIEW RELIEF REQUESTS
# --------------------------------------------------

@app.route("/admin/requests")
@login_required("admin")
def admin_requests():
    db = get_db()

    requests_list = db.execute("""
        SELECT
            relief_requests.*,
            wards.office_name,
            wards.ward_number,
            wards.municipality,
            wards.district
        FROM relief_requests
        JOIN wards ON wards.id = relief_requests.ward_id
        ORDER BY
            CASE relief_requests.status
                WHEN 'Pending' THEN 1
                ELSE 2
            END,
            relief_requests.created_at DESC
    """).fetchall()

    items = {}

    for relief_request in requests_list:
        items[relief_request["id"]] = db.execute("""
            SELECT *
            FROM request_items
            WHERE request_id = ?
        """, (relief_request["id"],)).fetchall()

    db.close()

    return render_template(
        "admin_requests.html",
        requests=requests_list,
        items=items
    )


@app.route("/admin/request/<int:request_id>/review", methods=["POST"])
@login_required("admin")
def review_request(request_id):
    action = request.form.get("action")
    reason = request.form.get("rejection_reason", "").strip()

    if action not in ["Approved", "Rejected"]:
        abort(400)

    if action == "Rejected" and not reason:
        flash("Provide a reason when rejecting a request.", "error")
        return redirect(url_for("admin_requests"))

    db = get_db()

    relief_request = db.execute(
        "SELECT * FROM relief_requests WHERE id = ?",
        (request_id,)
    ).fetchone()

    if not relief_request:
        db.close()
        abort(404)

    if relief_request["status"] != "Pending":
        db.close()
        flash("This request has already been reviewed.", "error")
        return redirect(url_for("admin_requests"))

    ward = db.execute(
        "SELECT status FROM wards WHERE id = ?",
        (relief_request["ward_id"],)
    ).fetchone()

    if action == "Approved" and ward["status"] != "Verified":
        db.close()
        flash("You cannot approve a request from an unverified ward.", "error")
        return redirect(url_for("admin_requests"))

    db.execute("""
        UPDATE relief_requests
        SET status = ?,
            reviewed_by = ?,
            reviewed_at = CURRENT_TIMESTAMP,
            rejection_reason = ?
        WHERE id = ?
    """, (
        action,
        session["user_id"],
        reason if action == "Rejected" else None,
        request_id
    ))

    db.commit()
    db.close()

    flash(f"Relief request {action.lower()}.", "success")
    return redirect(url_for("admin_requests"))


# --------------------------------------------------
# ADMIN: REVIEW DONATIONS
# --------------------------------------------------

@app.route("/admin/donations")
@login_required("admin")
def admin_donations():
    db = get_db()

    donations = db.execute("""
        SELECT
            donations.*,
            users.full_name AS donor_name,
            users.email AS donor_email,
            request_items.item_name,
            request_items.category,
            request_items.unit,
            wards.office_name,
            wards.ward_number
        FROM donations
        JOIN users ON users.id = donations.donor_id
        JOIN request_items ON request_items.id = donations.request_item_id
        JOIN relief_requests ON relief_requests.id = request_items.request_id
        JOIN wards ON wards.id = relief_requests.ward_id
        ORDER BY donations.created_at DESC
    """).fetchall()

    db.close()
    return render_template("admin_donations.html", donations=donations)


@app.route("/admin/donation/<int:donation_id>/review", methods=["POST"])
@login_required("admin")
def review_donation(donation_id):
    action = request.form.get("action")
    reason = request.form.get("rejection_reason", "").strip()

    if action not in ["Approved", "Rejected"]:
        abort(400)

    if action == "Rejected" and not reason:
        flash("Provide a reason when rejecting a donation.", "error")
        return redirect(url_for("admin_donations"))

    db = get_db()

    donation = db.execute(
        "SELECT * FROM donations WHERE id = ?",
        (donation_id,)
    ).fetchone()

    if not donation:
        db.close()
        abort(404)

    if donation["status"] != "Submitted":
        db.close()
        flash("Only submitted donations can be reviewed.", "error")
        return redirect(url_for("admin_donations"))

    db.execute("""
        UPDATE donations
        SET status = ?,
            reviewed_by = ?,
            reviewed_at = CURRENT_TIMESTAMP,
            rejection_reason = ?
        WHERE id = ?
    """, (
        action,
        session["user_id"],
        reason if action == "Rejected" else None,
        donation_id
    ))

    db.commit()
    db.close()

    flash(f"Donation {action.lower()}.", "success")
    return redirect(url_for("admin_donations"))


# --------------------------------------------------
# ADMIN: MANAGE DELIVERIES
# --------------------------------------------------

@app.route("/admin/deliveries")
@login_required("admin")
def admin_deliveries():
    db = get_db()

    deliveries = db.execute("""
        SELECT
            deliveries.*,
            users.full_name AS donor_name,
            users.email AS donor_email
        FROM deliveries
        JOIN users ON users.id = deliveries.donor_id
        ORDER BY deliveries.created_at DESC
    """).fetchall()

    delivery_items = {}

    for delivery in deliveries:
        delivery_items[delivery["id"]] = db.execute("""
            SELECT
                donations.id AS donation_id,
                donations.quantity,
                request_items.item_name,
                request_items.category,
                request_items.unit,
                wards.office_name,
                wards.ward_number
            FROM delivery_items
            JOIN donations ON donations.id = delivery_items.donation_id
            JOIN request_items ON request_items.id = donations.request_item_id
            JOIN relief_requests ON relief_requests.id = request_items.request_id
            JOIN wards ON wards.id = relief_requests.ward_id
            WHERE delivery_items.delivery_id = ?
        """, (delivery["id"],)).fetchall()

    db.close()

    return render_template(
        "admin_deliveries.html",
        deliveries=deliveries,
        delivery_items=delivery_items
    )



@app.route("/admin/delivery/<int:delivery_id>/status", methods=["POST"])
@login_required("admin")
def update_delivery_status(delivery_id):
    new_status = request.form.get("status")

    allowed_transitions = {
        "Prepared": ["In Transit", "Cancelled"],
        "In Transit": ["Delivered", "Cancelled"],
        "Delivered": [],
        "Cancelled": []
    }

    db = get_db()

    delivery = db.execute(
        "SELECT * FROM deliveries WHERE id = ?",
        (delivery_id,)
    ).fetchone()

    if not delivery:
        db.close()
        abort(404)

    current_status = delivery["status"]

    if new_status not in allowed_transitions.get(current_status, []):
        db.close()
        flash(
            f"Invalid status change: {current_status} to {new_status}.",
            "error"
        )
        return redirect(url_for("admin_deliveries"))

    db.execute("""
        UPDATE deliveries
        SET status = ?
        WHERE id = ? AND status = ?
    """, (new_status, delivery_id, current_status))

    db.commit()
    db.close()

    flash("Delivery status updated successfully.", "success")
    return redirect(url_for("admin_deliveries"))

# --------------------------------------------------
# ADMIN ACCOUNT CREATION COMMAND
# --------------------------------------------------

@app.cli.command("create-admin")
def create_admin():
    """Create an administrator account securely from the terminal."""

    email = click.prompt("Admin email").strip().lower()
    full_name = click.prompt("Admin full name").strip()
    password = getpass("Admin password: ")
    confirm_password = getpass("Confirm admin password: ")

    if not email or not full_name:
        click.echo("Email and name are required.")
        return

    if len(password) < 8:
        click.echo("Password must contain at least 8 characters.")
        return

    if password != confirm_password:
        click.echo("Passwords do not match.")
        return

    db = get_db()

    try:
        db.execute("""
            INSERT INTO users
            (full_name, email, password_hash, role)
            VALUES (?, ?, ?, 'admin')
        """, (
            full_name,
            email,
            generate_password_hash(password)
        ))

        db.commit()
        click.echo("Admin account created successfully.")

    except sqlite3.IntegrityError:
        db.rollback()
        click.echo("That email address is already registered.")

    finally:
        db.close()


# --------------------------------------------------
# ERROR PAGES
# --------------------------------------------------

@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", message="You do not have permission to access this page."), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", message="The page or record could not be found."), 404


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":
    app.run(debug=True)
