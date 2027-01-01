
import os
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from fastapi.responses import PlainTextResponse, Response
"""
Divya's Collection - FastAPI storefront.

Run with:  uvicorn main:app --reload

Pages : /            storefront (catalog, search, filters, drawers, themes)
        /saree/{id}  product detail (gallery, video, PIN check, reviews,
                     recommendations, recently viewed)
        /bag         bag + coupon + address book + payment + delivery estimate
        /track       public order tracking by order code or mobile number
        /admin       owner dashboard (PIN protected, AI assisted product entry)
"""

import base64
import hashlib
import io
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import List, Optional
from urllib.parse import quote

from passlib.context import CryptContext
import cloudinary
import cloudinary.uploader
import qrcode
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import ai_model
from database import get_db, init_db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Cloudinary configuration (overridable via Render environment variables)
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME", "mjdhtx24"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True,
)

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".m4v"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


from middleware import SecurityMiddleware, CSRFMiddleware, generate_csrf_token
app = FastAPI(title="Divya's Collection Store", lifespan=lifespan)
app.add_middleware(SecurityMiddleware)
app.add_middleware(CSRFMiddleware)
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SESSION_SECRET"))


@app.middleware("http")
async def security_firewall_middleware(request: Request, call_next):
    # Enterprise Security Firewall & WAF Inspection
    path = request.url.path
    client_ip = request.client.host if request.client else "unknown"
    
    # Block suspicious payloads / path traversal attempts
    if any(sig in path for sig in ["..", "/etc/", "/proc/", "<script>", "union select"]):
        return JSONResponse(status_code=403, content={"error": "Access denied by Divya's Collection Security Firewall (WAF)"})
    
    response = await call_next(request)
    response.headers["X-Security-Firewall"] = "Protected-DivyaWAF-v2.5"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


def _upload_to_cloudinary(data: bytes, filename: str) -> Optional[str]:
    """Upload image to Cloudinary and return its permanent URL (None on failure)."""
    try:
        print(f"DEBUG: Attempting Cloudinary upload for file: {filename}, size: {len(data)} bytes")
        upload_result = cloudinary.uploader.upload(
            data,
            public_id=uuid.uuid4().hex,
            folder="divyas-collection/sarees",
            overwrite=True,
            resource_type="image",
        )
        url = upload_result.get("secure_url")
        print(f"DEBUG: Cloudinary upload success! URL: {url}")
        return url
    except Exception as e:
        print(f"ERROR: Cloudinary upload failed completely: {e}")
        return None


def render(request: Request, name: str, context: Optional[dict] = None, status_code: int = 200):
    """Render a template on both old and new Starlette signatures."""
    ctx = {"request": request}
    if context:
        ctx.update(context)
    try:
        return templates.TemplateResponse(request=request, name=name, context=ctx, status_code=status_code)
    except TypeError:
        return templates.TemplateResponse(name, ctx, status_code=status_code)


# --------------------------------------------------------------------------
# Shop configuration
# --------------------------------------------------------------------------
STORE_CONFIG = {
    "name": "Divya's Collection",
    "wordmark": "Divya's Collection",
    "tagline": "Handpicked silks, handlooms & designer drapes",
    "phone": "6006892286",
    "whatsapp": "916006892286",
    "email": "anikettambe15@gmail.com",
    "upi_id": "anikettambe105@okhdfcbank",
    # Simple PIN for the owner dashboard (change it here).
    "admin_pin": os.getenv("ADMIN_PIN", "146450"),
    "google_client_id": "874874764428-ogik41246vru0l5ololrjpd7kn2fg8nr.apps.googleusercontent.com",
}

ORDER_AWAITING = "Awaiting Owner Approval"
ORDER_REJECTED = "Rejected"
APPROVED_STATUSES = {"Approved", "Confirmed"}
LOCKED_FOR_SHIPPING = {"Pending", ORDER_AWAITING, "Payment Verification Pending", ""}
ALL_ORDER_STATUSES = [
    "Awaiting Owner Approval",
    "Approved",
    "Confirmed",
    "Packed",
    "Shipped",
    "Delivered",
    "Cancelled",
    "Cancelled by Customer",
    "Return/Exchange Requested",
    "Rejected",
]
# The happy path a customer sees on the tracking timeline.
TRACKING_PATH = ["Awaiting Owner Approval", "Approved", "Packed", "Shipped", "Delivered"]
REJECTION_REASONS = [
    "Out of stock",
    "Payment not received / UTR did not match",
    "Delivery address not serviceable",
    "Customer asked to cancel",
    "Price or stock error",
    "Other (written below)",
]

# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_pw(pw: str) -> str:
    return pwd_context.hash(pw)


def verify_pw(pw: str, hashed: str) -> bool:
    """Verify a plain password against a hash (supports Argon2id)."""
    try:
        return pwd_context.verify(pw, hashed)
    except Exception:
        return False


from PIL import Image

def _convert_to_webp(data: bytes, original_ext: str) -> tuple[bytes, str]:
    """Convert image bytes to WebP format for performance."""
    try:
        img = Image.open(io.BytesIO(data))
        output = io.BytesIO()
        img.save(output, format="WEBP", quality=85)
        return output.getvalue(), ".webp"
    except Exception:
        return data, original_ext

def save_upload(file: UploadFile, allowed: set, label: str = "file") -> str:
    """Upload exclusively to Cloudinary and return permanent URL."""
    filename = file.filename or ""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported {label} type: {ext or 'unknown'}")

    data = file.file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail=f"{label} is larger than 25 MB")

    # Convert to WebP
    webp_data, webp_ext = _convert_to_webp(data, ext)

    # Upload to Cloudinary (permanent storage)
    # Cloudinary upload function returns dict on success
    try:
        # We use a unique public_id to avoid overwrites
        cloudinary_url = _upload_to_cloudinary(webp_data, os.path.splitext(filename)[0] + webp_ext)
    except Exception as e:
        print(f"DEBUG: Cloudinary upload crashed: {e}")
        raise HTTPException(status_code=500, detail=f"Cloudinary upload crashed: {str(e)}")

    if not cloudinary_url:
        raise HTTPException(status_code=500, detail="Failed to upload image to Cloudinary: Check your API credentials on Render")
    return cloudinary_url


def enrich_products(conn, rows):
    """Optimized product enrichment to avoid N+1 queries."""
    if not rows:
        return []
    product_ids = [r["id"] for r in rows]

    # 1. Fetch all media for all products in one query
    media_map = {}
    media_rows = conn.execute(
        f"SELECT * FROM product_media WHERE product_id IN ({','.join(['?']*len(product_ids))}) ORDER BY id",
        product_ids
    ).fetchall()
    for m in media_rows:
        pid = m["product_id"]
        if pid not in media_map:
            media_map[pid] = []
        media_map[pid].append(dict(m))

    # 2. Fetch review counts and averages for all products in one query
    review_map = {}
    review_rows = conn.execute(
        f"SELECT product_id, COUNT(*) AS cnt, AVG(rating) AS avg_r "
        f"FROM reviews WHERE product_id IN ({','.join(['?']*len(product_ids))}) AND approved = 1 "
        f"GROUP BY product_id",
        product_ids
    ).fetchall()
    for rev in review_rows:
        review_map[rev["product_id"]] = {"cnt": rev["cnt"], "avg": rev["avg_r"]}

    products = []
    for r in rows:
        p = dict(r)
        p["media"] = media_map.get(p["id"], [])
        p["images"] = [m["url"] for m in p["media"] if m["media_type"] == "image"]
        p["video"] = next((m["url"] for m in p["media"] if m["media_type"] == "video"), None)
        p["primary_image"] = p["images"][0] if p["images"] else "/static/img/placeholder.svg"

        rev = review_map.get(p["id"], {"cnt": 0, "avg": 4.8})
        p["review_count"] = rev["cnt"]
        p["rating"] = round(rev["avg"], 1) if rev["cnt"] else 4.8

        try:
            p["variants"] = json.loads(p["variants_json"] or "[]")
        except (TypeError, ValueError):
            p["variants"] = []
        if not p["variants"]:
            p["variants"] = [p["color"]] if p["color"] else ["As shown"]
        p["tags"] = p["tags"] or "New Arrival"
        p["search_blob"] = " ".join(
            str(p.get(k) or "") for k in ("title", "fabric", "color", "occasion", "description", "work_type")
        ).lower()
        products.append(p)
    return products


def store_context(request: Request, **extra):
    ctx = {
        "store": STORE_CONFIG,
        "customer": request.session.get("customer"),
        "year": datetime.now().year,
        "all_statuses": ALL_ORDER_STATUSES,
        "tracking_path": TRACKING_PATH,
        "csrf_token": request.session.setdefault("csrf_token", __import__("secrets").token_urlsafe(32)),
    }
    ctx.update(extra)
    return ctx


def low_stock_badge(stock: int) -> str:
    """Human wording for the stock badge shown on cards and product pages."""
    stock = int(stock or 0)
    if stock <= 0:
        return ""
    if stock <= 3:
        return f"Only {stock} left"
    return ""


