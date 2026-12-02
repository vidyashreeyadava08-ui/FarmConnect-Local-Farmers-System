
import os
import uuid
import json
from datetime import datetime
from urllib.request import urlopen
from urllib.parse import urlencode

from flask import (
    Flask, render_template, request,
    redirect, session, url_for
)

from werkzeug.security import (
    generate_password_hash, check_password_hash
)

from werkzeug.utils import secure_filename

from database import initialize_database, get_db_connection


app = Flask(__name__)
app.secret_key = "local_farmers_development_key_2026"

# ==========================================
# PHOTO UPLOAD SETTINGS
# ==========================================

app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "uploads"
)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

initialize_database(app)


# ==========================================
# SAFELY UPDATE EXISTING DATABASE COLUMNS
# ==========================================

def update_database_columns():
    connection = get_db_connection()

    try:
        columns = [
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(crops)"
            ).fetchall()
        ]

        if "expected_harvest_date" not in columns:
            connection.execute("""
                ALTER TABLE crops
                ADD COLUMN expected_harvest_date TEXT
            """)

        if "description" not in columns:
            connection.execute("""
                ALTER TABLE crops
                ADD COLUMN description TEXT
            """)

        connection.commit()

    finally:
        connection.close()


update_database_columns()


# ==========================================
# WEATHER FUNCTION - OPEN METEO
# ==========================================

def get_weather_for_location(location):

    try:
        geo_params = urlencode({
            "name": location,
            "count": 1,
            "language": "en",
            "format": "json"
        })

        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?"
            + geo_params
        )

        with urlopen(geo_url, timeout=8) as response:
            geo_data = json.loads(
                response.read().decode("utf-8")
            )

        results = geo_data.get("results", [])

        if not results:
            return {"error": "Location not found"}

        place = results[0]

        weather_params = urlencode({
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "current": (
                "temperature_2m,relative_humidity_2m,"
                "precipitation,rain,weather_code,wind_speed_10m"
            ),
            "hourly": "precipitation_probability",
            "forecast_days": 1,
            "timezone": "auto"
        })

        weather_url = (
            "https://api.open-meteo.com/v1/forecast?"
            + weather_params
        )

        with urlopen(weather_url, timeout=8) as response:
            weather_data = json.loads(
                response.read().decode("utf-8")
            )

        current = weather_data.get("current", {})
        hourly = weather_data.get("hourly", {})

        times = hourly.get("time", [])
        probabilities = hourly.get(
            "precipitation_probability", []
        )

        current_time = current.get("time", "")
        current_hour = current_time[:13]

        start_index = 0

        for i, time in enumerate(times):
            if time[:13] >= current_hour:
                start_index = i
                break

        next_six_hours = probabilities[
            start_index:start_index + 6
        ]

        rain_probability = (
            max(next_six_hours)
            if next_six_hours else None
        )

        weather_codes = {
            0: "Clear sky",
            1: "Mainly clear",
            2: "Partly cloudy",
            3: "Overcast",
            45: "Fog",
            48: "Depositing fog",
            51: "Light drizzle",
            53: "Moderate drizzle",
            55: "Heavy drizzle",
            61: "Slight rain",
            63: "Moderate rain",
            65: "Heavy rain",
            71: "Light snowfall",
            73: "Moderate snowfall",
            75: "Heavy snowfall",
            80: "Rain showers",
            81: "Moderate rain showers",
            82: "Violent rain showers",
            95: "Thunderstorm",
            96: "Thunderstorm with hail",
            99: "Severe thunderstorm with hail"
        }

        code = current.get("weather_code")

        return {
            "location": place.get("name", location),
            "temperature": current.get("temperature_2m"),
            "humidity": current.get("relative_humidity_2m"),
            "rainfall": current.get("precipitation"),
            "wind_speed": current.get("wind_speed_10m"),
            "rain_probability": rain_probability,
            "condition": weather_codes.get(code, "Unknown"),
            "updated_at": current_time,
            "error": None
        }

    except Exception as error:
        print("WEATHER ERROR:", error)

        return {
            "error": "Weather information is temporarily unavailable"
        }


