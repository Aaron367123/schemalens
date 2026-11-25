"""A tiny, fully known "shop" database used across the test suite.

Ground truth:
  PKs  categories(category_id), products(product_id), customers(customer_id),
       orders(order_id), order_items(order_id, product_id)
  FKs  products.category_id -> categories.category_id
       orders.customer_id   -> customers.customer_id   (2 orphan rows, value 999)
       order_items.order_id   -> orders.order_id
       order_items.product_id -> products.product_id
Traps:
  order_items.qty holds 1..4, which is contained in categories.category_id (1..4)
  orders.rating holds 1..5
Planted quality problems:
  customers.country: 'canada' (case variant of 'Canada'), ' USA' (whitespace)
  orders.order_date: two values written MM/DD/YYYY among ISO dates
  orders.status: both NULL and '' for missing values
  products.price: one 'TBD' in a numeric column
"""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path

TRUE_PKS = {
    "categories": ("category_id",),
    "products": ("product_id",),
    "customers": ("customer_id",),
    "orders": ("order_id",),
    "order_items": ("order_id", "product_id"),
}
TRUE_FKS = {
    ("products", "category_id", "categories", "category_id"),
    ("orders", "customer_id", "customers", "customer_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "product_id", "products", "product_id"),
}

SCHEMA = """
CREATE TABLE categories (category_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE products (
  product_id INTEGER PRIMARY KEY, name TEXT, category_id INTEGER REFERENCES categories(category_id),
  price REAL, sku TEXT);
CREATE TABLE customers (
  customer_id INTEGER PRIMARY KEY, email TEXT, first_name TEXT, country TEXT, signup_date TEXT);
CREATE TABLE orders (
  order_id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(customer_id),
  order_date TEXT, status TEXT, rating INTEGER);
CREATE TABLE order_items (
  order_id INTEGER REFERENCES orders(order_id), product_id INTEGER REFERENCES products(product_id),
  qty INTEGER, PRIMARY KEY (order_id, product_id));
"""

FIRST = ["Ana", "Ben", "Chloe", "Dev", "Eli", "Fatima", "Grace", "Hiro", "Ivan", "Jade"]
COUNTRIES = ["Canada", "USA", "Mexico", "Canada", "USA"]


def build_shop(path: str | Path) -> Path:
    path = Path(path)
    if path.exists():
        path.unlink()
    rng = random.Random(42)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO categories VALUES (?,?)",
                    [(1, "Books"), (2, "Games"), (3, "Music"), (4, "Garden")])
    products = []
    for i in range(1, 13):
        price = "TBD" if i == 7 else round(5 + i * 2.25, 2)
        products.append((i, f"Product {i}", (i % 4) + 1, price, f"SKU-{1000 + i}"))
    con.executemany("INSERT INTO products VALUES (?,?,?,?,?)", products)
    customers = []
    for i in range(1, 31):
        country = COUNTRIES[i % 5]
        if i == 5:
            country = "canada"
        if i == 9:
            country = " USA"
        customers.append((i, f"user{i}@example.com", FIRST[i % 10], country, f"2023-{(i % 12) + 1:02d}-{(i % 27) + 1:02d}"))
    con.executemany("INSERT INTO customers VALUES (?,?,?,?,?)", customers)
    orders = []
    for i in range(1, 81):
        cust = 999 if i in (13, 57) else rng.randint(1, 30)
        date = f"2024-{(i % 12) + 1:02d}-{(i % 28) + 1:02d}"
        if i in (20, 40):
            date = f"{(i % 12) + 1:02d}/{(i % 28) + 1:02d}/2024"
        status = rng.choice(["shipped", "shipped", "pending", "cancelled"])
        if i in (3, 33):
            status = None
        if i in (4, 44):
            status = ""
        orders.append((100 + i, cust, date, status, rng.randint(1, 5)))
    con.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", orders)
    items = set()
    while len(items) < 150:
        items.add((100 + rng.randint(1, 80), rng.randint(1, 12)))
    con.executemany("INSERT INTO order_items VALUES (?,?,?)",
                    [(o, p, rng.randint(1, 4)) for o, p in sorted(items)])
    con.commit()
    con.close()
    return path