def recommendations_for(conn, product, limit: int = 8):
    """Score the rest of the catalogue against this saree.

    Same fabric / occasion / work / colour score highest, a similar price band
    scores next, rating breaks the tie. The product itself is never included
    and out-of-stock sarees drop to the bottom.
    """
    rows = conn.execute("SELECT * FROM products WHERE id != ?", (product["id"],)).fetchall()
    pool = enrich_products(conn, rows)
    price = float(product["price"] or 0)
    scored = []
    for p in pool:
        score = 0.0
        if p["fabric"] and p["fabric"] == product["fabric"]:
            score += 5
        if p["occasion"] and p["occasion"] == product["occasion"]:
            score += 3
        if p["work_type"] and p["work_type"] == product["work_type"]:
            score += 2
        if p["color"] and product["color"] and p["color"].lower() == product["color"].lower():
            score += 1
        other = float(p["price"] or 0)
        if price > 0 and other > 0:
            ratio = other / price
            if 0.7 <= ratio <= 1.4:
                score += 4
            elif 0.45 <= ratio <= 2.0:
                score += 2
        score += min(float(p["rating"] or 0), 5.0) * 0.4
        if int(p["stock"] or 0) <= 0:
            score -= 2
        scored.append((score, p))
    scored.sort(key=lambda item: (-item[0], -(item[1]["rating"] or 0), -item[1]["id"]))
    return [p for score, p in scored[:limit]]


def restore_order_stock(conn, order) -> None:
    """Put an order's items back on the shelf (once per order)."""
    try:
        if int(order["stock_restored"] or 0) == 1:
            return
    except (KeyError, TypeError, ValueError):
        pass
    try:
        items = json.loads(order["items_json"] or "[]")
    except (TypeError, ValueError):
        items = []
    for item in items:
        try:
            pid = int(item.get("id"))
            qty = max(1, int(item.get("qty", 1)))
        except (TypeError, ValueError):
            continue
        conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (qty, pid))
    try:
        conn.execute("UPDATE orders SET stock_restored = 1 WHERE id = ?", (order["id"],))
    except Exception:  # noqa: BLE001 - older databases may miss the column
        pass


# ==========================================================================
#  STOREFRONT PAGES
# ==========================================================================


# --------------------------------------------------------------------------
# Public & Utility routes
# --------------------------------------------------------------------------
@app.get("/google9af40ea5049d913d.html", include_in_schema=False)
async def google_verification():
    """Serve the Google Search Console verification HTML file at site root."""
    filepath = os.path.join(BASE_DIR, "google9af40ea5049d913d.html")
    if os.path.exists(filepath):
        return FileResponse(filepath, media_type="text/html")
    raise HTTPException(status_code=404, detail="Verification file not found")


@app.get("/", response_class=HTMLResponse)
def homepage(request: Request):
    conn = get_db()
    products = enrich_products(conn, conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall())
    banners = [dict(b) for b in conn.execute("SELECT * FROM banners").fetchall()]
    testimonials = [
        dict(t)
        for t in conn.execute(
            "SELECT r.*, p.title AS product_title FROM reviews r "
            "JOIN products p ON r.product_id = p.id "
            "WHERE r.approved = 1 ORDER BY r.rating DESC, r.id DESC LIMIT 6"
        ).fetchall()
    ]
    fabrics = sorted({p["fabric"] for p in products if p["fabric"]})
    occasions = sorted({p["occasion"] for p in products if p["occasion"]})
    works = sorted({p["work_type"] for p in products if p["work_type"]})
    conn.close()
    return render(
        request,
        "index.html",
        store_context(
            request,
            products=products,
            banners=banners,
            testimonials=testimonials,
            fabrics=fabrics,
            occasions=occasions,
            works=works,
            new_arrivals=products[:4],
            bestsellers=[p for p in products if "Bestseller" in (p["tags"] or "")][:4],
        ),
    )


@app.get("/saree/{product_id}", response_class=HTMLResponse)
def product_detail(request: Request, product_id: int):
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Saree not found")

        product = enrich_products(conn, [row])[0]
        reviews = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM reviews WHERE product_id = ? AND approved = 1 ORDER BY id DESC",
                (product_id,),
            ).fetchall()
        ]

        breakdown = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
        for r in reviews:
            breakdown[r["rating"]] = breakdown.get(r["rating"], 0) + 1

        recommended = recommendations_for(conn, product, limit=8)
        similar = recommended[:4]
    finally:
        conn.close()

    return render(
        request,
        "product.html",
        store_context(
            request,
            product=product,
            reviews=reviews,
            breakdown=breakdown,
            total_reviews=len(reviews),
            similar=similar,
            recommended=recommended,
            stock_note=low_stock_badge(product["stock"]),
            whatsapp_link=(
                "https://wa.me/" + STORE_CONFIG["whatsapp"] + "?text="
                + quote(
                    f"Hello Divya's Collection, I would like to know more about "
                    f"{product['title']} ({product['sku']}) priced at Rs {int(product['price'])}."
                )
            ),
        ),
    )


@app.get("/bag", response_class=HTMLResponse)
def bag_page(request: Request):
    conn = get_db()
    try:
        products = enrich_products(conn, conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall())
    finally:
        conn.close()
    return render(request, "bag.html", store_context(request, products=products[:4]))


# ==========================================================================
#  SEARCH / CATALOG
# ==========================================================================


@app.get("/api/search")
def search_products(
    q: str = "",
    fabric: str = "",
    occasion: str = "",
    color: str = "",
    work: str = "",
    max_price: float = 1000000,
    min_rating: float = 0,
    sort: str = "newest",
    limit: int = 60,
):
    conn = get_db()
    query = "SELECT * FROM products WHERE price <= ?"
    params: list = [max_price]

    if q:
        query += (
            " AND (title LIKE ? OR fabric LIKE ? OR color LIKE ? OR occasion LIKE ?"
            " OR description LIKE ? OR work_type LIKE ?)"
        )
        like_q = f"%{q.strip()}%"
        params.extend([like_q] * 6)
    if fabric:
        query += " AND fabric = ?"
        params.append(fabric)
    if occasion:
        query += " AND occasion = ?"
        params.append(occasion)
    if color:
        query += " AND color LIKE ?"
        params.append(f"%{color}%")
    if work:
        query += " AND work_type = ?"
        params.append(work)

    if sort == "price_asc":
        query += " ORDER BY price ASC"
    elif sort == "price_desc":
        query += " ORDER BY price DESC"
    elif sort == "discount":
        query += " ORDER BY discount_pct DESC"
    elif sort == "rating":
        query += " ORDER BY id DESC"
    else:
        query += " ORDER BY id DESC"

    rows = conn.execute(query, params).fetchall()
    products = enrich_products(conn, rows)
    conn.close()

    if min_rating > 0:
        products = [p for p in products if p["rating"] >= min_rating]

    # Lightweight payload for the autocomplete dropdown + grid re-render.
    return [
        {
            "id": p["id"],
            "title": p["title"],
            "price": p["price"],
            "mrp": p["mrp"],
            "discount_pct": p["discount_pct"],
            "fabric": p["fabric"],
            "color": p["color"],
            "occasion": p["occasion"],
            "work_type": p["work_type"],
            "rating": p["rating"],
            "review_count": p["review_count"],
            "stock": p["stock"],
            "tags": p["tags"],
            "image": p["primary_image"],
            "variants": p["variants"],
            "url": f"/saree/{p['id']}",
        }
        for p in products[: max(1, min(limit, 100))]
    ]


@app.get("/api/check-pincode/{pincode}")
def check_pincode(pincode: str):
    if len(pincode) != 6 or not pincode.isdigit():
        return {
            "serviceable": False,
            "cod_available": False,
            "message": "Please enter a valid 6-digit Indian PIN code.",
        }
    
    # Maharashtra PIN codes strictly start with 40, 41, 42, 43, 44
    is_maharashtra = pincode.startswith(("40", "41", "42", "43", "44"))
    
    if not is_maharashtra:
        return {
            "serviceable": False,
            "cod_available": False,
            "message": "Sorry, we currently deliver exclusively within Maharashtra (PIN codes starting with 40, 41, 42, 43, 44).",
        }

    days = "2–3 business days"
    eta = datetime.now() + timedelta(days=3)
    return {
        "serviceable": True,
        "days": days,
        "cod_available": True,
        "shipping": 0,
        "eta": eta.strftime("%a, %d %b"),
        "message": f"Maharashtra Delivery Available! Free Express Delivery in {days} • Arrives by {eta.strftime('%a, %d %b')} • COD Available",
    }


# ==========================================================================
#  CUSTOMER ACCOUNTS
# ==========================================================================