# ==========================================
# IMAGE UPLOAD FUNCTIONS
# ==========================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


def save_crop_image(image):

    if not image or not image.filename:
        return None

    if not allowed_file(image.filename):
        raise ValueError(
            "Use JPG, JPEG, PNG or WEBP images only."
        )

    safe_name = secure_filename(image.filename)
    extension = safe_name.rsplit(".", 1)[1].lower()

    image_filename = f"{uuid.uuid4().hex}.{extension}"

    image.save(os.path.join(
        app.config["UPLOAD_FOLDER"],
        image_filename
    ))

    return image_filename


# ==========================================
# HOME PAGE
# ==========================================

@app.route("/")
def home():
    return render_template("index.html")


# ==========================================
# FARMER REGISTRATION
# ==========================================

@app.route("/farmer-register", methods=["GET", "POST"])
def farmer_register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()
        location = request.form.get("location", "").strip()

        if not all([name, email, password, phone, location]):
            return "Please fill in all fields.", 400

        if len(password) < 8:
            return "Password must contain at least 8 characters.", 400

        hashed_password = generate_password_hash(password)
        connection = get_db_connection()

        try:
            existing = connection.execute(
                "SELECT id FROM farmers WHERE email = ?",
                (email,)
            ).fetchone()

            if existing:
                return "Email already registered. Please log in."

            cursor = connection.execute("""
                INSERT INTO farmers
                (name, email, password, phone, location)
                VALUES (?, ?, ?, ?, ?)
            """, (
                name, email, hashed_password, phone, location
            ))

            connection.commit()

            session.clear()
            session["farmer_id"] = cursor.lastrowid
            session["farmer_name"] = name

            return redirect(url_for("farmer_dashboard"))

        except Exception as error:
            connection.rollback()
            print("FARMER REGISTRATION ERROR:", error)
            return "Registration failed.", 500

        finally:
            connection.close()

    return render_template("farmer_register.html")


# ==========================================
# FARMER LOGIN
# ==========================================

@app.route("/farmer-login", methods=["GET", "POST"])
def farmer_login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            return "Please enter email and password.", 400

        connection = get_db_connection()

        try:
            farmer = connection.execute("""
                SELECT * FROM farmers
                WHERE email = ?
            """, (email,)).fetchone()

            if farmer and check_password_hash(
                farmer["password"], password
            ):

                session.clear()
                session["farmer_id"] = farmer["id"]
                session["farmer_name"] = farmer["name"]

                return redirect(url_for("farmer_dashboard"))

            return "Invalid email or password. Please try again.", 401

        finally:
            connection.close()

    return render_template("farmer_login.html")


# ==========================================
# FARMER DASHBOARD WITH LIVE WEATHER
# ==========================================

@app.route("/farmer-dashboard")
def farmer_dashboard():

    if "farmer_id" not in session:
        return redirect(url_for("farmer_login"))

    connection = get_db_connection()

    try:
        crops = connection.execute("""
            SELECT * FROM crops
            WHERE farmer_id = ?
            ORDER BY id DESC
        """, (session["farmer_id"],)).fetchall()

    finally:
        connection.close()

    weather_by_location = {}

    for crop in crops:

        location = (crop["location"] or "").strip()

        if location and location not in weather_by_location:
            weather_by_location[location] = (
                get_weather_for_location(location)
            )

    return render_template(
        "farmer_dashboard.html",
        crops=crops,
        weather_by_location=weather_by_location
    )


# ==========================================
# ADD CROP
# ==========================================

