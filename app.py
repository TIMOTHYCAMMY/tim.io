import os, base64, secrets
from functools import wraps
from io import BytesIO
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, send_file, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import requests

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("Set FLASK_SECRET_KEY in the deployment environment.")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
db_url = os.environ.get("DATABASE_URL", "")
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = db_url or "sqlite:///tim-klin-local.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

APP_NAME = "Tim KLin"
INVITATION_CODE = os.environ.get("INVITATION_CODE", "")
WM_URL = os.environ.get("WATERMARKS_SERVICE_URL", "").rstrip("/")
WM_KEY = os.environ.get("WATERMARKS_SERVER_API_KEY", "")

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

with app.app_context():
    db.create_all()
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if admin_email and admin_password and not User.query.filter_by(email=admin_email).first():
        db.session.add(User(email=admin_email, password_hash=generate_password_hash(admin_password), is_admin=True))
        db.session.commit()

def current_user():
    uid = session.get("user_id")
    return db.session.get(User, uid) if uid else None

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or not user.is_active:
            session.clear()
            if request.path.startswith("/api/"):
                return jsonify({"error": "Please sign in again."}), 401
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user().is_admin:
            return "Forbidden", 403
        return fn(*args, **kwargs)
    return wrapper

@app.get("/")
@login_required
def index():
    return render_template("index.html", user=current_user())

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.is_active and check_password_hash(user.password_hash, request.form.get("password", "")):
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("index"))
        error = "Email or password is incorrect, or this account is inactive."
    return render_template("login.html", error=error)

@app.route("/register", methods=["GET", "POST"])
def register():
    error = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        code = request.form.get("invitation_code", "")
        if not INVITATION_CODE:
            error = "Registration is currently closed."
        elif not secrets.compare_digest(code, INVITATION_CODE):
            error = "The invitation code is not valid."
        elif not email or "@" not in email:
            error = "Enter a valid email address."
        elif len(password) < 12:
            error = "Use a password with at least 12 characters."
        elif User.query.filter_by(email=email).first():
            error = "An account with this email already exists."
        else:
            user = User(email=email, password_hash=generate_password_hash(password), is_admin=False)
            db.session.add(user)
            db.session.commit()
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("index"))
    return render_template("register.html", error=error)

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/admin")
@admin_required
def admin():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template("admin.html", users=users)

@app.post("/admin/user/<int:user_id>/toggle")
@admin_required
def toggle_user(user_id):
    user = db.session.get(User, user_id)
    if user and not user.is_admin:
        user.is_active = not user.is_active
        db.session.commit()
    return redirect(url_for("admin"))

def wm_request(path, payload):
    if not WM_URL or not WM_KEY:
        return None, ("Processing service is not configured in the app environment.", 503)
    try:
        r = requests.post(f"{WM_URL}/{path}", json=payload,
                          headers={"Authorization": f"Bearer {WM_KEY}"}, timeout=180)
        try:
            data = r.json()
        except ValueError:
            data = {"error": r.text[:1000]}
        if not r.ok:
            return None, (data.get("error", f"Processing service returned HTTP {r.status_code}"), r.status_code)
        return data, None
    except requests.RequestException:
        return None, ("Could not reach the processing service.", 502)

def file_payload(file):
    return {"file": base64.b64encode(file.read()).decode("ascii"), "name": file.filename}

@app.post("/api/<action>")
@login_required
def process(action):
    if action not in ("inspect", "detect", "clean"):
        return jsonify({"error": "Unknown action."}), 404
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"error": "Choose a file first."}), 400
    payload = file_payload(file)
    if action == "clean":
        payload["options"] = {}
    data, error = wm_request(action, payload)
    if error:
        return jsonify({"error": error[0]}), error[1]
    if action == "clean":
        if not data or not data.get("cleaned"):
            return jsonify({"error": "The service did not return a cleaned file.", "report": data.get("report") if data else None}), 502
        try:
            content = base64.b64decode(data["cleaned"], validate=True)
        except Exception:
            return jsonify({"error": "The service returned invalid file data."}), 502
        import os.path
        return send_file(BytesIO(content), as_attachment=True,
                         download_name="cleaned-" + os.path.basename(file.filename))
    return jsonify(data)

@app.get("/api/status")
@login_required
def status():
    if not WM_URL or not WM_KEY:
        return jsonify({"configured": False, "message": "Processing service credentials are not configured."})
    try:
        r = requests.get(f"{WM_URL}/capabilities", headers={"Authorization": f"Bearer {WM_KEY}"}, timeout=20)
        return (jsonify({"configured": True, "capabilities": r.json()}) if r.ok
                else (jsonify({"configured": True, "reachable": False, "message": f"Service returned HTTP {r.status_code}"}), 502))
    except requests.RequestException:
        return jsonify({"configured": True, "reachable": False, "message": "Could not reach processing service."}), 502

@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Maximum upload size is 20 MB."}), 413

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