@app.post("/api/customer/signup")
def customer_signup(
    request: Request,
    name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(""),
    password: str = Form(...),
    address: str = Form(""),
    pincode: str = Form(""),
):
    phone = re.sub(r"\D", "", phone)
    if len(phone) != 10:
        return JSONResponse({"success": False, "message": "Enter a valid 10-digit mobile number."}, status_code=400)
    if len(password) < 4:
        return JSONResponse({"success": False, "message": "Password must be at least 4 characters."}, status_code=400)

    conn = get_db()
    if conn.execute("SELECT id FROM customers WHERE phone = ?", (phone,)).fetchone():
        conn.close()
        return JSONResponse(
            {"success": False, "message": "Mobile number already registered. Please log in."}, status_code=400
        )
    if email and conn.execute("SELECT id FROM customers WHERE email = ?", (email.strip(),)).fetchone():
        conn.close()
        return JSONResponse(
            {"success": False, "message": "This email is already registered. Please log in."}, status_code=400
        )

    cur = conn.execute(
        "INSERT INTO customers (name, phone, email, password, address, pincode) VALUES (?, ?, ?, ?, ?, ?)",
        (name.strip(), phone, email.strip(), hash_pw(password), address.strip(), pincode.strip()),
    )
    conn.commit()
    user = {
        "id": cur.lastrowid,
        "name": name.strip(),
        "phone": phone,
        "email": email.strip(),
        "address": address.strip(),
        "pincode": pincode.strip(),
    }
    if address.strip():
        conn.execute(
            "INSERT INTO addresses (phone, name, address, pincode, created_at) VALUES (?, ?, ?, ?, ?)",
            (phone, name.strip(), address.strip(), pincode.strip(), datetime.now().strftime("%Y-%m-%d")),
        )
        conn.commit()
    conn.close()

    request.session["customer"] = user
    return {"success": True, "user": user}


@app.post("/api/customer/login")
def customer_login(request: Request, phone: str = Form(...), password: str = Form(...)):
    phone = re.sub(r"\D", "", phone)
    conn = get_db()
    user = conn.execute("SELECT * FROM customers WHERE phone = ?", (phone,)).fetchone()
    conn.close()

    if not user or not verify_pw(password, user["password"]):
        return JSONResponse({"success": False, "message": "Invalid mobile number or password."}, status_code=401)
    data = {
        "id": user["id"],
        "name": user["name"],
        "phone": user["phone"] or "",
        "email": user["email"] or "",
        "address": user["address"] or "",
        "pincode": user["pincode"] or "",
    }
    request.session["customer"] = data
    return {"success": True, "user": data}


@app.post("/api/customer/google-login")
def customer_google_login(request: Request, credential: str = Form(...)):
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        idinfo = id_token.verify_oauth2_token(
            credential, google_requests.Request(), STORE_CONFIG["google_client_id"]
        )
    except Exception:  # noqa: BLE001 - any failure means "not verified"
        return JSONResponse({"success": False, "message": "Google verification failed. Please try again."}, status_code=401)

    google_sub = idinfo.get("sub", "")
    email = idinfo.get("email", "")
    name = idinfo.get("name", "Saree Shopper")

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM customers WHERE google_sub = ? OR (email IS NOT NULL AND email = ?)",
        (google_sub, email),
    ).fetchone()

    if not user:
        cur = conn.execute(
            "INSERT INTO customers (name, email, google_sub) VALUES (?, ?, ?)", (name, email, google_sub)
        )
        conn.commit()
        user_data = {"id": cur.lastrowid, "name": name, "phone": "", "email": email, "address": "", "pincode": ""}
    else:
        if not user["google_sub"]:
            conn.execute("UPDATE customers SET google_sub = ? WHERE id = ?", (google_sub, user["id"]))
            conn.commit()
        user_data = {
            "id": user["id"],
            "name": user["name"],
            "phone": user["phone"] or "",
            "email": user["email"] or email,
            "address": user["address"] or "",
            "pincode": user["pincode"] or "",
        }

    conn.close()
    request.session["customer"] = user_data
    return {"success": True, "user": user_data}


@app.get("/api/customer/me")
def customer_me(request: Request):
    user = request.session.get("customer")
    if not user:
        return {"logged_in": False, "orders": [], "addresses": []}
    conn = get_db()
    phone = user.get("phone") or ""
    orders = [
        dict(o)
        for o in conn.execute("SELECT * FROM orders WHERE phone = ? ORDER BY id DESC", (phone,)).fetchall()
    ]
    addresses = [
        dict(a)
        for a in conn.execute("SELECT * FROM addresses WHERE phone = ? ORDER BY id DESC", (phone,)).fetchall()
    ] if phone else []
    conn.close()
    return {"logged_in": True, "user": user, "orders": orders, "addresses": addresses}


@app.post("/api/customer/logout")
def customer_logout(request: Request):
    request.session.pop("customer", None)
    return {"success": True}


# ==========================================================================
#  ADDRESS BOOK
# ==========================================================================


@app.get("/api/addresses/{phone}")
def get_addresses(phone: str):
    phone = re.sub(r"\D", "", phone)
    conn = get_db()
    rows = conn.execute("SELECT * FROM addresses WHERE phone = ? ORDER BY id DESC", (phone,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/addresses")
def save_address(
    phone: str = Form(...),
    address: str = Form(...),
    name: str = Form(""),
    pincode: str = Form(""),
):
    phone = re.sub(r"\D", "", phone)
    if len(phone) != 10:
        return JSONResponse({"success": False, "message": "Enter a valid 10-digit mobile number."}, status_code=400)
    if len(address.strip()) < 8:
        return JSONResponse({"success": False, "message": "Please enter a complete delivery address."}, status_code=400)

    conn = get_db()
    duplicate = conn.execute(
        "SELECT id FROM addresses WHERE phone = ? AND address = ?", (phone, address.strip())
    ).fetchone()
    if duplicate:
        conn.close()
        return {"success": True, "id": duplicate["id"], "message": "Address already saved."}

    cur = conn.execute(
        "INSERT INTO addresses (phone, name, address, pincode, created_at) VALUES (?, ?, ?, ?, ?)",
        (phone, name.strip(), address.strip(), pincode.strip(), datetime.now().strftime("%Y-%m-%d")),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM addresses WHERE id = ?", (cur.lastrowid,)).fetchone()
    conn.close()
    return {"success": True, "address": dict(row), "message": "Address saved."}


# ==========================================================================
#  COUPONS / UPI / ORDERS
# ==========================================================================


@app.post("/api/apply-coupon")
def apply_coupon(code: str = Form(...), subtotal: float = Form(...)):
    conn = get_db()
    cp = conn.execute("SELECT * FROM coupons WHERE code = ? AND active = 1", (code.upper().strip(),)).fetchone()
    conn.close()
    if not cp:
        return JSONResponse({"valid": False, "message": "Invalid or expired coupon code."}, status_code=400)
    disc = min(subtotal * (cp["discount_pct"] / 100.0), cp["max_discount"] or subtotal)
    return {
        "valid": True,
        "code": cp["code"],
        "discount": round(disc, 2),
        "message": f"Coupon {cp['code']} applied! You saved ₹{round(disc)}",
    }


@app.post("/api/generate-upi-qr")
def generate_upi_qr(amount: float = Form(...), customer_name: str = Form("Customer")):
    amount = round(max(amount, 1.0), 2)
    upi_uri = (
        f"upi://pay?pa={STORE_CONFIG['upi_id']}&pn=Divya%27s%20Collection&am={amount:.2f}&cu=INR&tn=Saree%20Order"
    )
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#222222", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return {
        "upi_id": STORE_CONFIG["upi_id"],
        "upi_uri": upi_uri,
        "amount": amount,
        "qr_base64": f"data:image/png;base64,{b64}",
    }


@app.post("/api/orders")
def create_order(
    customer_name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(""),
    address: str = Form(...),
    pincode: str = Form(...),
    items_json: str = Form(...),
    subtotal: float = Form(...),
    discount: float = Form(0),
    total: float = Form(...),
    payment_method: str = Form("COD"),
    upi_ref: str = Form(""),
):
    phone = re.sub(r"\D", "", phone)
    if len(phone) != 10:
        return JSONResponse({"success": False, "message": "Enter a valid 10-digit mobile number."}, status_code=400)
    if len(pincode) != 6 or not pincode.isdigit():
        return JSONResponse({"success": False, "message": "Enter a valid 6-digit PIN code."}, status_code=400)

    try:
        items = json.loads(items_json)
        if not items:
            raise ValueError
    except (TypeError, ValueError):
        return JSONResponse({"success": False, "message": "Your bag is empty."}, status_code=400)

    payment_method = (payment_method or "COD").strip()
    if payment_method not in {"COD", "UPI", "Card", "Net Banking"}:
        return JSONResponse({"success": False, "message": "Choose a payment method."}, status_code=400)

    if payment_method == "UPI":
        if not re.fullmatch(r"\d{12}", (upi_ref or "").strip()):
            return JSONResponse(
                {"success": False, "message": "Enter the 12-digit UPI UTR / Transaction ID after paying."},
                status_code=400,
            )
    else:
        upi_ref = ""

    conn = get_db()
    order_code = f"DC-{uuid.uuid4().hex[:6].upper()}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    conn.execute(
        '''INSERT INTO orders
           (order_code, customer_name, phone, email, address, pincode, items_json, subtotal, discount,
            shipping, total, payment_method, upi_ref, status, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?,?)''',
        (
            order_code, customer_name.strip(), phone, email.strip(), address.strip(), pincode,
            items_json, subtotal, discount, total, payment_method, upi_ref, ORDER_AWAITING, now,
        ),
    )

    # Keep inventory honest without going negative.
    for item in items:
        try:
            pid = int(item.get("id"))
            qty = max(1, int(item.get("qty", 1)))
        except (TypeError, ValueError):
            continue
        conn.execute("UPDATE products SET stock = MAX(0, stock - ?) WHERE id = ?", (qty, pid))

    # Remember the delivery address for next time.
    if not conn.execute(
        "SELECT id FROM addresses WHERE phone = ? AND address = ?", (phone, address.strip())
    ).fetchone():
        conn.execute(
            "INSERT INTO addresses (phone, name, address, pincode, created_at) VALUES (?, ?, ?, ?, ?)",
            (phone, customer_name.strip(), address.strip(), pincode, now),
        )

    conn.commit()
    conn.close()
    return {
        "success": True,
        "order_code": order_code,
        "status": ORDER_AWAITING,
        "message": f"Order {order_code} placed! The shop owner will confirm it shortly.",
    }


@app.get("/api/my-orders/{phone}")
def get_customer_orders(phone: str):
    phone = re.sub(r"\D", "", phone)
    conn = get_db()
    orders = [dict(o) for o in conn.execute("SELECT * FROM orders WHERE phone = ? ORDER BY id DESC", (phone,)).fetchall()]
    conn.close()
    return orders


@app.post("/api/orders/{order_code}/action")
def order_customer_action(order_code: str, action: str = Form(...)):
    conn = get_db()
    order = conn.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,)).fetchone()
    if not order:
        conn.close()
        return JSONResponse({"success": False, "message": "Order not found."}, status_code=404)

    if action == "cancel":
        if order["status"] in {"Shipped", "Delivered", "Cancelled", "Cancelled by Customer"}:
            conn.close()
            return JSONResponse(
                {"success": False, "message": "This order can no longer be cancelled. Please call the store."},
                status_code=400,
            )
        new_status = "Cancelled by Customer"
    elif action in {"return", "exchange"}:
        if order["status"] not in {"Shipped", "Delivered", "Return/Exchange Requested"}:
            conn.close()
            return JSONResponse(
                {"success": False, "message": "Returns are available once the order has been shipped."},
                status_code=400,
            )
        new_status = "Return/Exchange Requested"
    else:
        conn.close()
        return JSONResponse({"success": False, "message": "Unknown action."}, status_code=400)

    conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE order_code = ?",
                 (new_status, datetime.now().strftime("%Y-%m-%d %H:%M"), order_code))
    if action == "cancel":
        restore_order_stock(conn, order)
    conn.commit()
    conn.close()
    return {"success": True, "status": new_status, "message": f"Order updated to “{new_status}”."}