@app.route("/add-crop", methods=["POST"])
def add_crop():

    if "farmer_id" not in session:
        return redirect(url_for("farmer_login"))

    crop_name = request.form.get("crop_name", "").strip()
    description = request.form.get("description", "").strip()
    quantity = request.form.get("quantity", "")
    price = request.form.get("price", "")
    location = request.form.get("location", "").strip()

    expected_harvest_date = request.form.get(
        "expected_harvest_date", ""
    ).strip()

    if not all([
        crop_name, quantity, price,
        location, expected_harvest_date
    ]):
        return "Please fill in all required crop details.", 400

    try:
        datetime.strptime(expected_harvest_date, "%Y-%m-%d")

        quantity = float(quantity)
        price = float(price)

        if quantity <= 0 or price <= 0:
            return "Quantity and price must be greater than zero.", 400

    except ValueError:
        return "Please enter a valid date, quantity and price.", 400

    image = request.files.get("image")
    image_filename = None

    try:
        image_filename = save_crop_image(image)

    except ValueError as error:
        return str(error), 400

    connection = get_db_connection()

    try:
        connection.execute("""
            INSERT INTO crops
            (
                farmer_id, crop_name, description, quantity,
                price, location, image, expected_harvest_date
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session["farmer_id"],
            crop_name,
            description,
            quantity,
            price,
            location,
            image_filename,
            expected_harvest_date
        ))

        connection.commit()

        return redirect(url_for("farmer_dashboard"))

    except Exception as error:
        connection.rollback()
        print("CROP ERROR:", error)

        if image_filename:
            image_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                image_filename
            )

            if os.path.isfile(image_path):
                os.remove(image_path)

        return "Unable to add crop.", 500

    finally:
        connection.close()


# ==========================================
# EDIT CROP
# ==========================================

@app.route("/edit-crop/<int:crop_id>", methods=["GET", "POST"])
def edit_crop(crop_id):

    if "farmer_id" not in session:
        return redirect(url_for("farmer_login"))

    connection = get_db_connection()

    try:
        crop = connection.execute("""
            SELECT * FROM crops
            WHERE id = ? AND farmer_id = ?
        """, (crop_id, session["farmer_id"])).fetchone()

        if crop is None:
            return "Crop not found.", 404

        if request.method == "GET":
            return render_template("edit_crop.html", crop=crop)

        crop_name = request.form.get("crop_name", "").strip()
        description = request.form.get("description", "").strip()
        quantity = request.form.get("quantity", "")
        price = request.form.get("price", "")
        location = request.form.get("location", "").strip()

        expected_harvest_date = request.form.get(
            "expected_harvest_date", ""
        ).strip()

        if not all([
            crop_name, quantity, price,
            location, expected_harvest_date
        ]):
            return "Please fill in all required crop details.", 400

        try:
            datetime.strptime(expected_harvest_date, "%Y-%m-%d")

            quantity = float(quantity)
            price = float(price)

            if quantity <= 0 or price <= 0:
                return "Quantity and price must be greater than zero.", 400

        except ValueError:
            return "Please enter a valid date, quantity and price.", 400

        new_image = request.files.get("image")
        new_image_filename = None

        try:
            new_image_filename = save_crop_image(new_image)

        except ValueError as error:
            return str(error), 400

        image_to_save = new_image_filename or crop["image"]

        try:
            connection.execute("""
                UPDATE crops
                SET crop_name = ?,
                    description = ?,
                    quantity = ?,
                    price = ?,
                    location = ?,
                    expected_harvest_date = ?,
                    image = ?
                WHERE id = ? AND farmer_id = ?
            """, (
                crop_name,
                description,
                quantity,
                price,
                location,
                expected_harvest_date,
                image_to_save,
                crop_id,
                session["farmer_id"]
            ))

            connection.commit()

        except Exception:

            connection.rollback()

            if new_image_filename:
                new_path = os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    new_image_filename
                )

                if os.path.isfile(new_path):
                    os.remove(new_path)

            raise

        if new_image_filename and crop["image"]:
            old_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                os.path.basename(crop["image"])
            )

            if os.path.isfile(old_path):
                os.remove(old_path)

        return redirect(url_for("farmer_dashboard"))

    except Exception as error:
        print("EDIT CROP ERROR:", error)
        return "Unable to edit crop. Check the terminal.", 500

    finally:
        connection.close()


# ==========================================
# DELETE CROP
# ==========================================

@app.route("/delete-crop/<int:crop_id>", methods=["POST"])
def delete_crop(crop_id):

    if "farmer_id" not in session:
        return redirect(url_for("farmer_login"))

    connection = get_db_connection()

    try:
        crop = connection.execute("""
            SELECT * FROM crops
            WHERE id = ? AND farmer_id = ?
        """, (crop_id, session["farmer_id"])).fetchone()

        if crop is None:
            return "Crop not found.", 404

        connection.execute("""
            DELETE FROM crops
            WHERE id = ? AND farmer_id = ?
        """, (crop_id, session["farmer_id"]))

        connection.commit()

        if crop["image"]:
            image_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                os.path.basename(crop["image"])
            )

            if os.path.isfile(image_path):
                os.remove(image_path)

        return redirect(url_for("farmer_dashboard"))

    except Exception as error:
        connection.rollback()
        print("DELETE ERROR:", error)
        return "Unable to delete crop.", 500

    finally:
        connection.close()


# ==========================================
# FARMER LOGOUT
# ==========================================

@app.route("/farmer-logout")
def farmer_logout():

    session.clear()

    return redirect(url_for("home"))


# ==========================================
# CUSTOMER REGISTRATION
# ==========================================

@app.route("/customer-register", methods=["GET", "POST"])
def customer_register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        phone = request.form.get("phone", "").strip()

        if not all([name, email, password, phone]):
            return "Please fill in all fields.", 400

        if len(password) < 8:
            return "Password must contain at least 8 characters.", 400

        hashed_password = generate_password_hash(password)

        connection = get_db_connection()

        try:
            existing = connection.execute("""
                SELECT id FROM customers
                WHERE email = ?
            """, (email,)).fetchone()

            if existing:
                return "Email already registered. Please log in.", 409

            cursor = connection.execute("""
                INSERT INTO customers
                (name, email, password, phone)
                VALUES (?, ?, ?, ?)
            """, (name, email, hashed_password, phone))

            connection.commit()

            session.clear()
            session["customer_id"] = cursor.lastrowid
            session["customer_name"] = name

            return redirect(url_for("customer_dashboard"))

        except Exception as error:
            connection.rollback()
            print("CUSTOMER REGISTRATION ERROR:", error)
            return "Customer registration failed.", 500

        finally:
            connection.close()

    return render_template("customer_register.html")


# ==========================================
# CUSTOMER LOGIN
# ==========================================

@app.route("/customer-login", methods=["GET", "POST"])
def customer_login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            return "Please enter email and password.", 400

        connection = get_db_connection()

        try:
            customer = connection.execute("""
                SELECT * FROM customers
                WHERE email = ?
            """, (email,)).fetchone()

            if customer and check_password_hash(
                customer["password"], password
            ):

                session.clear()
                session["customer_id"] = customer["id"]
                session["customer_name"] = customer["name"]

                return redirect(url_for("customer_dashboard"))

            return "Invalid email or password.", 401

        finally:
            connection.close()

    return render_template("customer_login.html")


# ==========================================
# CUSTOMER DASHBOARD / MARKETPLACE
# ==========================================

@app.route("/customer-dashboard")
def customer_dashboard():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    search_query = request.args.get("search", "").strip()

    connection = get_db_connection()

    try:
        if search_query:
            crops = connection.execute("""
                SELECT crops.*, farmers.name AS farmer_name
                FROM crops
                LEFT JOIN farmers ON crops.farmer_id = farmers.id
                WHERE crops.quantity > 0
                AND (
                    crops.crop_name LIKE ?
                    OR crops.location LIKE ?
                    OR crops.description LIKE ?
                )
                ORDER BY crops.id DESC
            """, (
                f"%{search_query}%",
                f"%{search_query}%",
                f"%{search_query}%"
            )).fetchall()

        else:
            crops = connection.execute("""
                SELECT crops.*, farmers.name AS farmer_name
                FROM crops
                LEFT JOIN farmers ON crops.farmer_id = farmers.id
                WHERE crops.quantity > 0
                ORDER BY crops.id DESC
            """).fetchall()

    finally:
        connection.close()

    return render_template(
        "customer_dashboard.html",
        crops=crops,
        search_query=search_query
    )


# ==========================================
# ADD CROP TO CART
# ==========================================

@app.route("/add-to-cart/<int:crop_id>", methods=["POST"])
def add_to_cart(crop_id):

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    try:
        quantity = float(request.form.get("quantity", "1"))

        if quantity <= 0:
            return "Enter a valid quantity.", 400

    except ValueError:
        return "Enter a valid quantity.", 400

    connection = get_db_connection()

    try:
        crop = connection.execute("""
            SELECT id, quantity FROM crops
            WHERE id = ?
        """, (crop_id,)).fetchone()

        if crop is None:
            return "Crop not found.", 404

        if quantity > crop["quantity"]:
            return "Requested quantity is not available.", 400

        existing = connection.execute("""
            SELECT id, quantity FROM cart
            WHERE customer_id = ? AND crop_id = ?
        """, (session["customer_id"], crop_id)).fetchone()

        if existing:
            new_quantity = existing["quantity"] + quantity

            if new_quantity > crop["quantity"]:
                return "Total cart quantity exceeds available stock.", 400

            connection.execute("""
                UPDATE cart
                SET quantity = ?
                WHERE id = ?
            """, (new_quantity, existing["id"]))

        else:
            connection.execute("""
                INSERT INTO cart
                (customer_id, crop_id, quantity)
                VALUES (?, ?, ?)
            """, (session["customer_id"], crop_id, quantity))

        connection.commit()

        return redirect(url_for("view_cart"))

    except Exception as error:
        connection.rollback()
        print("ADD TO CART ERROR:", error)
        return "Unable to add crop to cart.", 500

    finally:
        connection.close()


# ==========================================
# VIEW CART
# ==========================================

@app.route("/cart")
def view_cart():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    connection = get_db_connection()

    try:
        cart_items = connection.execute("""
            SELECT
                cart.id AS cart_id,
                cart.quantity AS cart_quantity,
                crops.id AS crop_id,
                crops.crop_name,
                crops.price,
                crops.quantity AS available_quantity,
                crops.image,
                crops.location
            FROM cart
            JOIN crops ON cart.crop_id = crops.id
            WHERE cart.customer_id = ?
            ORDER BY cart.id DESC
        """, (session["customer_id"],)).fetchall()

        total = sum(
            item["price"] * item["cart_quantity"]
            for item in cart_items
        )

    finally:
        connection.close()

    return render_template(
        "cart.html",
        cart_items=cart_items,
        total=total
    )


# ==========================================
# UPDATE CART QUANTITY
# ==========================================

@app.route("/update-cart/<int:cart_id>", methods=["POST"])
def update_cart(cart_id):

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    try:
        quantity = float(request.form.get("quantity", ""))

        if quantity <= 0:
            return "Enter a valid quantity.", 400

    except ValueError:
        return "Enter a valid quantity.", 400

    connection = get_db_connection()

    try:
        item = connection.execute("""
            SELECT cart.id, crops.quantity AS available_quantity
            FROM cart
            JOIN crops ON cart.crop_id = crops.id
            WHERE cart.id = ? AND cart.customer_id = ?
        """, (cart_id, session["customer_id"])).fetchone()

        if item is None:
            return "Cart item not found.", 404

        if quantity > item["available_quantity"]:
            return "Requested quantity is not available.", 400

        connection.execute("""
            UPDATE cart
            SET quantity = ?
            WHERE id = ? AND customer_id = ?
        """, (quantity, cart_id, session["customer_id"]))

        connection.commit()

        return redirect(url_for("view_cart"))

    except Exception as error:
        connection.rollback()
        print("UPDATE CART ERROR:", error)
        return "Unable to update cart.", 500

    finally:
        connection.close()


# ==========================================
# REMOVE CART ITEM
# ==========================================

@app.route("/remove-from-cart/<int:cart_id>", methods=["POST"])
def remove_from_cart(cart_id):

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    connection = get_db_connection()

    try:
        connection.execute("""
            DELETE FROM cart
            WHERE id = ? AND customer_id = ?
        """, (cart_id, session["customer_id"]))

        connection.commit()

        return redirect(url_for("view_cart"))

    except Exception as error:
        connection.rollback()
        print("REMOVE CART ERROR:", error)
        return "Unable to remove item.", 500

    finally:
        connection.close()


# ==========================================
# PLACE ORDER
# ==========================================

@app.route("/place-order", methods=["POST"])
def place_order():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    connection = get_db_connection()

    try:
        cart_items = connection.execute("""
            SELECT
                cart.id AS cart_id,
                cart.quantity AS cart_quantity,
                crops.id AS crop_id,
                crops.crop_name,
                crops.price,
                crops.quantity AS available_quantity
            FROM cart
            JOIN crops ON cart.crop_id = crops.id
            WHERE cart.customer_id = ?
        """, (session["customer_id"],)).fetchall()

        if not cart_items:
            return "Your cart is empty.", 400

        total_amount = 0

        for item in cart_items:
            if item["cart_quantity"] > item["available_quantity"]:
                return (
                    f"Not enough stock for {item['crop_name']}. "
                    "Please update your cart."
                ), 400

            total_amount += (
                item["price"] * item["cart_quantity"]
            )

        cursor = connection.execute("""
            INSERT INTO orders
            (customer_id, total_amount, status, created_at)
            VALUES (?, ?, ?, ?)
        """, (
            session["customer_id"],
            total_amount,
            "Pending",
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))

        order_id = cursor.lastrowid

        for item in cart_items:

            connection.execute("""
                INSERT INTO order_items
                (order_id, crop_id, crop_name, quantity, price)
                VALUES (?, ?, ?, ?, ?)
            """, (
                order_id,
                item["crop_id"],
                item["crop_name"],
                item["cart_quantity"],
                item["price"]
            ))

            connection.execute("""
                UPDATE crops
                SET quantity = quantity - ?
                WHERE id = ?
            """, (
                item["cart_quantity"],
                item["crop_id"]
            ))

        connection.execute("""
            DELETE FROM cart
            WHERE customer_id = ?
        """, (session["customer_id"],))

        connection.commit()

        return redirect(url_for("customer_orders"))

    except Exception as error:
        connection.rollback()
        print("PLACE ORDER ERROR:", error)
        return "Unable to place order.", 500

    finally:
        connection.close()


# ==========================================
# CUSTOMER ORDER HISTORY
# ==========================================

@app.route("/customer-orders")
def customer_orders():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    connection = get_db_connection()

    try:
        orders = connection.execute("""
            SELECT * FROM orders
            WHERE customer_id = ?
            ORDER BY id DESC
        """, (session["customer_id"],)).fetchall()

        order_items = {}

        for order in orders:
            order_items[order["id"]] = connection.execute("""
                SELECT * FROM order_items
                WHERE order_id = ?
            """, (order["id"],)).fetchall()

    finally:
        connection.close()

    return render_template(
        "orders.html",
        orders=orders,
        order_items=order_items
    )


# ==========================================
# CUSTOMER LOGOUT
# ==========================================

@app.route("/customer-logout")
def customer_logout():

    session.clear()

    return redirect(url_for("home"))


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
