from flask import session
from werkzeug.security import generate_password_hash
from werkzeug.security import check_password_hash
import mysql.connector
import os
import html
import json
import time
import requests

from dotenv import load_dotenv, set_key
from flask import Flask, jsonify, send_from_directory, request,redirect


# =========================================================
# LOAD ENVIRONMENT VARIABLES
# =========================================================

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

WEATHER_API_KEY = os.getenv("WEATHER_API_KEY")
OPENROUTESERVICE_API_KEY = os.getenv("OPENROUTESERVICE_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")

GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    "gemini-3.6-flash"
)


# =========================================================
# FLASK APP
# =========================================================

app = Flask(__name__)
app.secret_key = "EcoMove_Change_To_A_Random_Secret_Key"


# =========================================================
# ADMIN AUTHENTICATION
# =========================================================

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD_HASH = os.getenv("ADMIN_PASSWORD_HASH", "")


@app.route("/admin/login", methods=["GET"])
def admin_login_page():
    if session.get("is_admin"):
        return redirect("/admin")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-login.html"
    )


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json(silent=True) or {}

    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")

    if not ADMIN_EMAIL or not ADMIN_PASSWORD_HASH:
        return jsonify({
            "success": False,
            "message": "Admin credentials are not configured."
        }), 500

    if (
        email != ADMIN_EMAIL
        or not check_password_hash(ADMIN_PASSWORD_HASH, password)
    ):
        return jsonify({
            "success": False,
            "message": "Invalid admin email or password."
        }), 401

    session.clear()
    session["is_admin"] = True
    session["admin_email"] = ADMIN_EMAIL

    return jsonify({
        "success": True,
        "redirect": "/admin"
    }), 200


@app.route("/admin")
def admin_dashboard_page():
    if not session.get("is_admin"):
        return redirect("/admin/login")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin.html"
    )


@app.route("/api/admin/logout", methods=["POST"])
def admin_logout():
    session.clear()

    return jsonify({
        "success": True,
        "redirect": "/admin/login"
    }), 200


@app.route("/api/current-user", methods=["GET"])
def current_user():
    if not session.get("user_email"):
        return jsonify({
            "logged_in": False
        }), 401

    return jsonify({
        "logged_in": True,
        "user": {
            "name": session.get("user_name"),
            "email": session.get("user_email")
        }
    }), 200

# =========================================================
# ADMIN DASHBOARD - LIVE MYSQL DATA
# =========================================================

@app.route("/api/admin/dashboard-data", methods=["GET"])
def admin_dashboard_data():

    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Dashboard totals
        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM users) AS total_users,
                (SELECT COUNT(*) FROM trip_history) AS total_journeys,
                (SELECT COALESCE(SUM(distance_km), 0)
                 FROM trip_history) AS total_distance,
                (SELECT COALESCE(SUM(co2_saved), 0)
                 FROM trip_history) AS total_co2_saved
        """)

        stats = cursor.fetchone()

        # Latest registered users
        cursor.execute("""
            SELECT name, email, mobile, created_at
            FROM users
            ORDER BY created_at DESC
            LIMIT 5
        """)

        recent_users = cursor.fetchall()

        # Latest saved journeys
        cursor.execute("""
            SELECT
                user_email,
                start_location,
                destination,
                distance_km,
                transport_mode,
                co2_emission,
                co2_saved,
                travel_date
            FROM trip_history
            ORDER BY travel_date DESC
            LIMIT 5
        """)

        recent_journeys = cursor.fetchall()

        # Make database values JSON-compatible
        def clean_rows(rows):
            for row in rows:
                for key, value in row.items():
                    if hasattr(value, "isoformat"):
                        row[key] = value.isoformat()
                    elif value is not None and key in (
                        "distance_km",
                        "co2_emission",
                        "co2_saved"
                    ):
                        row[key] = float(value)
            return rows

        return jsonify({
            "success": True,
            "stats": {
                "total_users": int(stats["total_users"]),
                "total_journeys": int(stats["total_journeys"]),
                "total_distance": float(stats["total_distance"]),
                "total_co2_saved": float(stats["total_co2_saved"])
            },
            "recent_users": clean_rows(recent_users),
            "recent_journeys": clean_rows(recent_journeys)
        }), 200

    except Exception as error:
        print("Admin dashboard data error:", error)

        return jsonify({
            "success": False,
            "message": "Unable to load dashboard data."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()





# =========================================================
# BASIC FRONTEND ROUTES
# =========================================================

@app.route("/")
def home():
    return send_from_directory(
        BASE_DIR,
        "index.html"
    )


@app.route("/planner.html")
def planner_page():
    return send_from_directory(
        BASE_DIR,
        "planner.html"
    )




@app.route("/api/admin/messages", methods=["GET"])
def admin_messages():
    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, name, email, subject, message
            FROM contact_messages
            ORDER BY id DESC
            LIMIT 10
        """)

        messages = cursor.fetchall()

        return jsonify({
            "success": True,
            "messages": messages,
            "total": len(messages)
        }), 200

    except Exception as error:
        print("Admin messages error:", error)
        return jsonify({
            "success": False,
            "message": "Unable to load contact messages."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()



@app.route("/api/admin/users", methods=["GET"])
def admin_users_data():

    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, name, email, mobile, created_at
            FROM users
            ORDER BY created_at DESC
        """)

        users = cursor.fetchall()

        for user in users:
            if user.get("created_at"):
                user["created_at"] = user["created_at"].isoformat()

        return jsonify({
            "success": True,
            "users": users,
            "total": len(users)
        }), 200

    except Exception as error:
        print("Admin users error:", error)

        return jsonify({
            "success": False,
            "message": "Unable to load users."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()



@app.route("/admin-users.html", methods=["GET"])
def admin_users_page():

    if not session.get("is_admin"):
        return redirect("/admin/login")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-users.html"
    )


@app.route("/api/admin/journeys", methods=["GET"])
def admin_journeys_data():

    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                user_email,
                start_location,
                destination,
                distance_km,
                transport_mode,
                co2_emission,
                co2_saved,
                travel_date
            FROM trip_history
            ORDER BY travel_date DESC
        """)

        journeys = cursor.fetchall()

        for journey in journeys:
            if journey.get("travel_date"):
                journey["travel_date"] = journey["travel_date"].isoformat()

            for key in ("distance_km", "co2_emission", "co2_saved"):
                if journey.get(key) is not None:
                    journey[key] = float(journey[key])

        cursor.execute("""
            SELECT
                COUNT(*) AS total_journeys,
                COALESCE(SUM(distance_km), 0) AS total_distance,
                COALESCE(SUM(co2_saved), 0) AS total_co2_saved
            FROM trip_history
        """)

        stats = cursor.fetchone()

        return jsonify({
            "success": True,
            "journeys": journeys,
            "total": int(stats["total_journeys"]),
            "stats": {
                "total_distance": float(stats["total_distance"]),
                "total_co2_saved": float(stats["total_co2_saved"])
            }
        }), 200

    except Exception as error:
        print("Admin journeys error:", error)

        return jsonify({
            "success": False,
            "message": "Unable to load journeys."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()



@app.route("/admin-journeys.html", methods=["GET"])
def admin_journeys_page():

    if not session.get("is_admin"):
        return redirect("/admin/login")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-journeys.html"
    )



@app.route("/admin-analytics.html", methods=["GET"])
def admin_analytics_page():

    if not session.get("is_admin"):
        return redirect("/admin/login")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-analytics.html"
    )


@app.route("/admin-messages.html", methods=["GET"])
def admin_messages_page():
    if not session.get("is_admin"):
        return redirect("/admin/login")
    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-messages.html"
    )


