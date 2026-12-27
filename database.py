"""
Divya's Collection - SQLite layer.

The schema below is the SAME as the database that already ships with the shop
(sarees_shop.db), plus a full repair pass for copies of the database that come
from an older version of the code.

Why that repair pass exists: an older sarees_shop.db was created before the
shop gained variants, work type, occasion, discounts, review moderation,
coupon on/off, UPI references and a customers password. ``init_db()`` inserts
the starter coupons with an ``active`` column, so on such a database the app
died on startup with

    sqlite3.OperationalError: table coupons has no column named active

and every page was down, because ``init_db()`` runs before the server takes
its first request. The columns are therefore added, idempotently, before
anything is inserted or read.

Also fixed here: the database file used to be resolved from the shell's
current directory, so starting uvicorn from anywhere other than the project
folder silently created a second, empty shop (no products, no orders, empty
admin). It now always lives next to this file, like static/ and templates/ do.

Everything is additive: no column is ever dropped and no row is rewritten
except the legacy photo URLs and the HS- SKUs described below.
"""

import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.environ.get("SAREES_DB") or os.path.join(BASE_DIR, "sarees_shop.db")


def get_db():
    conn = sqlite3.connect(DB_NAME, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _column_exists(cursor, table, column):
    try:
        return any(row[1] == column for row in cursor.execute(f"PRAGMA table_info({table})"))
    except sqlite3.OperationalError:
        return False


def _ensure_column(cursor, table, column, decl):
    """Add a column to a pre-existing table when it is missing."""
    if not _column_exists(cursor, table, column):
        try:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        except sqlite3.OperationalError:
            pass


# Demo photos the first version of the shop hot-linked from a stock-photo
# site. One of those addresses now returns 404, so the shop carries the images
# itself and the old rows are pointed at the bundled copies.
LEGACY_PHOTOS = {
    "photo-1610030469983-98e550d6193c": "/static/uploads/seed-crimson-silk.jpg",
    "photo-1617627143750-d86bc21e42bb": "/static/uploads/seed-organza.jpg",
    "photo-1583391733956-6c78276477e2": "/static/uploads/seed-paithani.jpg",
    "photo-1609357605129-26f69add5d6e": "/static/uploads/seed-cotton.jpg",
}


def _rename_legacy_skus(cursor):
    """SKUs created before the rename read HS- (Home Sarees); make them DC-."""
    try:
        rows = cursor.execute("SELECT id, sku FROM products WHERE sku LIKE 'HS-%'").fetchall()
    except sqlite3.OperationalError:
        return
    for row in rows:
        new_sku = "DC-" + str(row[1])[3:]
        try:
            cursor.execute("UPDATE products SET sku = ? WHERE id = ?", (new_sku, row[0]))
        except sqlite3.IntegrityError:
            continue


def _repair_remote_media(cursor):
    for table, column in (("product_media", "url"), ("banners", "image_url")):
        for stock_id, local_path in LEGACY_PHOTOS.items():
            try:
                cursor.execute(
                    f"UPDATE {table} SET {column} = ? WHERE {column} LIKE ?", (local_path, f"%{stock_id}%")
                )
            except sqlite3.OperationalError:
                pass


def _migrate(cursor):
    """Add every column the storefront reads but an older database may miss."""
    # products - the fields added after the first release
    _ensure_column(cursor, "products", "discount_pct", "INTEGER DEFAULT 0")
    _ensure_column(cursor, "products", "fabric", "TEXT")
    _ensure_column(cursor, "products", "saree_length", "TEXT DEFAULT '5.5m Saree + 0.8m Blouse'")
    _ensure_column(cursor, "products", "blouse_info", "TEXT DEFAULT 'Included (Unstitched matching blouse)'")
    _ensure_column(cursor, "products", "color", "TEXT")
    _ensure_column(cursor, "products", "variants_json", "TEXT DEFAULT '[]'")
    _ensure_column(cursor, "products", "work_type", "TEXT")
    _ensure_column(cursor, "products", "occasion", "TEXT")
    _ensure_column(cursor, "products", "wash_care", "TEXT DEFAULT 'Dry Clean Only'")
    _ensure_column(cursor, "products", "stock", "INTEGER DEFAULT 10")
    _ensure_column(cursor, "products", "tags", "TEXT DEFAULT 'New Arrival'")
    _ensure_column(cursor, "products", "created_at", "TEXT")

    # reviews - moderation + the "helpful" counter + the report flag
    _ensure_column(cursor, "reviews", "photo_url", "TEXT")
    _ensure_column(cursor, "reviews", "verified_purchase", "INTEGER DEFAULT 1")
    _ensure_column(cursor, "reviews", "helpful_count", "INTEGER DEFAULT 0")
    _ensure_column(cursor, "reviews", "reported", "INTEGER DEFAULT 0")
    _ensure_column(cursor, "reviews", "approved", "INTEGER DEFAULT 1")
    _ensure_column(cursor, "reviews", "created_at", "TEXT")

    # orders - UPI reference, rejection reason, last update, stock bookkeeping
    _ensure_column(cursor, "orders", "status", "TEXT DEFAULT 'Awaiting Owner Approval'")
    _ensure_column(cursor, "orders", "shipping", "REAL DEFAULT 0")
    _ensure_column(cursor, "orders", "upi_ref", "TEXT")
    _ensure_column(cursor, "orders", "rejection_reason", "TEXT")
    _ensure_column(cursor, "orders", "updated_at", "TEXT")
    _ensure_column(cursor, "orders", "stock_restored", "INTEGER DEFAULT 0")

    # coupons - an on/off switch
    _ensure_column(cursor, "coupons", "active", "INTEGER DEFAULT 1")

    # customers - password login, Google sign-in, loyalty points
    _ensure_column(cursor, "customers", "password", "TEXT")
    _ensure_column(cursor, "customers", "google_sub", "TEXT")
    _ensure_column(cursor, "customers", "loyalty_points", "INTEGER DEFAULT 100")

    # banners - the homepage hero
    _ensure_column(cursor, "banners", "title", "TEXT")
    _ensure_column(cursor, "banners", "subtitle", "TEXT")
    _ensure_column(cursor, "banners", "image_url", "TEXT")
    _ensure_column(cursor, "banners", "link_filter", "TEXT")


def init_db():
    conn.execute("""
        CREATE TABLE IF NOT EXISTS wishlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            product_id INTEGER,
            created_at TEXT,
            UNIQUE(phone, product_id)
        )
    """)
    conn = get_db()
    try:
        c = conn.cursor()

        # ---------- Products ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS products
               (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   sku TEXT UNIQUE,
                   title TEXT NOT NULL,
                   description TEXT,
                   mrp REAL NOT NULL,
                   price REAL NOT NULL,
                   discount_pct INTEGER DEFAULT 0,
                   fabric TEXT,
                   saree_length TEXT DEFAULT '5.5 meters + 0.8m blouse piece',
                   blouse_info TEXT DEFAULT 'Included (Unstitched matching blouse)',
                   color TEXT,
                   variants_json TEXT DEFAULT '[]',
                   work_type TEXT,
                   occasion TEXT,
                   wash_care TEXT DEFAULT 'Dry Clean Only',
                   stock INTEGER DEFAULT 10,
                   tags TEXT DEFAULT 'New Arrival',
                   created_at TEXT
               )'''
        )

        # ---------- Product Media (Front, Pallu, Border, Blouse, Extra, Video) ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS product_media (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   product_id INTEGER,
                   media_type TEXT DEFAULT 'image',
                   label TEXT DEFAULT 'Front View',
                   url TEXT NOT NULL,
                   FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
               )'''
        )

        # ---------- Reviews ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS reviews (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   product_id INTEGER,
                   customer_name TEXT,
                   rating INTEGER,
                   comment TEXT,
                   photo_url TEXT,
                   verified_purchase INTEGER DEFAULT 1,
                   helpful_count INTEGER DEFAULT 0,
                   reported INTEGER DEFAULT 0,
                   approved INTEGER DEFAULT 1,
                   created_at TEXT,
                   FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
               )'''
        )

        # ---------- Orders ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS orders (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   order_code TEXT UNIQUE,
                   customer_name TEXT,
                   phone TEXT,
                   email TEXT,
                   address TEXT,
                   pincode TEXT,
                   items_json TEXT,
                   subtotal REAL,
                   discount REAL,
                   shipping REAL,
                   total REAL,
                   payment_method TEXT,
                   upi_ref TEXT,
                   status TEXT DEFAULT 'Awaiting Owner Approval',
                   rejection_reason TEXT,
                   updated_at TEXT,
                   stock_restored INTEGER DEFAULT 0,
                   created_at TEXT
               )'''
        )

        # ---------- Coupons ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS coupons (
                   code TEXT PRIMARY KEY,
                   discount_pct INTEGER,
                   max_discount REAL,
                   active INTEGER DEFAULT 1
               )'''
        )

        # ---------- Homepage Banners ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS banners (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT,
                   subtitle TEXT,
                   image_url TEXT,
                   link_filter TEXT
               )'''
        )

        # ---------- Customers ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS customers (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   name TEXT NOT NULL,
                   phone TEXT UNIQUE,
                   email TEXT,
                   address TEXT,
                   pincode TEXT,
                   password TEXT,
                   google_sub TEXT,
                   loyalty_points INTEGER DEFAULT 100
               )'''
        )

        # ---------- Saved address book ----------
        c.execute(
            '''CREATE TABLE IF NOT EXISTS addresses (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   phone TEXT NOT NULL,
                   name TEXT,
                   address TEXT NOT NULL,
                   pincode TEXT,
                   created_at TEXT
               )'''
        )

        # ---------- Repair a database created by an older version ----------
        _migrate(c)
        _repair_remote_media(c)
        _rename_legacy_skus(c)

        try:
            c.execute("CREATE INDEX IF NOT EXISTS idx_media_product ON product_media(product_id)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_review_product ON reviews(product_id)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders(phone)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_address_phone ON addresses(phone)")
            
            # Wishlist table for cross-device persistence
            c.execute("""
                CREATE TABLE IF NOT EXISTS wishlist (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT,
                    product_id INTEGER,
                    created_at TEXT,
                    UNIQUE(phone, product_id)
                )
            """)
        except sqlite3.OperationalError:
            pass

        conn.commit()

        # ---------- Seed a fresh shop ----------
        if c.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
            seed_data(conn)
        else:
            ensure_banners(conn)

        # Make sure the two starter coupons always exist, even on an older db.
        for code, pct, cap in (("WELCOME10", 10, 1000), ("FESTIVE15", 15, 2000)):
            c.execute(
                "INSERT OR IGNORE INTO coupons (code, discount_pct, max_discount, active) VALUES (?, ?, ?, 1)",
                (code, pct, cap),
            )
        
    finally:
        conn.close()


DEMO_BANNERS = [
    ("Royal Banarasi & Paithani Edit", "Flat 20% Off on Bridal & Festive Weaves",
     "/static/uploads/seed-crimson-silk.jpg", "Silk"),
    ("Handloom Cotton & Linen", "Breezy Everyday Elegance Starting \u20b91,499",
     "/static/uploads/seed-cotton.jpg", "Cotton"),
    ("Designer Georgette & Chiffon", "Lightweight Party & Reception Drapes",
     "/static/uploads/seed-organza.jpg", "Georgette"),
]


def ensure_banners(conn):
    """An existing shop with no banners would show an empty hero - fill it."""
    c = conn.cursor()
    try:
        empty = c.execute("SELECT COUNT(*) FROM banners").fetchone()[0] == 0
    except sqlite3.OperationalError:
        return
    if empty:
        c.executemany(
            "INSERT INTO banners (title, subtitle, image_url, link_filter) VALUES (?, ?, ?, ?)",
            DEMO_BANNERS,
        )
        


    conn.commit()


def seed_data(conn):
    import json

    c = conn.cursor()
    now = datetime.now().strftime("%Y-%m-%d")

    # Seed Coupons
    c.execute("INSERT OR IGNORE INTO coupons (code, discount_pct, max_discount, active) VALUES ('WELCOME10', 10, 1000, 1)")
    c.execute("INSERT OR IGNORE INTO coupons (code, discount_pct, max_discount, active) VALUES ('FESTIVE15', 15, 2000, 1)")

    # Seed Banners
    c.executemany(
        "INSERT INTO banners (title, subtitle, image_url, link_filter) VALUES (?, ?, ?, ?)", DEMO_BANNERS
    )

    # Seed Sample Sarees
    sample_sarees = [
        ("DC-101", "Royal Crimson Kanjeevaram Pure Silk Saree",
         "Handwoven pure mulberry Kanjeevaram silk saree featuring intricate antique gold zari temple border and rich floral brocade pallu.",
         8999, 6499, 28, "Silk", "5.5m Saree + 0.8m Blouse", "Included (Unstitched Brocade)", "Crimson Red",
         json.dumps(["Crimson Red", "Emerald Green", "Royal Blue"]), "Zari", "Wedding", "Dry Clean Only", 8,
         "Bestseller,Trending", now,
         [("Front View", "/static/uploads/seed-crimson-silk.jpg"),
          ("Pallu & Border", "/static/uploads/seed-organza.jpg"),
          ("Close-up Weave", "/static/uploads/seed-paithani.jpg")]),

        ("DC-102", "Pastel Peach Organza Floral Embroidered Saree",
         "Feather-light sheer organza drape adorned with delicate resham threadwork and scalloped pearl border. Ideal for daytime festivities.",
         4500, 3150, 30, "Organza", "5.5m Saree + 0.8m Blouse", "Included (Satin Silk)", "Peach",
         json.dumps(["Peach", "Mint Green", "Lavender"]), "Embroidery", "Party", "Gentle Hand Wash / Dry Clean", 12,
         "New Arrival,Trending", now,
         [("Front View", "/static/uploads/seed-organza.jpg"),
          ("Border Detail", "/static/uploads/seed-crimson-silk.jpg")]),

        ("DC-103", "Mustard & Maroon Pure Handloom Paithani Silk",
         "Authentic Maharashtrian Paithani weave with traditional peacock motifs on the pallu and muniya border.",
         12500, 9500, 24, "Silk", "5.5m Saree + 0.8m Blouse", "Included (Contrast Maroon)", "Mustard Yellow",
         json.dumps(["Mustard Yellow", "Magenta", "Peacock Blue"]), "Handwork", "Festive", "Dry Clean Only", 3,
         "Bestseller", now,
         [("Front View", "/static/uploads/seed-paithani.jpg"),
          ("Pallu View", "/static/uploads/seed-crimson-silk.jpg")]),

        ("DC-104", "Indigo Block-Printed Mulmul Pure Cotton Saree",
         "Soft breathable 100-count mulmul cotton with traditional hand-block prints and playful tassel pallu for all-day comfort.",
         2499, 1699, 32, "Cotton", "5.5m Saree + 0.8m Blouse", "Included (Printed Cotton)", "Indigo Blue",
         json.dumps(["Indigo Blue", "Rust Orange", "Olive"]), "Printed", "Daily Wear", "Cold Machine / Hand Wash", 20,
         "New Arrival", now,
         [("Front View", "/static/uploads/seed-cotton.jpg"),
          ("Close-up Print", "/static/uploads/seed-paithani.jpg")]),

        ("DC-105", "SC NX - S Raj Laxmi Yellow-Green & Earthy Brown Floral Brocade Saree",
         "All-over woven botanical jaal pattern in warm chartreuse-olive, gold, and earthy brown tones. Richly patterned zari border with delicate beaded edge trim and corner tassels.",
         1900, 999, 47, "Silk", "5.5m Saree + 0.8m Blouse", "Included (Unstitched Emerald-Green Geometric-Embroidered Blouse)", "Chartreuse Yellow-Green",
         json.dumps(["Yellow-Green", "Earth Brown", "Emerald Green"]), "Zari", "Festive", "Dry Clean Only", 4,
         "New Arrival,Bestseller", now,
         [("Front View", "https://lh3.googleusercontent.com/gg/AATV_T68OL7kmJSW5mfkQj1onRca8c1K8_xBPDv81v1wiHg7Viga8hkLfw_S7FRHPpROdK8dHTHZFB3n8cfh_p3utQ5oLX_JqXnPx-gVfOME1r_LCXGZWP6HL7MZ1gbwfuftk-Vu4PF9P9W49h7ad7umfvt9vwPhuT2i-jZfBcL7C8q6cFc9XacqQ6JoMEw95qMp38H5ESH6DdS-O-KRap-fML6zSso0rBnJg-H_Z7y4mrd49U5GaKeRlAmkV0b9fIk_4HrgIUlZhEcbqfIa1lqbk7VgFx5_fK24jzc"),
          ("Pallu & Border", "https://lh3.googleusercontent.com/gg/AATV_T6czMh1-sdnrvpeIZ4b_4hc8tAsKEQVSUI0YMXEl6RLM1IphCOpRCcT1ae0njaNp1I9YrD75Y4myxiCcHhNdMNHzqZHSsS_PRDuPoDSvDy2dOxP-gURWQeDXrS-Rst9RoSOUj9ClnY_RXI0kXzhecrLnYEIYyEJ4AH84PHoBX0tDUr0IjlTpk1SzZYhqtskW9QMqCMYy8ZJjpnuYZLTaUyEYNgbuHkr5jEDqtkoAu89MByUQssNKIJ9r0b-aly-wco6xS3vRzpz2QYEpHvnEasUj3-Rsedex1Q"),
          ("Weave Detail", "https://lh3.googleusercontent.com/gg/AATV_T6VynUZXAQBgAS1-tOCNtlEyhWe0F28AIDPbKDbkIMen6qJapHpBYjj3wzVs7_ArnMQIjPHdda1hl36FGpnZc_7Enn1lOq4maXC8utfsTp9yLOD07F93OwGxPwCfaXt-aDjLbuyUparPy7SwZV_VOEWnwMks9V3NPeKQYgzrwtpNFbAdNWtw91Mz0tvPSICvXmgiq4yomU5o1SW1Sef0roVgPLdXmbmTcU5K-zvbG9r41OE-t0XS8uTMOAwvTismVExWjqkV5DU3X8v12SZOXM0chzZvZ9Nxe0"),
          ("Close-up", "https://lh3.googleusercontent.com/gg/AATV_T5F1verq0vmKqeGCAZCkPzQ--lAyUw6XKKzCZEnRlSVy0obAE9Uyv_MHZdBzdofyeON9Tx0cMceYw5ZC8-CIXpM0YMNqBzm1CvguxGH9u7MiQ3a1Npuaq9Zen-uCtFSX5LHtmk0H-Ilb7tgX94WF4jJsnbqhADWJByewW-KoSRMC04crhrkZzVOPcNRb2eKZ4h735mNynRhltyeOsUdG7kuZ4d3XgA4hJV_c3oCAnaiZa7fDyYOS7SQkQu5X5zh5GlFju90wNG-E_pF24w_KY1cYK8Yy7Ob3LI")]),
    ]

    for s in sample_sarees:
        media_list = s[-1]
        c.execute(
            '''INSERT INTO products
               (sku, title, description, mrp, price, discount_pct, fabric, saree_length, blouse_info,
                color, variants_json, work_type, occasion, wash_care, stock, tags, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            s[:-1],
        )
        pid = c.lastrowid
        for label, url in media_list:
            c.execute(
                "INSERT INTO product_media (product_id, media_type, label, url) VALUES (?, 'image', ?, ?)",
                (pid, label, url),
            )
        c.execute(
            '''INSERT INTO reviews (product_id, customer_name, rating, comment, verified_purchase,
                                    helpful_count, approved, created_at)
               VALUES (?, 'Priya Kulkarni', 5,
                       'The fabric quality and zari shine look even richer in person. Fast delivery!',
                       1, 14, 1, ?)''',
            (pid, now),
        )

    


    conn.commit()


if __name__ == "__main__":
    init_db()
    print("Database ready:", os.path.abspath(DB_NAME))
