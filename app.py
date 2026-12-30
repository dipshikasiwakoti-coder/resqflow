import uuid
import os
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from flask import Flask, render_template, request, session, redirect      

app = Flask(__name__)   
app.secret_key = os.urandom(24)   # protects the login "wristband"           

@app.route("/")                     
def home():
    db = sqlite3.connect("resqflow.db")
    received = db.execute("SELECT COALESCE(SUM(quantity), 0) FROM donations "
                          "WHERE category = 'money' AND status = 'Confirmed'").fetchone()[0]
    approved = db.execute("SELECT COALESCE(SUM(estimated_cost), 0) FROM requests "
                          "WHERE status IN ('Approved', 'Reported delivered', "
                          "'Verified', 'Disputed')").fetchone()[0]
    db.close()
    return render_template("home.html", received=received, approved=approved,
                           available=received - approved)

@app.route("/donate", methods=["GET", "POST"])
def donate():
    if request.method == "POST":
        name = request.form["donor_name"].strip()
        categories = request.form.getlist("categories")

        if not name or not categories:
            return render_template("donate.html", error="Enter your name and tick at least one option.")

        rows = []
        for c in categories:                      # one row per ticked box
            item = request.form.get(c + "_item", c).strip()
            qty = request.form.get(c + "_qty", type=float)
            default_unit = {"money": "Rs", "clothes": "pieces"}.get(c, "")
            unit = request.form.get(c + "_unit", default_unit)

            if not item or not unit or qty is None or qty <= 0:
                return render_template("donate.html", error="Please fill in the details for " + c + ".")

            rows.append((name, c, item, qty, unit))

        db = sqlite3.connect("resqflow.db")
        db.executemany(
            "INSERT INTO donations (donor_name, category, item, quantity, unit) VALUES (?, ?, ?, ?, ?)",
            rows)
        db.commit()                               # actually save
        db.close()
        return "Thank you! Your donation is pending confirmation."

    return render_template("donate.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        hashed = generate_password_hash(request.form["password"])
        db = sqlite3.connect("resqflow.db")
        try:
            db.execute(
                "INSERT INTO organizations (name, email, password_hash, phone) VALUES (?, ?, ?, ?)",
                (request.form["name"], request.form["email"], hashed, request.form["phone"]))
            db.commit()
        except sqlite3.IntegrityError:
            return render_template("register.html", error="That email is already registered.")
        finally:
            db.close()
        return "Registered! Waiting for verification."
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        db = sqlite3.connect("resqflow.db")
        org = db.execute(
            "SELECT id, password_hash, status FROM organizations WHERE email = ?",
            (request.form["email"],)).fetchone()
        db.close()

        if org is None or not check_password_hash(org[1], request.form["password"]):
            return render_template("login.html", error="Wrong email or password.")
        if org[2] != "Verified":
            return render_template("login.html", error="Waiting for verification.")

        session["org_id"] = org[0]     # remember who logged in
        return redirect("/dashboard")
    return render_template("login.html")

@app.route("/admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST" and "admin_password" in request.form:
        if request.form["admin_password"] == os.environ.get("ADMIN_PASSWORD"):
            session["is_admin"] = True
        else:
            return render_template("admin.html", error="Wrong admin password.")

    if not session.get("is_admin"):                 # not admin: show password box only
        return render_template("admin.html")

    db = sqlite3.connect("resqflow.db")
    if request.method == "POST" and "action" in request.form:
        db.execute("UPDATE organizations SET status = ? WHERE id = ?",
                   (request.form["action"], request.form["org_id"]))
        db.commit()
    orgs = db.execute("SELECT id, name, email, phone, status FROM organizations").fetchall()
    if request.method == "POST" and "decision" in request.form:
        db.execute("UPDATE requests SET status = ? WHERE id = ? AND status = 'Pending'",
                   (request.form["decision"], request.form["request_id"]))
        db.commit()
    reqs = db.execute(
        "SELECT r.id, o.name, r.ward, r.item, r.quantity, r.unit, "
        "r.estimated_cost, r.families, r.urgency, r.status "
        "FROM requests r JOIN organizations o ON o.id = r.organization_id "
        "WHERE r.status != 'Cancelled'").fetchall()
    if request.method == "POST" and "confirm" in request.form:
        db.execute("UPDATE donations SET status = CASE category "
                   "WHEN 'money' THEN 'Confirmed' ELSE 'Received' END "
                   "WHERE id = ? AND status = 'Pending'",
                   (request.form["donation_id"],))
        db.commit()
    dons = db.execute("SELECT id, donor_name, item, quantity, unit, status "
                      "FROM donations").fetchall()
    db.close()
    return render_template("admin.html", orgs=orgs, requests=reqs, donations=dons)

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "org_id" not in session:
        return redirect("/login")
    db = sqlite3.connect("resqflow.db")
    if request.method == "POST":          # cancel: only own, only Pending
        db.execute("UPDATE requests SET status = 'Cancelled' "
                   "WHERE id = ? AND organization_id = ? AND status = 'Pending'",
                   (request.form["cancel_id"], session["org_id"]))
        db.commit()
    rows = db.execute("SELECT id, item, quantity, unit, status FROM requests "
                      "WHERE organization_id = ? AND status != 'Cancelled'",
                      (session["org_id"],)).fetchall()
    db.close()
    return render_template("dashboard.html", requests=rows)

@app.route("/new-request", methods=["GET", "POST"])
def new_request():
    if "org_id" not in session:
        return redirect("/login")
    if request.method == "POST":
        fields = ["ward", "category", "item", "quantity", "unit",
                "families", "estimated_cost", "urgency"]
        values = [session["org_id"]] + [request.form[f] for f in fields]
        db = sqlite3.connect("resqflow.db")
        db.execute("INSERT INTO requests (organization_id, " + ", ".join(fields) +
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", values)
        db.commit()
        db.close()
        return redirect("/dashboard")
    return render_template("request_form.html")

@app.route("/upload-proof/<int:request_id>", methods=["POST"])
def upload_proof(request_id):
    if "org_id" not in session:
        return redirect("/login")
    file = request.files["proof"]
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "pdf"):
        return "Only JPG, PNG or PDF files."
    filename = uuid.uuid4().hex + "." + ext          # unique, safe name
    db = sqlite3.connect("resqflow.db")
    cur = db.execute("UPDATE requests SET status = 'Reported delivered', proof_path = ? "
                     "WHERE id = ? AND organization_id = ? AND status = 'Approved'",
                     (filename, request_id, session["org_id"]))
    if cur.rowcount:                                 # only their own approved request
        os.makedirs("uploads", exist_ok=True)
        file.save(os.path.join("uploads", filename))
        db.commit()
    db.close()
    return redirect("/dashboard")