@app.route("/admin-settings.html", methods=["GET"])
def admin_settings_page():
    if not session.get("is_admin"):
        return redirect("/admin/login")

    return send_from_directory(
        os.path.join(BASE_DIR, "templates"),
        "admin-settings.html"
    )


@app.route("/api/admin/settings", methods=["GET"])
def admin_settings_data():
    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    return jsonify({
        "success": True,
        "email": session.get("admin_email", ADMIN_EMAIL)
    }), 200


@app.route("/api/admin/change-password", methods=["POST"])
def admin_change_password():
    global ADMIN_PASSWORD_HASH

    if not session.get("is_admin"):
        return jsonify({
            "success": False,
            "message": "Admin login required."
        }), 401

    data = request.get_json(silent=True) or {}

    current_password = data.get("current_password", "")
    new_password = data.get("new_password", "")
    confirm_password = data.get("confirm_password", "")

    if not current_password or not new_password or not confirm_password:
        return jsonify({
            "success": False,
            "message": "Please fill in all password fields."
        }), 400

    if not check_password_hash(ADMIN_PASSWORD_HASH, current_password):
        return jsonify({
            "success": False,
            "message": "Your current password is incorrect."
        }), 400

    if len(new_password) < 8:
        return jsonify({
            "success": False,
            "message": "New password must contain at least 8 characters."
        }), 400

    if new_password != confirm_password:
        return jsonify({
            "success": False,
            "message": "New passwords do not match."
        }), 400

    if current_password == new_password:
        return jsonify({
            "success": False,
            "message": "Choose a different password."
        }), 400

    try:
        env_path = os.path.join(BASE_DIR, ".env")
        new_hash = generate_password_hash(new_password)

        success, key, value = set_key(
            env_path,
            "ADMIN_PASSWORD_HASH",
            new_hash
        )

        if not success:
            raise RuntimeError("Could not update the environment file.")

        ADMIN_PASSWORD_HASH = new_hash
        os.environ["ADMIN_PASSWORD_HASH"] = new_hash

        return jsonify({
            "success": True,
            "message": "Admin password updated successfully."
        }), 200

    except Exception as error:
        print("Admin password update error:", error)

        return jsonify({
            "success": False,
            "message": "Unable to update password. Please try again."
        }), 500



@app.route("/dashboard")
def user_dashboard_page():

    if not session.get("user_email"):
        return redirect("/login.html")

    return send_from_directory(
        BASE_DIR,
        "dashboard.html"
    )



# =========================================================
# SERVE ALL FRONTEND FILES
# This allows images/, videos/, CSS, JS, etc. to work
# =========================================================

@app.route("/<path:filename>")
def serve_frontend_files(filename):
    return send_from_directory(
        BASE_DIR,
        filename
    )


# =========================================================
# REAL GEOCODING
# OpenStreetMap / Nominatim
# Works with locations across India
# =========================================================

def geocode(place):
    """Resolve a city, locality, state, or country worldwide.

    The full user-entered place is searched first. We do not force India
    or restrict Nominatim with an India-only country code.
    """
    if not place or not str(place).strip():
        raise ValueError("Location cannot be empty.")

    place = str(place).strip()
    headers = {
        "User-Agent": "EcoMove Smart Transportation Planner/1.0"
    }

    # Search the complete location first. If Nominatim cannot find it,
    # try useful shorter combinations while retaining geographic context.
    parts = [part.strip() for part in place.split(",") if part.strip()]
    queries = [place]
    if len(parts) >= 3:
        queries.append(", ".join(parts[:2]))
    if len(parts) >= 2:
        queries.append(", ".join(parts[-2:]))
    queries = list(dict.fromkeys(queries))

    results = []
    last_error = None
    for query in queries:
        params = {
            "q": query,
            "format": "jsonv2",
            "limit": 20,
            "addressdetails": 1,
            "accept-language": "en"
        }
        try:
            response = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params=params,
                headers=headers,
                timeout=20
            )
            response.raise_for_status()
            results = response.json()
        except requests.exceptions.RequestException as error:
            last_error = error
            continue

        if results:
            break

    if not results:
        if last_error:
            raise ValueError(f"Location search failed: {last_error}")
        raise ValueError(
            f"Could not find '{place}'. Try adding its city, state/province, "
            "and country (for example: locality, city, state, country)."
        )

    # Rank candidates by how many of the user's location words appear in
    # the returned place/address. This helps distinguish same-named places.
    import re
    search_tokens = [
        token for token in re.findall(r"[a-z0-9]+", place.casefold())
        if len(token) > 1
    ]
    preferred_types = {
        "city", "town", "municipality", "village", "suburb",
        "neighbourhood", "quarter", "administrative", "locality"
    }

    scored_results = []
    for result in results:
        address = result.get("address") or {}
        display_name = result.get("display_name", "")
        searchable = " ".join([
            display_name,
            *[str(value) for value in address.values()]
        ]).casefold()
        matched_tokens = sum(1 for token in search_tokens if token in searchable)
        score = matched_tokens * 20

        # Reward exact full-query matches and populated-place results.
        if place.casefold() in display_name.casefold():
            score += 100
        if str(result.get("type", "")).casefold() in preferred_types:
            score += 15
        if address.get("city") or address.get("town") or address.get("municipality"):
            score += 10

        # When a user explicitly types a country/state/city, prefer a result
        # whose address contains those words rather than a distant namesake.
        if len(search_tokens) and matched_tokens == len(search_tokens):
            score += 50

        scored_results.append((score, result))

    scored_results.sort(key=lambda item: item[0], reverse=True)
    selected = scored_results[0][1]

    return {
        "name": selected.get("display_name") or place,
        "lat": float(selected["lat"]),
        "lon": float(selected["lon"])
    }


