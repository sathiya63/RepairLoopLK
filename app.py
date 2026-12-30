import os
import threading
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=BASE_DIR, static_url_path="")
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-this-secret")

# Vercel functions have a read-only application bundle. Use a temporary SQLite
# file only as a clearly identified fallback; production data must use DATABASE_URL.
database_url = os.environ.get("DATABASE_URL")
if not database_url:
    if os.environ.get("VERCEL"):
        database_url = "sqlite:////tmp/repairloop-local.sqlite"
        app.logger.warning("DATABASE_URL is not configured; using ephemeral /tmp SQLite. Data is not durable.")
    else:
        database_url = "sqlite:///" + os.path.join(BASE_DIR, "repairloop.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}
if database_url.startswith("sqlite:"):
    app.config["SQLALCHEMY_ENGINE_OPTIONS"]["connect_args"] = {"check_same_thread": False, "timeout": 20}
db = SQLAlchemy(app)
_db_initialized = False
_db_init_lock = threading.Lock()

allowed_origins = os.environ.get("CORS_ORIGINS", "*").split(",")
CORS(app, resources={r"/api/*": {"origins": allowed_origins}})


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(40), nullable=False, default="customer")
    location = db.Column(db.String(160), default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Provider(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    business_name = db.Column(db.String(160), nullable=False)
    contact_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    location = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, default="")
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class RepairRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    item = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(80), nullable=False)
    location = db.Column(db.String(160), nullable=False)
    details = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default="submitted")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class CommunityInterest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(60), default="Customer")
    location = db.Column(db.String(160), default="")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class MarketplaceItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, default="")
    category = db.Column(db.String(80), nullable=False)
    price_lkr = db.Column(db.Integer, nullable=False)
    location = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(30), default="available")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


def clean(value, limit=2000):
    return str(value or "").strip()[:limit]


def token_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify(error="Sign in is required."), 401
        try:
            payload = jwt.decode(header[7:], app.config["SECRET_KEY"], algorithms=["HS256"])
            user = db.session.get(User, int(payload["sub"]))
            if not user:
                raise ValueError("user missing")
        except Exception:
            return jsonify(error="Your session is invalid. Please sign in again."), 401
        return fn(user, *args, **kwargs)
    return wrapper


def make_token(user):
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user.id), "iat": now, "exp": now + timedelta(days=7)},
                      app.config["SECRET_KEY"], algorithm="HS256")


@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.before_request
def initialize_database_for_api():
    global _db_initialized
    if not request.path.startswith("/api/") or _db_initialized:
        return None
    with _db_init_lock:
        if not _db_initialized:
            try:
                db.create_all()
                _db_initialized = True
            except Exception:
                db.session.rollback()
                app.logger.exception("Database initialization failed")
                return jsonify(error="Database is unavailable. Configure a persistent DATABASE_URL and redeploy."), 503
    return None


@app.get("/api/health")
def health():
    persistent = not app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:") or not os.environ.get("VERCEL")
    return jsonify(status="ok", service="RepairLoopLK API", storage="persistent" if persistent else "ephemeral",
                   time=datetime.now(timezone.utc).isoformat())


@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    name, email = clean(data.get("name"), 120), clean(data.get("email"), 255).lower()
    password, role = str(data.get("password") or ""), clean(data.get("role") or "customer", 40).lower()
    location = clean(data.get("location"), 160)
    if not name or "@" not in email or len(password) < 8:
        return jsonify(error="Enter your name, a valid email, and a password of at least 8 characters."), 400
    if User.query.filter_by(email=email).first():
        return jsonify(error="An account with this email already exists."), 409
    user = User(name=name, email=email, password_hash=generate_password_hash(password),
                role=role if role in ("customer", "repair professional", "reuse enthusiast") else "customer",
                location=location)
    db.session.add(user)
    db.session.commit()
    return jsonify(token=make_token(user), user={"id": user.id, "name": user.name, "email": user.email, "role": user.role}), 201


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email, password = clean(data.get("email"), 255).lower(), str(data.get("password") or "")
    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify(error="Email or password is incorrect."), 401
    return jsonify(token=make_token(user), user={"id": user.id, "name": user.name, "email": user.email, "role": user.role})


@app.get("/api/providers")
def providers():
    query = Provider.query.filter_by(verified=True)
    category, location, term = clean(request.args.get("category"), 80), clean(request.args.get("location"), 160), clean(request.args.get("q"), 120)
    if category and category.lower() != "all":
        query = query.filter(Provider.category.ilike("%" + category + "%"))
    if location:
        query = query.filter(Provider.location.ilike("%" + location + "%"))
    if term:
        query = query.filter(db.or_(Provider.business_name.ilike("%" + term + "%"), Provider.description.ilike("%" + term + "%")))
    rows = query.order_by(Provider.created_at.desc()).limit(100).all()
    return jsonify(items=[{"id": p.id, "business": p.business_name, "category": p.category,
                           "location": p.location, "description": p.description, "verified": p.verified} for p in rows])


