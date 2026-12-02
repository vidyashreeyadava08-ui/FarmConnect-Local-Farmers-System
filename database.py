
import sqlite3
import os


DATABASE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "farmers.db"
)


def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(app):
    connection = get_db_connection()

    try:
        # FARMERS TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS farmers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                phone TEXT,
                location TEXT
            )
        """)

        # CUSTOMERS TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                phone TEXT
            )
        """)

        # CROPS TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS crops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER,
                crop_name TEXT NOT NULL,
                quantity REAL,
                price REAL,
                location TEXT,
                image TEXT,
                FOREIGN KEY (farmer_id) REFERENCES farmers(id)
            )
        """)

        # CHECK EXISTING CROP COLUMNS
        crop_columns = [
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(crops)"
            ).fetchall()
        ]

        if "expected_harvest_date" not in crop_columns:
            connection.execute("""
                ALTER TABLE crops
                ADD COLUMN expected_harvest_date TEXT
            """)

        if "description" not in crop_columns:
            connection.execute("""
                ALTER TABLE crops
                ADD COLUMN description TEXT
            """)

        # CUSTOMER CART TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS cart (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                crop_id INTEGER NOT NULL,
                quantity REAL NOT NULL CHECK(quantity > 0),
                UNIQUE(customer_id, crop_id),
                FOREIGN KEY (customer_id)
                    REFERENCES customers(id),
                FOREIGN KEY (crop_id)
                    REFERENCES crops(id)
            )
        """)

        # ORDERS TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                total_amount REAL NOT NULL,
                status TEXT DEFAULT 'Pending',
                created_at TEXT NOT NULL,
                FOREIGN KEY (customer_id)
                    REFERENCES customers(id)
            )
        """)

        # ORDER ITEMS TABLE
        connection.execute("""
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                crop_id INTEGER,
                crop_name TEXT NOT NULL,
                quantity REAL NOT NULL,
                price REAL NOT NULL,
                FOREIGN KEY (order_id)
                    REFERENCES orders(id),
                FOREIGN KEY (crop_id)
                    REFERENCES crops(id)
            )
        """)

        connection.commit()
        print("SQLite database connected successfully!")

    except Exception as error:
        connection.rollback()
        print("DATABASE ERROR:", error)
        raise

    finally:
        connection.close()