# =========================================================
# REAL ROAD ROUTE
# OpenRouteService
#
# IMPORTANT:
# ORS returns coordinates as:
# [longitude, latitude]
#
# Leaflet needs:
# [latitude, longitude]
#
# We convert them below.
# =========================================================

def get_route(start, destination):

    if not OPENROUTESERVICE_API_KEY:

        raise ValueError(
            "OPENROUTESERVICE_API_KEY is missing in .env"
        )

    url = (
        "https://api.heigit.org/"
        "openrouteservice/v2/directions/driving-car/geojson"
    )

    headers = {
        "Authorization":
            OPENROUTESERVICE_API_KEY,

        "Content-Type":
            "application/json"
    }

    body = {
        "coordinates": [
            [
                start["lon"],
                start["lat"]
            ],
            [
                destination["lon"],
                destination["lat"]
            ]
        ]
    }

    response = requests.post(
        url,
        headers=headers,
        json=body,
        timeout=45
    )


    print("ROUTE REQUESTED URL:", url)
    print("ROUTE FINAL URL:", response.url)
    print("ROUTE STATUS:", response.status_code)
    print("ROUTE REDIRECTS:", [
        (r.status_code, r.url)
        for r in response.history
    ])
    print("ROUTE RESPONSE:", response.text[:500])


    

    if not response.ok:

        try:

            error_data = response.json()

            message = (
                error_data
                .get(
                    "error",
                    {}
                )
                .get(
                    "message",
                    response.text
                )
            )

        except Exception:

            message = response.text

        raise ValueError(
            f"Route API error: {message}"
        )

    data = response.json()

    features = data.get(
        "features",
        []
    )

    if not features:

        raise ValueError(
            "No road route was found between "
            "these locations."
        )

    feature = features[0]

    geometry = feature.get(
        "geometry",
        {}
    )

    properties = feature.get(
        "properties",
        {}
    )

    summary = properties.get(
        "summary",
        {}
    )

    raw_coordinates = geometry.get(
        "coordinates",
        []
    )

    if not raw_coordinates:

        raise ValueError(
            "The route API returned no route geometry."
        )

    # -----------------------------------------------------
    # Convert ORS [longitude, latitude]
    # to Leaflet [latitude, longitude]
    # -----------------------------------------------------

    leaflet_coordinates = []

    for point in raw_coordinates:

        if len(point) >= 2:

            longitude = float(
                point[0]
            )

            latitude = float(
                point[1]
            )

            leaflet_coordinates.append(
                [
                    latitude,
                    longitude
                ]
            )

    # -----------------------------------------------------
    # REAL distance
    # -----------------------------------------------------

    distance_meters = float(
        summary.get(
            "distance",
            0
        )
    )

    distance_km = (
        distance_meters / 1000
    )

    # -----------------------------------------------------
    # REAL ORS routing duration
    # -----------------------------------------------------

    duration_seconds = float(
        summary.get(
            "duration",
            0
        )
    )

    duration_minutes = (
        duration_seconds / 60
    )

    total_minutes = int(
        round(duration_minutes)
    )

    hours = total_minutes // 60

    minutes = total_minutes % 60

    if hours > 0:

        duration_text = (
            f"{hours} hr {minutes} min"
        )

    else:

        duration_text = (
            f"{minutes} min"
        )

    return {

        "start": start["name"],

        "destination":
            destination["name"],

        "distance_km":
            round(
                distance_km,
                1
            ),

        "distance":
            f"{distance_km:.1f} km",

        "duration":
            duration_text,

        "duration_minutes":
            round(
                duration_minutes,
                1
            ),

        "coordinates":
            leaflet_coordinates
    }


# =========================================================
# TRANSPORT / ECO CALCULATIONS
#
# Distance comes from the REAL ORS road route.
#
# These are emission estimates, not live bus/train
# schedules. We do NOT pretend these are live schedules.
# =========================================================

def get_distance_suitable_modes(distance_km):
    """
    Return distance-appropriate candidate modes.

    These are planning guidelines only. This app does not currently
    verify live metro/train/bus service or station availability.
    """
    distance_km = float(distance_km or 0)

    if distance_km <= 2:
        return ["Walking", "Bicycle", "Electric Cab"]

    if distance_km <= 5:
        return ["Bicycle", "Walking", "Electric Bus", "Electric Cab"]

    if distance_km <= 15:
        return ["Metro", "Electric Bus", "Electric Cab", "Bicycle"]

    if distance_km <= 40:
        return ["Metro", "Electric Bus", "Electric Cab"]

    return ["Train", "Electric Bus", "Electric Cab", "Metro"]