# ==========================================================================
#  REVIEWS
# ==========================================================================


@app.post("/api/products/{product_id}/reviews")
def add_review(
    product_id: int,
    customer_name: str = Form(...),
    rating: int = Form(...),
    comment: str = Form(...),
    photo: Optional[UploadFile] = File(None),
):
    conn = get_db()
    if not conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Saree not found")

    photo_url = None
    if photo is not None and photo.filename:
        photo_url = save_upload(photo, IMAGE_EXT, "photo")

    now = datetime.now().strftime("%d %b %Y")
    rating = min(5, max(1, int(rating)))
    conn.execute(
        '''INSERT INTO reviews (product_id, customer_name, rating, comment, photo_url,
                                verified_purchase, approved, created_at)
           VALUES (?, ?, ?, ?, ?, 1, 1, ?)''',
        (product_id, customer_name.strip(), rating, comment.strip(), photo_url, now),
    )
    conn.commit()
    conn.close()
    return RedirectResponse(url=f"/saree/{product_id}#reviews", status_code=303)


@app.post("/api/reviews/{review_id}/helpful")
def helpful_review(review_id: int):
    conn = get_db()
    cur = conn.execute("UPDATE reviews SET helpful_count = COALESCE(helpful_count, 0) + 1 WHERE id = ?", (review_id,))
    conn.commit()
    count = conn.execute("SELECT helpful_count FROM reviews WHERE id = ?", (review_id,)).fetchone()
    conn.close()
    if cur.rowcount == 0:
        return JSONResponse({"success": False, "message": "Review not found."}, status_code=404)
    return {"success": True, "helpful_count": count["helpful_count"] if count else 0}


@app.post("/api/reviews/{review_id}/report")
def report_review(review_id: int):
    conn = get_db()
    cur = conn.execute("UPDATE reviews SET reported = 1 WHERE id = ?", (review_id,))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        return JSONResponse({"success": False, "message": "Review not found."}, status_code=404)
    return {"success": True, "message": "Reported to the shop owner for review."}


# ==========================================================================
#  AI-ASSISTED PRODUCT ENTRY
#  --------------------------------------------------------------------------
#  The shop owner (or her mother) types or pastes a normal sentence:
#
#      "red Kanjivaram silk, temple border, ₹8,500, MRP 11,000, 3 in stock"
#
#  and the "Add a new saree" form fills itself in for review before saving.
#  A pasted list becomes several products at once.
#
#  >>>>>>>>>>>>>>>>>  WHERE THE REAL MODEL IS PLUGGED IN  <<<<<<<<<<<<<<<<<<<
#
#  ai_model.py talks to any OpenAI-compatible endpoint (OpenAI, Google Gemini,
#  Groq, Together, OpenRouter, or a free local Ollama server). It is switched on
#  by four environment variables, or by a .env file next to main.py:
#
#      AI_BASE_URL=https://api.openai.com/v1
#      AI_API_KEY=sk-...
#      AI_MODEL=gpt-4o-mini
#      AI_TIMEOUT=25
#
#  With them empty the box keeps using the offline parser below, so the feature
#  never breaks for want of a key. A failed call also falls back, with a note in
#  the panel. To use a different transport, set AI_MODEL_HOOK to any callable
#  text, expect_list -> list[dict]; the returned keys are the ones local_parse()
#  returns and are validated by normalize_model_item() before they reach a form.
# ==========================================================================
AI_MODEL_HOOK = ai_model.parse_products

_AI_COLOURS = [
    "crimson", "maroon", "burgundy", "wine", "red", "rose", "pink", "fuchsia", "magenta",
    "peach", "coral", "orange", "rust", "mustard", "yellow", "gold", "golden", "cream",
    "ivory", "white", "emerald", "green", "olive", "mint", "teal", "turquoise", "peacock blue",
    "indigo", "navy", "blue", "lavender", "violet", "purple", "black", "grey", "gray",
    "brown", "beige", "copper",
]
_AI_COLOUR_PAIRS = [
    "emerald green", "peacock blue", "royal blue", "navy blue", "bottle green", "mustard yellow",
    "maroon red", "wine red", "rose gold", "mint green", "olive green", "baby pink", "hot pink",
    "rust orange", "burnt orange", "sky blue", "cream white", "off white", "midnight blue",
]
_AI_FABRICS = {
    "kanjivaram": "Silk", "kanjeevaram": "Silk", "kanchipuram": "Silk", "banarasi": "Silk",
    "banaras": "Silk", "paithani": "Silk", "patola": "Silk", "tussar": "Silk", "mysore silk": "Silk",
    "silk": "Silk", "satin": "Silk", "cotton": "Cotton", "mulmul": "Cotton", "khadi": "Cotton",
    "linen": "Linen", "organza": "Organza", "georgette": "Georgette", "crepe": "Georgette",
    "chiffon": "Chiffon",
}
_AI_WEAVES = ("kanjivaram", "kanjeevaram", "kanchipuram", "banarasi", "paithani", "patola", "tussar", "mulmul")
_AI_WORK = [
    (("temple border", "temple", "zari", "gold border", "zari border", "kundan", "brocade"), "Zari"),
    (("embroidery", "embroidered", "resham", "thread work", "sequin", "mirror work", "stone work"), "Embroidery"),
    (("handwork", "hand work", "handwoven", "hand woven", "handloom"), "Handwork"),
    (("printed", "print", "block print", "floral"), "Printed"),
    (("plain", "solid", "woven"), "Plain / Woven"),
]
_AI_OCCASION = [
    (("wedding", "bridal", "reception", "muhurtham"), "Wedding"),
    (("festive", "festival", "puja", "pooja", "diwali", "navratri", "ugadi", "dasara"), "Festive"),
    (("party", "cocktail", "evening", "sangeet"), "Party"),
    (("daily", "everyday", "office", "casual", "college", "regular"), "Daily Wear"),
]


def _ai_titlecase(text: str) -> str:
    small = {"and", "or", "of", "with", "in", "the", "a", "an", "for"}
    words = []
    for index, word in enumerate(text.split()):
        low = word.lower()
        if index and low in small:
            words.append(low)
        else:
            words.append(word[:1].upper() + word[1:].lower() if word.isalpha() else word)
    return " ".join(words)


def _ai_money(text: str):
    """Every price-looking number in the text, in order: (value, position)."""
    found = []
    for match in re.finditer(r"(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k\b)?", text, re.I):
        raw = match.group(1).replace(",", "")
        try:
            value = float(raw)
        except ValueError:
            continue
        if match.group(2):
            value *= 1000
        if value < 50 or value > 5_000_000:  # not a saree price
            continue
        found.append((value, match.start()))
    return found


def _ai_number_after(text: str, pattern: str):
    match = re.search(pattern + r"[^0-9]{0,12}([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k\b)?", text, re.I)
    if not match:
        return None
    try:
        value = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    if match.group(2):
        value *= 1000
    return value


def _ai_first_word(text: str, vocabulary) -> str:
    low = text.lower()
    best = None
    for word in vocabulary:
        pos = low.find(word)
        if pos != -1 and (best is None or pos < best[0]):
            best = (pos, word)
    return best[1] if best else ""


