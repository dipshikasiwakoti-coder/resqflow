import os
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3
from flask import Flask, render_template, request, session         

app = Flask(__name__)   
app.secret_key = os.urandom(24)   # protects the login "wristband"           

@app.route("/")                     
def home():                                      
    return render_template("home.html")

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
        return "Logged in!"            # dashboard comes later
    return render_template("login.html")