def get_transport_options(distance_km):
    # Approximate emission factors used only for comparison.
    # They are estimates, not live measurements or operator-specific data.
    options = [
        {
            "mode": "Walking",
            "description": "Walking",
            "eco_level": "Zero Emissions",
            "estimated_emission": 0,
            "status": "Zero direct vehicle emissions",
            "icon": "🚶"
        },
        {
            "mode": "Bicycle",
            "description": "Human-powered transport",
            "eco_level": "Zero Emissions",
            "estimated_emission": 0,
            "status": "Zero direct vehicle emissions",
            "icon": "🚲"
        },
        {
            "mode": "Metro",
            "description": "Urban rapid transit, where a suitable metro route is available",
            "eco_level": "Excellent",
            "estimated_emission": round(distance_km * 0.018, 2),
            "status": "Efficient shared urban transport; service availability is not verified",
            "icon": "🚇"
        },
        {
            "mode": "Electric Bus",
            "description": "Shared battery-electric bus, where service is available",
            "eco_level": "Very Eco Friendly",
            "estimated_emission": round(distance_km * 0.020, 2),
            "status": "Lower-emission shared travel; service availability is not verified",
            "icon": "🚌"
        },
        {
            "mode": "Train",
            "description": "Rail / public transport, where a suitable service is available",
            "eco_level": "Excellent",
            "estimated_emission": round(distance_km * 0.014, 2),
            "status": "Highly efficient shared travel; service availability is not verified",
            "icon": "🚆"
        },
        {
            "mode": "Electric Cab",
            "description": "Battery-electric private cab",
            "eco_level": "Eco Friendly",
            "estimated_emission": round(distance_km * 0.06, 2),
            "status": "Lower-emission private travel",
            "icon": "🚕"
        },
        {
            "mode": "Electric Vehicle",
            "description": "Battery electric vehicle",
            "eco_level": "Eco Friendly",
            "estimated_emission": round(distance_km * 0.06, 2),
            "status": "Lower-emission private travel",
            "icon": "🔋"
        },
        {
            "mode": "Car",
            "description": "Private petrol/diesel car",
            "eco_level": "Higher Emissions",
            "estimated_emission": round(distance_km * 0.17, 2),
            "status": "Higher carbon impact",
            "icon": "🚗"
        }
    ]

    return options


def apply_recommendation_guardrails(ai_data, distance_km, transport_options):
    """
    Validate the provider's suggested mode against distance guidelines.
    This prevents a short/medium journey from receiving a train-only
    recommendation. Transit availability is not live-verified.
    """
    if not isinstance(ai_data, dict):
        ai_data = {}

    suitable_modes = get_distance_suitable_modes(distance_km)
    available_modes = {item["mode"] for item in transport_options}

    mode = str(ai_data.get("recommended_mode", "")).strip()
    aliases = {
        "electric bus": "Electric Bus",
        "e-bus": "Electric Bus",
        "metro train": "Metro",
        "subway": "Metro",
        "electric taxi": "Electric Cab",
        "ev cab": "Electric Cab",
        "cab": "Electric Cab",
        "taxi": "Electric Cab",
        "ev": "Electric Vehicle"
    }
    canonical_modes = {
        item["mode"].casefold(): item["mode"]
        for item in transport_options
    }
    normalized_mode = aliases.get(
        mode.casefold(),
        canonical_modes.get(mode.casefold(), mode)
    )

    if normalized_mode not in suitable_modes or normalized_mode not in available_modes:
        if distance_km <= 2:
            normalized_mode = "Walking"
        elif distance_km <= 5:
            normalized_mode = "Bicycle"
        elif distance_km <= 40:
            normalized_mode = "Electric Bus"
        else:
            normalized_mode = "Train"

        ai_data["recommendation"] = (
            f"For this {distance_km:.1f} km journey, {normalized_mode} "
            "is selected as a distance-appropriate option. Check the local "
            "service or route availability before travelling."
        )
        ai_data["why"] = (
            f"The recommendation was adjusted using EcoMove's distance "
            f"guidelines. Train is not selected as the default for journeys "
            f"of 40 km or less. Actual public-transport availability is not "
            f"verified by the current route service."
        )

    elif normalized_mode in ("Metro", "Train", "Electric Bus"):
        # Avoid presenting public-transport coverage as confirmed.
        ai_data["recommendation"] = str(
            ai_data.get("recommendation", "")
        ).strip() or (
            f"{normalized_mode} may be a suitable option if a service "
            "connects the start and destination areas."
        )
        availability_note = (
            " EcoMove has not verified live service or station availability, "
            "so check the operator's route before travelling."
        )
        if availability_note.strip() not in ai_data["recommendation"]:
            ai_data["recommendation"] += availability_note

    ai_data["recommended_mode"] = normalized_mode
    ai_data["recommendation"] = str(
        ai_data.get("recommendation") or "Choose a practical low-emission option."
    )
    ai_data["why"] = str(
        ai_data.get("why") or "The suggestion considers journey distance and estimated emissions."
    )
    ai_data["eco_tip"] = str(
        ai_data.get("eco_tip") or "Prefer shared or zero-emission transport when practical."
    )

    return ai_data


# =========================================================
# REAL WEATHER
# WeatherAPI
# =========================================================

def get_weather(location):

    if not WEATHER_API_KEY:

        raise ValueError(
            "WEATHER_API_KEY is missing in .env"
        )

    url = (
        "https://api.weatherapi.com/"
        "v1/current.json"
    )

    params = {

        "key":
            WEATHER_API_KEY,

        "q":
            f"{location['lat']},"
            f"{location['lon']}",

        "aqi":
            "no"
    }

    response = requests.get(
        url,
        params=params,
        timeout=20
    )

    if not response.ok:

        try:

            error_data = response.json()

            message = (
                error_data
                .get(
                    "error",
                    {}
                )
                .get(
                    "message",
                    "Weather API error."
                )
            )

        except Exception:

            message = (
                "Weather API error."
            )

        raise ValueError(
            message
        )

    data = response.json()

    current = data.get(
        "current",
        {}
    )

    condition = current.get(
        "condition",
        {}
    )

    weather_location = data.get(
        "location",
        {}
    )

    return {

        "location":
            weather_location.get(
                "name",
                location["name"]
            ),

        "temperature":
            current.get(
                "temp_c"
            ),

        "humidity":
            current.get(
                "humidity"
            ),

        "wind_speed":
            current.get(
                "wind_kph"
            ),

        "description":
            condition.get(
                "text",
                "Current conditions received"
            ),

        "updated":
            current.get(
                "last_updated",
                "Current"
            ),

        "icon":
            condition.get(
                "icon"
            )
    }


# =========================================================
# REAL GEMINI AI
# =========================================================