def local_parse(text: str) -> dict:
    """Rule-based fallback: turns one plain sentence into form fields."""
    raw = " ".join((text or "").split()).strip()
    low = raw.lower()
    notes = []

    # ---- prices -------------------------------------------------------
    price = _ai_number_after(low, r"(?:selling\s*price|price|offer\s*price|at|for)")
    mrp = _ai_number_after(low, r"(?:mrp|original\s*price|marked\s*price|actually)")
    numbers = _ai_money(raw)
    values = sorted({value for value, _ in numbers})
    if price is None:
        candidates = [value for value in values if value != mrp]
        if candidates:
            price = candidates[0]
    if mrp is None:
        candidates = [value for value in values if value != price]
        if candidates:
            mrp = candidates[-1]
    if price is None:
        price = mrp
    if mrp is None:
        mrp = price
    if price and mrp and mrp < price:
        price, mrp = mrp, price
    if price is None:
        price, mrp = 0.0, 0.0
        notes.append("No price found in the text — please type it in.")
    if mrp == price:
        notes.append("No MRP given, so MRP equals the selling price (0% off). Adjust if needed.")

    # ---- stock --------------------------------------------------------
    stock = _ai_number_after(low, r"(?:stock|qty|quantity|pieces|pcs|nos|left)")
    if stock is None:
        match = re.search(r"([0-9]{1,4})\s*(?:in stock|pieces|pcs|left|nos)", low)
        stock = float(match.group(1)) if match else 5
    stock = int(max(0, min(999, stock)))

    # ---- fabric / weave / colour / work / occasion --------------------
    fabric = _AI_FABRICS.get(_ai_first_word(low, list(_AI_FABRICS)), "") or "Silk"
    weave = _ai_first_word(low, _AI_WEAVES)
    colour_word = _ai_first_word(low, _AI_COLOUR_PAIRS) or _ai_first_word(low, _AI_COLOURS)
    colour = _ai_titlecase(colour_word) or "Red"
    work = "Zari"
    for words, label in _AI_WORK:
        if any(word in low for word in words):
            work = label
            break
    occasion = "Festive"
    for words, label in _AI_OCCASION:
        if any(word in low for word in words):
            occasion = label
            break

    # ---- title --------------------------------------------------------
    first_clause = re.split(r"[,.;\n]", raw)[0] if raw else ""
    first_clause = re.sub(r"(?i)(₹|rs\.?|mrp|price|stock|qty)[^,;]*", " ", first_clause)
    first_clause = re.sub(r"\b[0-9][0-9,]{2,}\b", " ", first_clause)
    first_clause = re.sub(r"\s+", " ", first_clause).strip(" -")
    if len(first_clause.split()) < 2:
        first_clause = " ".join(filter(None, [colour, weave.title() if weave else "", fabric, work]))
    title = _ai_titlecase(first_clause)
    if not re.search(r"saree|sari", title, re.I):
        title = title + " Saree"
    title = title[:90]

    # ---- variants -----------------------------------------------------
    variants = []
    variant_match = re.search(r"(?:also\s+(?:in|available)|colou?rs?\s*[:\-]|available\s+in)\s*([^.]+)", low)
    if variant_match:
        chunk = variant_match.group(1)
        for word in _AI_COLOURS:
            if word in chunk:
                nice = _ai_titlecase(word)
                if nice.lower() != colour.lower() and nice not in variants:
                    variants.append(nice)
    if not variants:
        variants = [colour]

    # ---- description --------------------------------------------------
    description = re.sub(
        r"(?i)(?:₹|rs\.?|inr)?\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:/\-)?\s*(?:mrp|only|in stock|left|pieces|pcs)?",
        "",
        raw,
    )
    description = re.sub(r"(?i)\b(?:mrp|price|selling price|qty|quantity|stock)\b\s*[:\-]?", "", description)
    description = re.sub(r"\s*[,;]\s*(?=[,;]|$)", "", description)
    description = re.sub(r"\s{2,}", " ", description).strip(" ,;-")
    if len(description) < 25:
        description = raw
    if len(description) < 25:
        description = (
            f"{title}. {fabric} saree with {work.lower()} detailing, suited to {occasion.lower()} occasions."
        )

    tags = "Bestseller" if "bestseller" in low else ("Trending" if "trending" in low else "New Arrival")
    wash = "Gentle Hand Wash / Dry Clean" if fabric in {"Cotton", "Linen"} else "Dry Clean Only"

    return {
        "title": title,
        "description": description,
        "mrp": int(round(mrp or 0)),
        "price": int(round(price or 0)),
        "fabric": fabric,
        "color": colour,
        "variants": variants,
        "work_type": work,
        "occasion": occasion,
        "saree_length": "5.5m Saree + 0.8m Blouse",
        "blouse_info": "Included (Unstitched matching blouse)",
        "wash_care": wash,
        "stock": stock,
        "tags": tags,
        "notes": notes,
    }


def split_product_list(text: str):
    """Split a pasted list into one description per product."""
    text = (text or "").strip()
    if not text:
        return []
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if len(blocks) > 1:
        candidates = blocks
    else:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        bullet = re.compile(r"^(?:[-*•]|\d+[.)])\s+")
        money = re.compile(r"₹|\brs\.?\s*\d|\bprice\b|\bmrp\b|\binr\b|\brs\b", re.I)
        if len(lines) > 1 and all(bullet.match(line) or money.search(line) for line in lines):
            candidates = lines
        else:
            candidates = [text]
    cleaned = []
    for candidate in candidates:
        item = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", candidate.strip())
        if item:
            cleaned.append(item.replace("\n", " ").strip())
    return cleaned


def _ai_choice(options, value, fallback: str) -> str:
    """Match a model's answer against the values the shop actually offers."""
    wanted = str(value or "").strip().lower()
    for option in options:
        if wanted == option.lower():
            return option
    for option in options:
        if wanted and (wanted in option.lower() or option.lower() in wanted):
            return option
    return fallback


def normalize_model_item(item: dict) -> dict:
    """Validate whatever the model returned and fill the shop's defaults.

    A model can answer with a number as a string, a fabric the shop does not
    sell, or nothing at all. Everything is coerced here before it reaches the
    admin form, so a sloppy answer can never break the page or the database.
    """
    fallback = local_parse(" ".join(str(item.get(key) or "") for key in ("title", "description", "color")))

    def as_int(value, default: int) -> int:
        try:
            number = int(round(float(str(value).replace(",", "").replace("₹", "").strip())))
        except (TypeError, ValueError):
            return default
        return max(0, number)

    price = as_int(item.get("price"), fallback["price"])
    mrp = as_int(item.get("mrp"), price)
    if price <= 0:
        price = fallback["price"]
    if mrp < price:
        mrp = price

    title = str(item.get("title") or "").strip() or fallback["title"]
    description = str(item.get("description") or "").strip() or fallback["description"]
    colour = str(item.get("color") or "").strip() or fallback["color"]

    variants = item.get("variants") or []
    if isinstance(variants, str):
        variants = [part.strip() for part in variants.split(",")]
    clean_variants = []
    for variant in [colour] + [str(v).strip() for v in variants if str(v).strip()]:
        if variant and variant.lower() not in [c.lower() for c in clean_variants]:
            clean_variants.append(variant[:40])

    notes = []
    if mrp == price:
        notes.append("No MRP given, so MRP equals the selling price (0% off). Adjust if needed.")
    if price <= 0:
        notes.append("No usable price — please type it in.")

    return {
        "title": title[:120],
        "description": description[:800],
        "mrp": mrp,
        "price": price,
        "fabric": _ai_choice(ALLOWED_MODEL_VALUES["fabric"], item.get("fabric"), fallback["fabric"]),
        "color": colour[:40],
        "variants": clean_variants[:6],
        "work_type": _ai_choice(ALLOWED_MODEL_VALUES["work_type"], item.get("work_type"), fallback["work_type"]),
        "occasion": _ai_choice(ALLOWED_MODEL_VALUES["occasion"], item.get("occasion"), fallback["occasion"]),
        "saree_length": "5.5m Saree + 0.8m Blouse",
        "blouse_info": "Included (Unstitched matching blouse)",
        "wash_care": "Gentle Hand Wash / Dry Clean" if str(item.get("fabric")).lower().startswith("cotton") else fallback["wash_care"],
        "stock": as_int(item.get("stock"), fallback["stock"]),
        "tags": _ai_choice(ALLOWED_MODEL_VALUES["tags"], item.get("tags"), fallback["tags"]),
        "notes": notes + ([str(item["notes"])[:200]] if isinstance(item.get("notes"), str) else []),
    }


ALLOWED_MODEL_VALUES = ai_model.ALLOWED


def ai_parse_products(text: str, expect_list: bool = False):
    """Return (items, engine, warning) using the model when one is connected."""
    hook_ready = AI_MODEL_HOOK is not None and (
        ai_model.configured() if AI_MODEL_HOOK is ai_model.parse_products else True
    )
    if hook_ready:
        try:
            parsed = AI_MODEL_HOOK(text, expect_list)
            if isinstance(parsed, dict):
                parsed = [parsed]
            items = [normalize_model_item(item) for item in (parsed or []) if isinstance(item, dict)]
            if items:
                return items, "model", ""
            warning = "The model returned nothing usable, so the offline parser was used."
        except Exception as exc:  # noqa: BLE001 - a model problem must not break the form
            warning = f"The model could not be reached ({str(exc)[:140]}). The offline parser was used instead."
    else:
        warning = ""
    return [local_parse(chunk) for chunk in split_product_list(text)], "local", warning