@app.post("/api/repair-requests")
def create_repair_request():
    data = request.get_json(silent=True) or {}
    fields = {k: clean(data.get(k), 2000) for k in ("name", "email", "item", "category", "location", "details")}
    if not all(fields.values()) or "@" not in fields["email"]:
        return jsonify(error="Please complete all fields with a valid email address."), 400
    user_id = None
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        try:
            payload = jwt.decode(header[7:], app.config["SECRET_KEY"], algorithms=["HS256"])
            user_id = int(payload["sub"])
        except Exception:
            return jsonify(error="Your session is invalid. Please sign in again."), 401
    row = RepairRequest(**fields, user_id=user_id)
    db.session.add(row)
    db.session.commit()
    return jsonify(message="Your repair request has been received.", request_id=row.id, status=row.status), 201


@app.post("/api/business-interest")
def business_interest():
    data = request.get_json(silent=True) or {}
    fields = {k: clean(data.get(k), 2000) for k in ("name", "business", "email", "category", "location", "details")}
    if not all(fields.values()) or "@" not in fields["email"]:
        return jsonify(error="Please complete all business fields with a valid email address."), 400
    row = Provider(contact_name=fields["name"], business_name=fields["business"], email=fields["email"],
                   category=fields["category"], location=fields["location"], description=fields["details"], verified=False)
    db.session.add(row)
    db.session.commit()
    return jsonify(message="Business interest received. The profile will remain hidden until reviewed.", interest_id=row.id), 201


@app.post("/api/community/join")
def community_join():
    data = request.get_json(silent=True) or {}
    name, email = clean(data.get("name"), 120), clean(data.get("email"), 255).lower()
    role, location = clean(data.get("role") or "Customer", 60), clean(data.get("location"), 160)
    if not name or "@" not in email:
        return jsonify(error="Enter your name and a valid email address."), 400
    row = CommunityInterest(name=name, email=email, role=role, location=location)
    db.session.add(row)
    db.session.commit()
    return jsonify(message="Your community interest has been saved.", id=row.id), 201


@app.get("/api/marketplace")
def marketplace():
    query = MarketplaceItem.query.filter_by(status="available")
    category = clean(request.args.get("category"), 80)
    location = clean(request.args.get("location"), 160)
    if category and category.lower() != "all":
        query = query.filter(MarketplaceItem.category.ilike("%" + category + "%"))
    if location:
        query = query.filter(MarketplaceItem.location.ilike("%" + location + "%"))
    rows = query.order_by(MarketplaceItem.created_at.desc()).limit(100).all()
    return jsonify(items=[{"id": item.id, "title": item.title, "description": item.description,
                           "category": item.category, "price_lkr": item.price_lkr,
                           "location": item.location} for item in rows])


@app.post("/api/marketplace")
@token_required
def create_marketplace_item(user):
    data = request.get_json(silent=True) or {}
    title = clean(data.get("title"), 160)
    description = clean(data.get("description"), 2000)
    category = clean(data.get("category"), 80)
    location = clean(data.get("location"), 160)
    try:
        price = int(data.get("price_lkr"))
    except (TypeError, ValueError):
        price = -1
    if not title or not category or not location or price < 0:
        return jsonify(error="Enter a title, category, location, and a valid non-negative price."), 400
    item = MarketplaceItem(owner_id=user.id, title=title, description=description,
                           category=category, price_lkr=price, location=location)
    db.session.add(item)
    db.session.commit()
    return jsonify(message="Your item has been listed.", item_id=item.id), 201


def admin_required():
    expected = os.environ.get("ADMIN_API_KEY", "")
    supplied = request.headers.get("X-Admin-Key", "")
    return bool(expected) and supplied == expected


@app.get("/api/admin/pending-providers")
def pending_providers():
    if not admin_required():
        return jsonify(error="Not authorised."), 401
    rows = Provider.query.filter_by(verified=False).order_by(Provider.created_at.asc()).all()
    return jsonify(items=[{"id": p.id, "business": p.business_name, "contact": p.contact_name,
                           "email": p.email, "category": p.category, "location": p.location,
                           "description": p.description} for p in rows])


@app.post("/api/admin/providers/<int:provider_id>/verify")
def verify_provider(provider_id):
    if not admin_required():
        return jsonify(error="Not authorised."), 401
    provider = db.session.get(Provider, provider_id)
    if not provider:
        return jsonify(error="Provider not found."), 404
    provider.verified = True
    db.session.commit()
    return jsonify(message="Provider verified.", provider_id=provider.id)


@app.get("/api/my/repairs")
@token_required
def my_repairs(user):
    rows = RepairRequest.query.filter_by(user_id=user.id).order_by(RepairRequest.created_at.desc()).all()
    return jsonify(items=[{"id": r.id, "item": r.item, "category": r.category, "status": r.status,
                           "created_at": r.created_at.isoformat()} for r in rows])


@app.errorhandler(400)
def bad_request(_):
    return jsonify(error="Invalid request."), 400


@app.errorhandler(500)
def server_error(_):
    db.session.rollback()
    return jsonify(error="Something went wrong. Please try again later."), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