def get_gemini_recommendation(
    start_name,
    destination_name,
    route,
    weather,
    transport_options
):

    if not GEMINI_API_KEY:

        raise ValueError(
            "GEMINI_API_KEY is missing in .env"
        )

    transport_text = "\n".join(

        [

            f"- {item['mode']}: "
            f"{item['description']}; "
            f"eco level: "
            f"{item['eco_level']}; "
            f"estimated emissions: "
            f"{item['estimated_emission']} kg CO2"

            for item in transport_options
        ]
    )

    suitable_modes = get_distance_suitable_modes(route["distance_km"])
    suitable_modes_text = ", ".join(suitable_modes)

    prompt = f"""
You are EcoMove's real AI transportation
recommendation assistant.

The user may be planning a journey in any country. Use only the supplied locations and route data.

START:
{start_name}

DESTINATION:
{destination_name}

REAL ROAD DISTANCE:
{route['distance_km']} km

REAL ROAD ROUTING DURATION:
{route['duration']}

CURRENT DESTINATION WEATHER:
Temperature:
{weather['temperature']} °C

Condition:
{weather['description']}

Humidity:
{weather['humidity']}%

Wind:
{weather['wind_speed']} km/h

TRANSPORT OPTIONS:
{transport_text}

DISTANCE-APPROPRIATE CANDIDATE MODES:
{suitable_modes_text}

Choose recommended_mode ONLY from the candidate modes above.
Do not recommend Train for journeys of 40 km or less.
Metro, Train and Electric Bus availability is NOT verified by this app.
If suggesting one of these, clearly say that the user must check local service availability.
Never claim a station, line, route, timetable or service is confirmed.

Give a practical eco-friendly transportation recommendation.

Consider:

1. Real journey distance
2. Real road duration
3. Current destination weather
4. Environmental impact
5. Public/shared transportation
6. EV suitability
7. Convenience

IMPORTANT:

Do not invent route information.

Do not invent weather information.

Do not claim that an estimated emission
value is a live measurement.

Return ONLY valid JSON:

{{
    "recommended_mode": "Electric Bus",
    "recommendation": "A short practical recommendation.",
    "why": "A short explanation based on the supplied journey data.",
    "eco_tip": "One useful eco-friendly travel tip."
}}

Do not use markdown.
Do not use code fences.
"""

    url = (
        "https://generativelanguage.googleapis.com/"
        "v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )

    params = {
        "key":
            GEMINI_API_KEY
    }

    payload = {

        "contents": [

            {
                "parts": [

                    {
                        "text":
                            prompt
                    }
                ]
            }
        ],

        "generationConfig": {

            "temperature":
                0.4,

            "responseMimeType":
                "application/json"
        }
    }

    max_attempts = 3

    for attempt in range(
        1,
        max_attempts + 1
    ):

        try:

            print(
                f"🤖 Gemini request "
                f"{attempt}/{max_attempts}..."
            )

            response = requests.post(

                url,

                params=params,

                json=payload,

                timeout=45
            )

            # -------------------------------------------------
            # SUCCESS
            # -------------------------------------------------

            if response.ok:

                data = response.json()

                candidates = data.get(
                    "candidates",
                    []
                )

                if not candidates:

                    raise ValueError(
                        "Gemini did not return "
                        "a recommendation."
                    )

                parts = (
                    candidates[0]
                    .get(
                        "content",
                        {}
                    )
                    .get(
                        "parts",
                        []
                    )
                )

                if not parts:

                    raise ValueError(
                        "Gemini returned an empty response."
                    )

                text = parts[0].get(
                    "text",
                    ""
                ).strip()

                if not text:

                    raise ValueError(
                        "Gemini returned empty recommendation."
                    )

                # Remove code fences if present

                if text.startswith("```"):

                    text = (
                        text
                        .replace(
                            "```json",
                            ""
                        )
                        .replace(
                            "```",
                            ""
                        )
                        .strip()
                    )

                try:

                    ai_data = json.loads(
                        text
                    )

                except json.JSONDecodeError:

                    raise ValueError(
                        "Gemini returned invalid JSON."
                    )

                print(
                    "✅ Gemini AI recommendation received."
                )

                return ai_data

            # -------------------------------------------------
            # TEMPORARY HIGH DEMAND / RATE LIMIT
            # -------------------------------------------------

            if response.status_code in [
                429,
                500,
                502,
                503,
                504
            ]:

                try:

                    error_data = response.json()

                    error_message = (
                        error_data
                        .get(
                            "error",
                            {}
                        )
                        .get(
                            "message",
                            "Temporary Gemini error."
                        )
                    )

                except Exception:

                    error_message = (
                        "Temporary Gemini error."
                    )

                print(
                    "⚠️ Gemini temporarily unavailable:",
                    error_message
                )

                if attempt < max_attempts:

                    wait_seconds = (
                        attempt * 3
                    )

                    print(
                        f"⏳ Retrying in "
                        f"{wait_seconds} seconds..."
                    )

                    time.sleep(
                        wait_seconds
                    )

                    continue

                raise ValueError(
                    "Gemini is temporarily busy. "
                    "Please try again."
                )

            # -------------------------------------------------
            # OTHER GEMINI ERROR
            # -------------------------------------------------

            try:

                error_data = response.json()

                error_message = (
                    error_data
                    .get(
                        "error",
                        {}
                    )
                    .get(
                        "message",
                        "Gemini API error."
                    )
                )

            except Exception:

                error_message = response.text

            raise ValueError(
                f"Gemini API error: "
                f"{error_message}"
            )

        except requests.exceptions.Timeout:

            if attempt < max_attempts:

                time.sleep(
                    attempt * 2
                )

                continue

            raise ValueError(
                "Gemini took too long to respond."
            )

        except requests.exceptions.RequestException as error:

            if attempt < max_attempts:

                print(
                    "⚠️ Gemini connection problem:",
                    error
                )

                time.sleep(
                    attempt * 2
                )

                continue

            raise ValueError(
                "Unable to connect to Gemini."
            )

    raise ValueError(
        "Gemini recommendation could not be generated."
    )


# =========================================================
# GROQ AI RECOMMENDATION (PRIMARY AI)
# =========================================================

def get_groq_recommendation(
    start_name,
    destination_name,
    route,
    weather,
    transport_options
):

    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY is missing in .env")

    transport_text = "\n".join(
        [
            f"- {item['mode']}: "
            f"{item['description']}; "
            f"eco level: {item['eco_level']}; "
            f"estimated emissions: "
            f"{item['estimated_emission']} kg CO2"
            for item in transport_options
        ]
    )

    suitable_modes = get_distance_suitable_modes(route["distance_km"])
    suitable_modes_text = ", ".join(suitable_modes)

    prompt = f"""
You are EcoMove's real AI transportation recommendation assistant.

The user may be planning a journey in any country. Use only the supplied locations and route data.

START:
{start_name}

DESTINATION:
{destination_name}

REAL ROAD DISTANCE:
{route['distance_km']} km

REAL ROAD ROUTING DURATION:
{route['duration']}

CURRENT DESTINATION WEATHER:
Temperature: {weather['temperature']} °C
Condition: {weather['description']}
Humidity: {weather['humidity']}%
Wind: {weather['wind_speed']} km/h

TRANSPORT OPTIONS:
{transport_text}

DISTANCE-APPROPRIATE CANDIDATE MODES:
{suitable_modes_text}

Choose recommended_mode ONLY from the candidate modes above.
Do not recommend Train for journeys of 40 km or less.
Metro, Train and Electric Bus availability is NOT verified by this app.
If suggesting one of these, clearly say that the user must check local service availability.
Never claim a station, line, route, timetable or service is confirmed.

Give a practical eco-friendly transportation recommendation.
Consider real journey distance, road duration, current weather, environmental impact,
public/shared transportation, EV suitability, and convenience.

Do not invent route or weather information. Do not claim estimated emissions are live measurements.

Return ONLY valid JSON with exactly these keys:
{{
    "recommended_mode": "Electric Bus",
    "recommendation": "A short practical recommendation.",
    "why": "A short explanation based on the supplied journey data.",
    "eco_tip": "One useful eco-friendly travel tip."
}}
Do not use markdown or code fences.
"""

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {
                "role": "system",
                "content": "Return only valid JSON. Do not include markdown or code fences."
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "temperature": 0.4,
        "max_tokens": 700,
        "response_format": {"type": "json_object"}
    }

    print(f"🤖 Groq request using {GROQ_MODEL}...")

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=45
        )
    except requests.exceptions.Timeout:
        raise ValueError("Groq took too long to respond.")
    except requests.exceptions.RequestException as error:
        raise ValueError(f"Unable to connect to Groq: {error}")

    if not response.ok:
        try:
            error_data = response.json()
            error_message = error_data.get("error", {}).get("message", response.text)
        except Exception:
            error_message = response.text
        raise ValueError(f"Groq API error ({response.status_code}): {error_message}")

    try:
        response_data = response.json()
        answer = (
            response_data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        if answer.startswith("```"):
            answer = (
                answer.replace("```json", "", 1)
                .replace("```", "")
                .strip()
            )
        ai_data = json.loads(answer)

        required_keys = [
            "recommended_mode",
            "recommendation",
            "why",
            "eco_tip"
        ]
        if not isinstance(ai_data, dict) or not all(
            key in ai_data for key in required_keys
        ):
            raise ValueError("Groq returned an incomplete recommendation.")

    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("Groq returned an invalid recommendation format.") from error

    print("✅ Groq AI recommendation received.")
    return ai_data


# =========================================================
# CREATE AI HTML
# =========================================================

def build_ai_html(ai_data):

    recommended_mode = html.escape(
        str(
            ai_data.get(
                "recommended_mode",
                "Eco-friendly transport"
            )
        )
    )

    recommendation = html.escape(
        str(
            ai_data.get(
                "recommendation",
                "Choose a shared or low-emission "
                "transport option."
            )
        )
    )

    why = html.escape(
        str(
            ai_data.get(
                "why",
                "This recommendation considers "
                "the supplied journey information."
            )
        )
    )

    eco_tip = html.escape(
        str(
            ai_data.get(
                "eco_tip",
                "Prefer shared transportation "
                "whenever practical."
            )
        )
    )

    return f"""
<div class="space-y-3">

    <div>
        <strong>
            🤖 EcoMove AI Recommendation
        </strong>
    </div>

    <div>
        <strong>
            Suggested option:
        </strong>
        {recommended_mode}
    </div>

    <div>
        <strong>
            Recommendation:
        </strong>
        {recommendation}
    </div>

    <div>
        <strong>
            Why:
        </strong>
        {why}
    </div>

    <div>
        <strong>
            🌱 Eco tip:
        </strong>
        {eco_tip}
    </div>

</div>
"""


# =========================================================
# MAIN PLAN API
# =========================================================

@app.route(
    "/api/plan",
    methods=["POST"]
)
def plan():

    try:

        data = request.get_json(
            silent=True
        )

        if not data:

            return jsonify({
                "error":
                    "Please send journey details."
            }), 400

        start_text = str(
            data.get(
                "start",
                ""
            )
        ).strip()

        destination_text = str(
            data.get(
                "destination",
                ""
            )
        ).strip()

        if not start_text:

            return jsonify({
                "error":
                    "Please enter a starting location."
            }), 400

        if not destination_text:

            return jsonify({
                "error":
                    "Please enter a destination."
            }), 400

        print()
        print(
            "=========================================="
        )
        print(
            "🌱 EcoMove route request"
        )
        print(
            "From:",
            start_text
        )
        print(
            "To:",
            destination_text
        )
        print(
            "=========================================="
        )

        # -------------------------------------------------
        # 1. REAL GEOCODING
        # -------------------------------------------------

        print(
            "📍 Finding starting location..."
        )

        start = geocode(
            start_text
        )

        print(
            "Starting coordinates:",
            start["lat"],
            start["lon"]
        )

        print(
            "📍 Finding destination..."
        )

        destination = geocode(
            destination_text
        )

        print(
            "Destination coordinates:",
            destination["lat"],
            destination["lon"]
        )

        # -------------------------------------------------
        # 2. REAL ROAD ROUTE
        # -------------------------------------------------

        print(
            "🛣️ Getting real road route..."
        )

        route = get_route(
            start,
            destination
        )

        print(
            "Real road distance:",
            route["distance"]
        )

        print(
            "Real route duration:",
            route["duration"]
        )

        # -------------------------------------------------
        # 3. REAL DESTINATION WEATHER
        # -------------------------------------------------

        print(
            "🌤️ Getting live destination weather..."
        )

        weather = get_weather(
            destination
        )

        print(
            "Weather:",
            weather["temperature"],
            "°C",
            weather["description"]
        )

        # -------------------------------------------------
        # 4. TRANSPORT OPTIONS
        # -------------------------------------------------

        transport_options = (
            get_transport_options(
                route["distance_km"]
            )
        )

        # -------------------------------------------------
        # 5. GROQ AI (PRIMARY) WITH GEMINI BACKUP
        # -------------------------------------------------

        try:
            print("🤖 Getting Groq recommendation...")

            ai_data = get_groq_recommendation(
                start_name=start_text,
                destination_name=destination_text,
                route=route,
                weather=weather,
                transport_options=transport_options
            )

        except Exception as groq_error:
            print("⚠️ Groq unavailable:", groq_error)
            print("🔄 Trying Gemini as backup...")

            ai_data = get_gemini_recommendation(
                start_name=start_text,
                destination_name=destination_text,
                route=route,
                weather=weather,
                transport_options=transport_options
            )

        # Validate the AI's chosen mode against journey-distance guidelines.
        # This applies to both Groq and Gemini responses.
        ai_data = apply_recommendation_guardrails(
            ai_data,
            route["distance_km"],
            transport_options
        )

        ai_html = build_ai_html(
            ai_data
        )

        # -------------------------------------------------
        # Make displayed names exactly what user entered
        # -------------------------------------------------

        route["start"] = start_text

        route["destination"] = (
            destination_text
        )

        print(
            "✅ EcoMove route completed successfully."
        )

        print()

        # -------------------------------------------------
        # RETURN EVERYTHING
        # -------------------------------------------------

        return jsonify({

            "start":
                start,

            "destination":
                destination,

            "route":
                route,

            "weather":
                weather,

            "transport_options":
                transport_options,

            "ai_recommendation":
                ai_html,

            "ai":
                ai_data
        })

    # -----------------------------------------------------
    # TIMEOUT
    # -----------------------------------------------------

    except requests.exceptions.Timeout:

        print(
            "❌ External API timeout."
        )

        return jsonify({

            "error":
                "One of the real APIs took too long "
                "to respond. Please try again."
        }), 504

    # -----------------------------------------------------
    # REQUEST ERROR
    # -----------------------------------------------------

    except requests.exceptions.RequestException as error:

        print(
            "❌ External API connection error:",
            error
        )

        return jsonify({

            "error":
                "Unable to connect to one of the "
                "required real APIs."
        }), 502

    # -----------------------------------------------------
    # GENERAL ERROR
    # -----------------------------------------------------

    except Exception as error:

        print(
            "❌ EcoMove error:",
            error
        )

        return jsonify({

            "error":
                str(error)
        }), 500




    # =========================================================
# CALCULATOR DISTANCE API
# =========================================================

@app.route(
    "/api/calculator/distance",
    methods=["POST"]
)
def calculator_distance():

    try:
        data = request.get_json(silent=True)

        if not data:
            return jsonify({
                "error": "Please send calculator journey details."
            }), 400

        start_text = str(data.get("start", "")).strip()
        destination_text = str(data.get("destination", "")).strip()

        if not start_text:
            return jsonify({
                "error": "Please enter a starting location."
            }), 400

        if not destination_text:
            return jsonify({
                "error": "Please enter a destination."
            }), 400

        if start_text.casefold() == destination_text.casefold():
            return jsonify({
                "error": "Starting location and destination must be different."
            }), 400

        start = geocode(start_text)
        destination = geocode(destination_text)

        route = get_route(start, destination)

        if route["distance_km"] <= 0:
            return jsonify({
                "error": "No valid road distance was returned."
            }), 422

        return jsonify({
            "start": start_text,
            "destination": destination_text,
            "distance_km": route["distance_km"],
            "duration": route["duration"],
            "duration_minutes": route["duration_minutes"],
            "distance_type": "driving_road_route"
        })

    except requests.exceptions.Timeout:
        return jsonify({
            "error": "The route service took too long. Please try again."
        }), 504

    except requests.exceptions.RequestException as error:
        print("Calculator API connection error:", error)

        return jsonify({
            "error": "Unable to connect to the location or route service."
        }), 502

    except Exception as error:
        print("Calculator distance error:", error)

        return jsonify({
            "error": str(error)
        }), 500

    # =========================================================
# CONTACT FORM - SAVE MESSAGES IN MYSQL
# =========================================================

def get_contact_db_connection():

    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "ecomove_db")
    )