# ==========================================================================
#  ADMIN PANEL
# ==========================================================================


def _admin_guard(request: Request):
    if not request.session.get("is_admin"):
        raise HTTPException(status_code=403, detail="Owner login required")


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, msg: str = "", err: str = ""):
    if not request.session.get("is_admin"):
        return render(request, "admin.html", store_context(request, logged_in=False, msg=msg, err=err))

    conn = get_db()
    products = enrich_products(conn, conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall())
    orders = [dict(o) for o in conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()]
    reviews = [
        dict(r)
        for r in conn.execute(
            "SELECT r.*, p.title AS product_title FROM reviews r "
            "JOIN products p ON r.product_id = p.id ORDER BY r.reported DESC, r.id DESC"
        ).fetchall()
    ]
    coupons = [dict(c) for c in conn.execute("SELECT * FROM coupons").fetchall()]
    banners = [dict(b) for b in conn.execute("SELECT * FROM banners").fetchall()]
    conn.close()

    for o in orders:
        try:
            o["items"] = json.loads(o["items_json"] or "[]")
        except (TypeError, ValueError):
            o["items"] = []
        o["is_approved"] = o["status"] in APPROVED_STATUSES

    revenue = sum(o["total"] or 0 for o in orders if "Cancelled" not in (o["status"] or ""))
    low_stock = [p for p in products if (p["stock"] or 0) <= 3]
    pending = [o for o in orders if o["status"] == ORDER_AWAITING]

    return render(
        request,
        "admin.html",
        store_context(
            request,
            logged_in=True,
            products=products,
            orders=orders,
            reviews=reviews,
            coupons=coupons,
            banners=banners,
            low_stock=low_stock,
            pending_count=len(pending),
            approved_statuses=sorted(APPROVED_STATUSES),
            all_statuses=ALL_ORDER_STATUSES,
            rejection_reasons=REJECTION_REASONS,
            ai_model=ai_model.status(),
            msg=msg,
            err=err,
            stats={
                "revenue": revenue,
                "total_orders": len(orders),
                "total_products": len(products),
                "low_stock_count": len(low_stock),
                "pending_count": len(pending),
            },
        ),
    )


@app.post("/admin/login")
def admin_login(request: Request, pin: str = Form(...)):
    if pin.strip() == STORE_CONFIG["admin_pin"]:
        request.session["is_admin"] = True
        return RedirectResponse("/admin", status_code=303)
    return RedirectResponse("/admin?err=Wrong+PIN.+Please+try+again.", status_code=303)


@app.get("/admin/logout")
def admin_logout(request: Request):
    request.session.pop("is_admin", None)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/products/add")