# =========================================================
# SAVE JOURNEY HISTORY
# =========================================================

@app.route("/api/submit-trip", methods=["POST"])
def submit_trip():

    if not session.get("user_email"):
        return jsonify({
            "success": False,
            "login_required": True,
            "message": "Please log in first."
        }), 401

    data = request.get_json(silent=True) or {}

    start = str(data.get("start", "")).strip()
    destination = str(data.get("destination", "")).strip()

    route = data.get("route") or {}
    ai = data.get("ai") or {}
    options = data.get("transport_options") or []

    if not start or not destination:
        return jsonify({
            "success": False,
            "message": "Start and destination are required."
        }), 400

    try:
        distance = float(route.get("distance_km", 0))

        if distance <= 0:
            raise ValueError("Invalid distance")

        recommended = str(
            ai.get("recommended_mode", "")
        ).strip()

        selected = next(
            (
                option for option in options
                if isinstance(option, dict)
                and str(option.get("mode", "")).lower()
                == recommended.lower()
            ),
            None
        )

        if selected is None:
            selected = next(
                (
                    option for option in options
                    if isinstance(option, dict)
                    and option.get("mode")
                ),
                {}
            )

        transport_mode = str(
            selected.get("mode", "Not specified")
        )[:100]

        emission = float(
            selected.get("estimated_emission", 0)
        )

        co2_saved = max(0, (distance * 0.17) - emission)

        connection = get_contact_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO trip_history
            (
                user_email,
                start_location,
                destination,
                distance_km,
                transport_mode,
                co2_emission,
                co2_saved
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            session["user_email"],
            start,
            destination,
            round(distance, 2),
            transport_mode,
            round(emission, 2),
            round(co2_saved, 2)
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Journey saved successfully."
        }), 201

    except Exception as error:
        print("Submit journey error:", error)

        if "connection" in locals():
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Unable to save journey."
        }), 500

    finally:
        if "cursor" in locals():
            cursor.close()

        if "connection" in locals() and connection.is_connected():
            connection.close()


# =========================================================
# LOAD DASHBOARD DATA
# =========================================================

@app.route("/api/dashboard", methods=["GET"])
def dashboard_data():

    email = session.get("user_email")

    if not email:
        return jsonify({
            "success": False,
            "login_required": True
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT name, email
            FROM users
            WHERE email = %s
            LIMIT 1
        """, (email,))

        user = cursor.fetchone()

        if not user:
            return jsonify({
                "success": False,
                "message": "User not found."
            }), 404

        cursor.execute("""
            SELECT
                COUNT(*) AS total_trips,
                COALESCE(SUM(distance_km), 0) AS total_distance,
                COALESCE(SUM(co2_saved), 0) AS co2_saved
            FROM trip_history
            WHERE user_email = %s
        """, (email,))

        stats = cursor.fetchone()

        cursor.execute("""
            SELECT
                start_location,
                destination,
                distance_km AS distance,
                transport_mode,
                co2_emission,
                co2_saved,
                travel_date
            FROM trip_history
            WHERE user_email = %s
            ORDER BY travel_date DESC, id DESC
            LIMIT 5
        """, (email,))

        trips = cursor.fetchall()

        for trip in trips:
            trip["distance"] = float(trip["distance"] or 0)
            trip["co2_emission"] = float(
                trip["co2_emission"] or 0
            )
            trip["co2_saved"] = float(
                trip["co2_saved"] or 0
            )

            if trip["travel_date"]:
                trip["travel_date"] = (
                    trip["travel_date"].isoformat()
                )

        return jsonify({
            "success": True,
            "user": user,
            "stats": {
                "total_trips": int(stats["total_trips"]),
                "total_distance": float(stats["total_distance"]),
                "co2_saved": float(stats["co2_saved"])
            },
            "trips": trips
        }), 200

    except Exception as error:
        print("Dashboard error:", error)

        return jsonify({
            "success": False,
            "message": "Unable to load dashboard."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


@app.route("/api/contact", methods=["POST"])
def save_contact_message():

    connection = None
    cursor = None

    try:

        data = request.get_json(silent=True)

        if not data:
            return jsonify({
                "success": False,
                "error": "Please provide your contact details."
            }), 400

        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip()
        subject = str(data.get("subject", "")).strip()
        message = str(data.get("message", "")).strip()

        if not all([name, email, subject, message]):
            return jsonify({
                "success": False,
                "error": "Please fill in all the fields."
            }), 400

        if len(name) > 100 or len(email) > 150 or len(subject) > 150:
            return jsonify({
                "success": False,
                "error": "One or more fields are too long."
            }), 400

        if "@" not in email:
            return jsonify({
                "success": False,
                "error": "Please enter a valid email address."
            }), 400

        connection = get_contact_db_connection()
        cursor = connection.cursor()

        sql = """
            INSERT INTO contact_messages
            (name, email, subject, message)
            VALUES (%s, %s, %s, %s)
        """

        values = (name, email, subject, message)

        cursor.execute(sql, values)
        connection.commit()

        return jsonify({
            "success": True,
            "message": "Your message has been submitted successfully!"
        }), 201

    except mysql.connector.Error as error:

        print("Contact database error:", error)

        if connection and connection.is_connected():
            connection.rollback()

        return jsonify({
            "success": False,
            "error": "Unable to save your message. Please try again."
        }), 500

    except Exception as error:

        print("Contact form error:", error)

        return jsonify({
            "success": False,
            "error": "Something went wrong. Please try again."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()




    # ==============================
# SIGNUP API
# ==============================

@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}

    name = data.get("name", "").strip()
    email = data.get("email", "").strip().lower()
    mobile = data.get("mobile", "").strip()
    password = data.get("password", "")

    # Validate fields
    if not name or not email or not mobile or not password:
        return jsonify({
            "success": False,
            "message": "Please fill in all fields."
        }), 400

    if len(mobile) != 10 or not mobile.isdigit():
        return jsonify({
            "success": False,
            "message": "Enter a valid 10-digit mobile number."
        }), 400

    if len(password) < 8:
        return jsonify({
            "success": False,
            "message": "Password must contain at least 8 characters."
        }), 400

    # Securely hash the password
    password_hash = generate_password_hash(password)

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO users (name, email, mobile, password_hash)
            VALUES (%s, %s, %s, %s)
        """, (name, email, mobile, password_hash))

        connection.commit()

# Automatically log in the newly registered user
        session["user_email"] = email
        session["user_name"] = name

        return jsonify({
    "success": True,
    "message": "Your EcoMove account has been created successfully!"
}), 201
    except mysql.connector.IntegrityError:
        return jsonify({
            "success": False,
            "message": "This email is already registered. Please login."
        }), 409

    except mysql.connector.Error:
        if connection:
            connection.rollback()

        return jsonify({
            "success": False,
            "message": "Unable to create your account. Please try again."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({
            "success": False,
            "message": "Please enter your email and password."
        }), 400

    connection = None
    cursor = None

    try:
        connection = get_contact_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT name, email, password_hash
            FROM users
            WHERE email = %s
        """, (email,))

        user = cursor.fetchone()

        if not user or not check_password_hash(
            user["password_hash"], password
        ):
            return jsonify({
                "success": False,
                "message": "Invalid email or password."
            }), 401

        session["user_email"] = user["email"]
        session["user_name"] = user["name"]

        return jsonify({
            "success": True,
            "message": "Login successful!",
            "redirect": "/dashboard"
        }), 200

    except mysql.connector.Error as e:
        print("Login database error:", e)
        return jsonify({
            "success": False,
            "message": "Unable to login. Please try again."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()

    return jsonify({
        "success": True,
        "message": "Logged out successfully."
    }), 200

# =========================================================
# START FLASK
# KEEP THIS BLOCK AT THE VERY BOTTOM OF THE FILE
# =========================================================

if __name__ == "__main__":

    print()
    print("=" * 60)

    print("🌱 EcoMove Smart Transportation Planner")

    print("=" * 60)

    print("Flask server starting...")

    print("Open:")
    print("http://127.0.0.1:5000")

    print()

    print(
        "Groq AI (Primary):",
        "Configured" if GROQ_API_KEY else "NOT CONFIGURED"
    )

    print(
        "Gemini AI (Backup):",
        "Configured" if GEMINI_API_KEY else "NOT CONFIGURED"
    )

    print(
        "Weather API:",
        "Configured" if WEATHER_API_KEY else "NOT CONFIGURED"
    )

    print(
        "Route API:",
        "Configured" if OPENROUTESERVICE_API_KEY else "NOT CONFIGURED"
    )

    print("=" * 60)

    print()

    app.run(
        debug=True,
        host="127.0.0.1",
        port=5000
    )