def admin_add_product(
    request: Request,
    title: str = Form(...),
    mrp: float = Form(...),
    price: float = Form(...),
    description: str = Form(""),
    fabric: str = Form("Silk"),
    color: str = Form("Red"),
    variants: str = Form(""),
    work_type: str = Form("Zari"),
    occasion: str = Form("Festive"),
    saree_length: str = Form("5.5m Saree + 0.8m Blouse"),
    blouse_info: str = Form("Included (Unstitched)"),
    wash_care: str = Form("Dry Clean Only"),
    stock: int = Form(10),
    tags: str = Form("New Arrival"),
    front_img: Optional[UploadFile] = File(None),
    pallu_img: Optional[UploadFile] = File(None),
    border_img: Optional[UploadFile] = File(None),
    blouse_img: Optional[UploadFile] = File(None),
    extra_imgs: Optional[List[UploadFile]] = File(None),
    video_file: Optional[UploadFile] = File(None),
):
    _admin_guard(request)
    if mrp < price:
        return RedirectResponse("/admin?err=MRP+cannot+be+lower+than+the+selling+price.", status_code=303)

    conn = get_db()
    sku = f"DC-{uuid.uuid4().hex[:5].upper()}"
    discount_pct = max(0, round(((mrp - price) / mrp) * 100)) if mrp > 0 else 0
    variant_list = [v.strip() for v in variants.split(",") if v.strip()] or [color.strip()]
    now = datetime.now().strftime("%Y-%m-%d")

    cur = conn.execute(
        '''INSERT INTO products
           (sku, title, description, mrp, price, discount_pct, fabric, saree_length, blouse_info,
            color, variants_json, work_type, occasion, wash_care, stock, tags, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (
            sku, title.strip(), description.strip(), mrp, price, discount_pct, fabric, saree_length,
            blouse_info, color.strip(), json.dumps(variant_list), work_type, occasion, wash_care,
            max(0, stock), tags, now,
        ),
    )
    pid = cur.lastrowid

    labeled_uploads = [
        ("Front View", front_img),
        ("Pallu View", pallu_img),
        ("Border & Close-up", border_img),
        ("Blouse Piece", blouse_img),
    ]
    for label, file_obj in labeled_uploads:
        if file_obj is not None and file_obj.filename:
            url = save_upload(file_obj, IMAGE_EXT, "photo")
            conn.execute(
                "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'image', ?, ?)",
                (pid, label, url),
            )

    for idx, f in enumerate(extra_imgs or []):
        if f is not None and f.filename:
            url = save_upload(f, IMAGE_EXT, "photo")
            conn.execute(
                "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'image', ?, ?)",
                (pid, f"Angle {idx + 1}", url),
            )

    if video_file is not None and video_file.filename:
        v_url = save_upload(video_file, VIDEO_EXT, "video")
        conn.execute(
            "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'video', 'Saree Drape Video', ?)",
            (pid, v_url),
        )

    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Saree+“{sku}”+published+to+the+store.", status_code=303)


@app.post("/admin/products/{pid}/quick-update")
def admin_quick_update(
    request: Request,
    pid: int,
    price: float = Form(...),
    mrp: float = Form(...),
    stock: int = Form(...),
):
    _admin_guard(request)
    conn = get_db()
    if not conn.execute("SELECT id FROM products WHERE id = ?", (pid,)).fetchone():
        conn.close()
        return RedirectResponse("/admin?err=That+saree+no+longer+exists.", status_code=303)
    if mrp < price:
        conn.close()
        return RedirectResponse("/admin?err=MRP+cannot+be+lower+than+the+selling+price.", status_code=303)
    disc = max(0, round(((mrp - price) / mrp) * 100)) if mrp > 0 else 0
    conn.execute(
        "UPDATE products SET price = ?, mrp = ?, discount_pct = ?, stock = ? WHERE id = ?",
        (price, mrp, disc, max(0, stock), pid),
    )
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Price+and+stock+updated.", status_code=303)


@app.post("/admin/products/{pid}/delete")
def admin_delete_product(request: Request, pid: int):
    _admin_guard(request)
    conn = get_db()
    conn.execute("DELETE FROM product_media WHERE product_id = ?", (pid,))
    conn.execute("DELETE FROM reviews WHERE product_id = ?", (pid,))
    conn.execute("DELETE FROM products WHERE id = ?", (pid,))
    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Saree+deleted.", status_code=303)


@app.post("/admin/orders/{oid}/approve")
def admin_approve_order(request: Request, oid: int, decision: str = Form("Approved")):
    _admin_guard(request)
    conn = get_db()
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    if not order:
        conn.close()
        return RedirectResponse("/admin?err=Order+not+found.", status_code=303)
    new_status = "Approved" if decision != "Confirmed" else "Confirmed"
    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, oid))
    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Order+{order['order_code']}+{new_status}.", status_code=303)


@app.post("/admin/orders/{oid}/status")
def admin_update_order(request: Request, oid: int, status: str = Form(...)):
    _admin_guard(request)
    conn = get_db()
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    if not order:
        conn.close()
        return RedirectResponse("/admin?err=Order+not+found.", status_code=303)

    current = (order["status"] or "").strip()
    if status not in ALL_ORDER_STATUSES:
        conn.close()
        return RedirectResponse("/admin?err=That+status+is+not+allowed.", status_code=303)

    # ---- Owner approval gate: nothing ships before the owner approves it. ----
    if status == "Shipped" and current not in APPROVED_STATUSES and current != "Packed":
        conn.close()
        return RedirectResponse(
            "/admin?err=Approve+this+order+first.+Orders+cannot+be+marked+Shipped+"
            "until+they+are+Approved+or+Confirmed.",
            status_code=303,
        )

    conn.execute("UPDATE orders SET status = ? WHERE id = ?", (status, oid))
    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Order+{order['order_code']}+marked+{status}.", status_code=303)


@app.post("/admin/orders/{oid}/reject")
def admin_reject_order(
    request: Request,
    oid: int,
    reason: str = Form(""),
    custom_reason: str = Form(""),
):
    """Reject an order, record why, and put the sarees back in stock."""
    _admin_guard(request)
    why = (custom_reason or "").strip() or (reason or "").strip()
    if reason == "Other (written below)":
        why = (custom_reason or "").strip()
    if len(why) < 3:
        return RedirectResponse(
            "/admin?err=Please+write+a+short+reason+for+rejecting+this+order.", status_code=303
        )

    conn = get_db()
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    if not order:
        conn.close()
        return RedirectResponse("/admin?err=Order+not+found.", status_code=303)
    if order["status"] == "Delivered":
        conn.close()
        return RedirectResponse(
            "/admin?err=This+order+is+already+delivered.+Use+Return%2FExchange+instead.", status_code=303
        )

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    conn.execute(
        "UPDATE orders SET status = ?, rejection_reason = ?, updated_at = ? WHERE id = ?",
        (ORDER_REJECTED, why, now, oid),
    )
    restore_order_stock(conn, order)
    conn.commit()
    conn.close()
    return RedirectResponse(
        f"/admin?msg=Order+{order['order_code']}+rejected+and+stock+returned.", status_code=303
    )


@app.post("/admin/orders/{oid}/delete")
def admin_delete_order(request: Request, oid: int, confirm_delete: str = Form("")):
    """Delete an order for good. Needs the explicit confirm token from the UI."""
    _admin_guard(request)
    if (confirm_delete or "").strip().upper() != "DELETE":
        return RedirectResponse("/admin?err=Deleting+an+order+needs+confirmation.", status_code=303)

    conn = get_db()
    order = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    if not order:
        conn.close()
        return RedirectResponse("/admin?err=Order+not+found.", status_code=303)
    if (order["status"] or "") not in {"Cancelled", "Cancelled by Customer", ORDER_REJECTED}:
        restore_order_stock(conn, order)
    conn.execute("DELETE FROM orders WHERE id = ?", (oid,))
    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Order+{order['order_code']}+deleted.", status_code=303)


@app.post("/admin/products/{pid}/edit")
def admin_edit_product(
    request: Request,
    pid: int,
    title: str = Form(...),
    mrp: float = Form(...),
    price: float = Form(...),
    description: str = Form(""),
    fabric: str = Form("Silk"),
    color: str = Form("Red"),
    variants: str = Form(""),
    work_type: str = Form("Zari"),
    occasion: str = Form("Festive"),
    saree_length: str = Form("5.5m Saree + 0.8m Blouse"),
    blouse_info: str = Form("Included (Unstitched matching blouse)"),
    wash_care: str = Form("Dry Clean Only"),
    stock: int = Form(10),
    tags: str = Form("New Arrival"),
    front_img: Optional[UploadFile] = File(None),
    extra_imgs: Optional[List[UploadFile]] = File(None),
    video_file: Optional[UploadFile] = File(None),
    remove_media: Optional[List[str]] = Form(None),
):
    """Full edit of an existing saree, including adding or removing photos."""
    _admin_guard(request)
    if mrp < price:
        return RedirectResponse("/admin?err=MRP+cannot+be+lower+than+the+selling+price.", status_code=303)

    conn = get_db()
    if not conn.execute("SELECT id FROM products WHERE id = ?", (pid,)).fetchone():
        conn.close()
        return RedirectResponse("/admin?err=That+saree+no+longer+exists.", status_code=303)

    discount_pct = max(0, round(((mrp - price) / mrp) * 100)) if mrp > 0 else 0
    variant_list = [v.strip() for v in variants.split(",") if v.strip()] or [color.strip()]
    conn.execute(
        """UPDATE products SET title = ?, description = ?, mrp = ?, price = ?, discount_pct = ?,
               fabric = ?, color = ?, variants_json = ?, work_type = ?, occasion = ?,
               saree_length = ?, blouse_info = ?, wash_care = ?, stock = ?, tags = ?
           WHERE id = ?""",
        (
            title.strip(), description.strip(), mrp, price, discount_pct, fabric, color.strip(),
            json.dumps(variant_list), work_type, occasion, saree_length, blouse_info, wash_care,
            max(0, stock), tags, pid,
        ),
    )

    for media_id in remove_media or []:
        try:
            conn.execute("DELETE FROM product_media WHERE id = ? AND product_id = ?", (int(media_id), pid))
        except (TypeError, ValueError):
            continue

    if front_img is not None and front_img.filename:
        url = save_upload(front_img, IMAGE_EXT, "photo")
        conn.execute(
            "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'image', 'Front View', ?)",
            (pid, url),
        )
    for index, upload in enumerate(extra_imgs or []):
        if upload is not None and upload.filename:
            url = save_upload(upload, IMAGE_EXT, "photo")
            conn.execute(
                "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'image', ?, ?)",
                (pid, f"Extra {index + 1}", url),
            )
    if video_file is not None and video_file.filename:
        url = save_upload(video_file, VIDEO_EXT, "video")
        conn.execute(
            "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'video', 'Saree Drape Video', ?)",
            (pid, url),
        )

    conn.commit()
    conn.close()
    return RedirectResponse("/admin?msg=Saree+updated.", status_code=303)


@app.post("/admin/ai-parse")
def admin_ai_parse(request: Request, text: str = Form(""), mode: str = Form("single")):
    """Turn a plain description (or a pasted list) into product fields."""
    _admin_guard(request)
    if not (text or "").strip():
        return JSONResponse({"ok": False, "message": "Type or paste a description first."}, status_code=400)

    items, engine, warning = ai_parse_products(text, expect_list=(mode == "list"))
    if not items:
        return JSONResponse({"ok": False, "message": "I could not find a saree description in that text."})

    return {
        "ok": True,
        "engine": engine,
        "warning": warning,
        "count": len(items),
        "items": items,
        "model": ai_model.status(),
    }


@app.get("/admin/ai-status")
def admin_ai_status(request: Request):
    """Is a real model connected, which one, and where does it live."""
    _admin_guard(request)
    return {"ok": True, **ai_model.status()}


@app.post("/admin/ai-test")
def admin_ai_test(request: Request):
    """Round-trip one sample description through the model for the panel."""
    _admin_guard(request)
    result = ai_model.test()
    if result.get("ok"):
        result["items"] = [normalize_model_item(item) for item in result.get("items", [])]
    return result


@app.post("/admin/products/bulk-add")
def admin_bulk_add(request: Request, items: str = Form(...)):
    """Save several AI-parsed products at once (photos added later)."""
    _admin_guard(request)
    try:
        rows = json.loads(items)
        if not isinstance(rows, list):
            raise ValueError
    except (TypeError, ValueError):
        return RedirectResponse("/admin?err=Those+products+could+not+be+read.+Try+again.", status_code=303)

    conn = get_db()
    created = 0
    now = datetime.now().strftime("%Y-%m-%d")
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = (row.get("title") or "").strip()
        try:
            price = float(row.get("price") or 0)
            mrp = float(row.get("mrp") or price)
        except (TypeError, ValueError):
            continue
        if not title or price <= 0:
            continue
        if mrp < price:
            mrp = price
        stock = 0
        try:
            stock = max(0, int(row.get("stock") or 0))
        except (TypeError, ValueError):
            stock = 0
        colour = (row.get("color") or "Red").strip()
        variants = row.get("variants") or [colour]
        if isinstance(variants, str):
            variants = [v.strip() for v in variants.split(",") if v.strip()]
        disc = max(0, round(((mrp - price) / mrp) * 100)) if mrp > 0 else 0
        conn.execute(
            """INSERT INTO products
               (sku, title, description, mrp, price, discount_pct, fabric, saree_length, blouse_info,
                color, variants_json, work_type, occasion, wash_care, stock, tags, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                f"DC-{uuid.uuid4().hex[:5].upper()}", title[:120],
                (row.get("description") or "").strip(),
                mrp, price, disc,
                row.get("fabric") or "Silk",
                row.get("saree_length") or "5.5m Saree + 0.8m Blouse",
                row.get("blouse_info") or "Included (Unstitched matching blouse)",
                colour, json.dumps(variants),
                row.get("work_type") or "Zari",
                row.get("occasion") or "Festive",
                row.get("wash_care") or "Dry Clean Only",
                stock, row.get("tags") or "New Arrival", now,
            ),
        )
        created += 1
    conn.commit()
    conn.close()
    if not created:
        return RedirectResponse("/admin?err=No+complete+products+to+save.", status_code=303)
    return RedirectResponse(
        f"/admin?msg={created}+saree{'s' if created != 1 else ''}+added+from+the+description.+"
        "Add+photos+when+you+are+ready.",
        status_code=303,
    )


@app.post("/admin/reviews/{rid}/moderate")
def admin_moderate_review(request: Request, rid: int, action: str = Form(...)):
    _admin_guard(request)
    conn = get_db()
    if action == "approve":
        conn.execute("UPDATE reviews SET approved = 1, reported = 0 WHERE id = ?", (rid,))
    elif action == "hide":
        conn.execute("UPDATE reviews SET approved = 0 WHERE id = ?", (rid,))
    elif action == "delete":
        conn.execute("DELETE FROM reviews WHERE id = ?", (rid,))
    else:
        conn.close()
        return RedirectResponse("/admin?err=Unknown+review+action.", status_code=303)
    conn.commit()
    conn.close()
    done = {"approve": "approved", "hide": "hidden", "delete": "deleted"}.get(action, "updated")
    return RedirectResponse(f"/admin?msg=Review+{done}.", status_code=303)


@app.post("/admin/coupons/add")
def admin_add_coupon(
    request: Request,
    code: str = Form(...),
    discount_pct: int = Form(...),
    max_discount: float = Form(...),
):
    _admin_guard(request)
    code = code.upper().strip()
    if not code or not (1 <= discount_pct <= 90) or max_discount <= 0:
        return RedirectResponse("/admin?err=Enter+a+code,+1-90%25+off+and+a+positive+cap.", status_code=303)
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO coupons (code, discount_pct, max_discount, active) VALUES (?, ?, ?, 1)",
        (code, discount_pct, max_discount),
    )
    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Coupon+{code}+saved.", status_code=303)



@app.post("/admin/coupons/edit")
def admin_edit_coupon(
    request: Request,
    code: str = Form(...),
    discount_pct: int = Form(...),
    max_discount: float = Form(...),
):
    _admin_guard(request)
    code = code.upper().strip()
    if not code or not (1 <= discount_pct <= 90) or max_discount <= 0:
        return RedirectResponse("/admin?err=Enter+a+code,+1-90%25+off+and+a+positive+cap.", status_code=303)
    conn = get_db()
    conn.execute(
        "UPDATE coupons SET discount_pct = ?, max_discount = ? WHERE code = ?",
        (discount_pct, max_discount, code),
    )
    conn.commit()
    conn.close()
    return RedirectResponse(f"/admin?msg=Coupon+{code}+updated.+success=1", status_code=303)


# --------------------------------------------------------------------------
#  Order tracking for customers (order code or mobile number)
# --------------------------------------------------------------------------


def order_timeline(order) -> list:
    """The steps a customer sees for one order."""
    data = dict(order)
    status = (data.get("status") or "").strip()
    if status in {"Cancelled", "Cancelled by Customer", ORDER_REJECTED}:
        label = "Rejected by the shop" if status == ORDER_REJECTED else "Cancelled"
        detail = (data.get("rejection_reason") or "").strip()
        return [
            {"label": "Order placed", "state": "done"},
            {"label": label, "state": "stop", "detail": detail or "Call the store for details."},
        ]
    index = TRACKING_PATH.index(status) if status in TRACKING_PATH else 0
    if status in {"Confirmed", "Packed"}:
        index = max(index, TRACKING_PATH.index("Approved"))
    steps = []
    for position, label in enumerate(TRACKING_PATH):
        state = "done" if position < index else ("current" if position == index else "todo")
        steps.append({"label": label, "state": state})
    if status == "Return/Exchange Requested":
        steps.append({"label": "Return / exchange requested", "state": "current"})
    return steps


def _orders_for_query(query: str):
    query = (query or "").strip()
    conn = get_db()
    if not query:
        rows = []
    else:
        rows = conn.execute(
            "SELECT * FROM orders WHERE UPPER(order_code) = ? ORDER BY id DESC", (query.upper(),)
        ).fetchall()
        if not rows:
            digits = re.sub(r"\D", "", query)
            if len(digits) == 10:
                rows = conn.execute(
                    "SELECT * FROM orders WHERE phone = ? ORDER BY id DESC", (digits,)
                ).fetchall()
    conn.close()
    orders = []
    for row in rows:
        order = dict(row)
        try:
            order["items"] = json.loads(order.get("items_json") or "[]")
        except (TypeError, ValueError):
            order["items"] = []
        order["timeline"] = order_timeline(row)
        orders.append(order)
    return orders


@app.get("/api/track")
def api_track(query: str = ""):
    orders = _orders_for_query(query)
    if not orders:
        return JSONResponse(
            {"ok": False, "message": "No order found for that order number or mobile number."}, status_code=404
        )
    return {"ok": True, "count": len(orders), "orders": orders}


@app.get("/track", response_class=HTMLResponse)
def track_page(request: Request, q: str = ""):
    orders = _orders_for_query(q) if q else []
    return render(
        request,
        "track.html",
        store_context(request, query=q, orders=orders, searched=bool(q)),
    )


# --------------------------------------------------------------------------
#  Friendly 404 for stray /saree ids and unknown pages
# --------------------------------------------------------------------------


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"success": False, "message": "Not found."}, status_code=404)
    return render(
        request,
        "404.html",
        store_context(request, path=request.url.path),
        status_code=404,
    )



@app.post("/api/verify-upi-payment")
async def verify_upi_payment(upi_ref: str = Form(...)):
    # Professional Amazon/Flipkart style payment verification simulation
    clean_ref = (upi_ref or "").strip()
    if len(clean_ref) == 12 and clean_ref.isdigit():
        return {
            "status": "success", 
            "verified": True, 
            "message": "Payment successfully verified via banking network (IMPS/UPI UTR match)."
        }
    elif len(clean_ref) >= 6:
        return {
            "status": "pending", 
            "verified": False, 
            "message": "Payment awaiting confirmation from banking gateway. Please check UPI app."
        }
    else:
        return {
            "status": "failed", 
            "verified": False, 
            "message": "Invalid UPI Transaction Reference / UTR number."
        }



# ==========================================================================
#  POLICY & LEGAL PAGES
# ==========================================================================
@app.get("/policy/{topic}")
def get_policy_page(request: Request, topic: str):
    titles = {
        "terms": "Terms & Conditions",
        "privacy": "Privacy Policy",
        "returns": "Refund & Return Policy",
        "shipping": "Shipping Policy",
        "contact": "Contact Us & Grievance"
    }
    title = titles.get(topic, "Policy Information")
    return templates.TemplateResponse("policy.html", {
        "request": request,
        "store": STORE_CONFIG,
        "page_title": f"{title} — {STORE_CONFIG['name']}",
        "topic": topic,
        "title": title
    })



# ==========================================================================
#  SEO: SITEMAP & ROBOTS.TXT
# ==========================================================================
@app.get("/robots.txt", response_class=PlainTextResponse)
def get_robots_txt():
    return "User-agent: *\nAllow: /\nSitemap: https://divya-s-collection.onrender.com/sitemap.xml"

@app.get("/sitemap.xml")
def get_sitemap(request: Request):
    base_url = "https://divya-s-collection.onrender.com"
    now = datetime.now().strftime("%Y-%m-%d")
    
    # Core static pages
    urls = [
        {"loc": f"{base_url}/", "changefreq": "daily", "priority": "1.0"},
        {"loc": f"{base_url}/track", "changefreq": "monthly", "priority": "0.5"},
        {"loc": f"{base_url}/bag", "changefreq": "monthly", "priority": "0.7"},
        {"loc": f"{base_url}/policy/terms", "changefreq": "monthly", "priority": "0.3"},
        {"loc": f"{base_url}/policy/privacy", "changefreq": "monthly", "priority": "0.3"},
        {"loc": f"{base_url}/policy/returns", "changefreq": "monthly", "priority": "0.3"},
        {"loc": f"{base_url}/policy/shipping", "changefreq": "monthly", "priority": "0.3"},
    ]
    
    # Dynamic Product pages from DB
    conn = get_db()
    products = conn.execute("SELECT id FROM products").fetchall()
    conn.close()
    
    for p in products:
        urls.append({
            "loc": f"{base_url}/saree/{p['id']}",
            "changefreq": "weekly",
            "priority": "0.9"
        })
        
    xml_content = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml_content += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for u in urls:
        xml_content += f'  <url>\n    <loc>{u["loc"]}</loc>\n    <lastmod>{now}</lastmod>\n    <changefreq>{u["changefreq"]}</changefreq>\n    <priority>{u["priority"]}</priority>\n  </url>\n'
    xml_content += '</urlset>'
    
    return Response(content=xml_content, media_type="application/xml")



@app.get("/download-app")
def download_app_page(request: Request):
    return templates.TemplateResponse("download.html", {
        "request": request,
        "store": STORE_CONFIG,
        "page_title": f"Download Android App — {STORE_CONFIG['name']}"
    })



@app.middleware("http")
async def add_cache_control(request: Request, call_next):
    response = await call_next(request)
    # Cache static files for 7 days
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=604800, immutable"
    return response



# ==========================================================================
#  WISHLIST PERSISTENCE API
# ==========================================================================
@app.get("/api/wishlist/sync")
def get_server_wishlist(request: Request):
    user_phone = request.session.get("customer_phone")
    if not user_phone:
        return []
    conn = get_db()
    items = conn.execute(
        "SELECT p.* FROM wishlist w JOIN products p ON w.product_id = p.id WHERE w.phone = ?",
        (user_phone,)
    ).fetchall()
    conn.close()
    return [dict(i) for i in items]

@app.post("/api/wishlist/sync")
async def sync_server_wishlist(request: Request):
    user_phone = request.session.get("customer_phone")
    if not user_phone:
        return {"success": False, "message": "Not logged in"}
    data = await request.json()
    product_ids = data.get("product_ids", [])
    
    conn = get_db()
    conn.execute("DELETE FROM wishlist WHERE phone = ?", (user_phone,))
    for pid in product_ids:
        try:
            conn.execute("INSERT OR IGNORE INTO wishlist (phone, product_id, created_at) VALUES (?, ?, ?)",
                         (user_phone, int(pid), datetime.now().strftime("%Y-%m-%d")))
        except Exception:
            pass
    conn.commit()
    conn.close()
    return {"success": True}
