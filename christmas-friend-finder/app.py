"""Flask web application for Christmas Friend Finder."""

import os
import threading

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
import db


def create_app(init_database: bool = True, lazy_init_db: bool = False) -> Flask:
    """Application factory for Christmas Friend Finder."""
    app = Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.config.from_object(Config)
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=Config.IS_PRODUCTION,
    )

    db_state = {"initialized": bool(init_database)}
    db_init_lock = threading.Lock()

    if init_database:
        db.init_db(seed_defaults=True)

    if lazy_init_db:
        @app.before_request
        def ensure_db_ready():
            if db_state["initialized"]:
                return None
            if request.path.startswith("/static/") or request.path == "/health":
                return None
            with db_init_lock:
                if not db_state["initialized"]:
                    db.init_db(seed_defaults=True)
                    db_state["initialized"] = True
            return None

    @app.route("/health", methods=["GET"])
    def health_check():
        """Lightweight healthcheck endpoint."""
        if db.check_db_health():
            return jsonify({"ok": True, "database": "connected"}), 200
        return jsonify({"ok": False, "database": "unreachable"}), 503

    @app.after_request
    def add_no_cache_headers(response):
        """Prevent stale browser caching across login, wheel, and result pages."""
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = (
                "no-store, no-cache, must-revalidate, max-age=0"
            )
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.route("/", methods=["GET"])
    def login_page():
        if session.get("turn_completed"):
            return redirect(url_for("turn_complete_page"))
        pid = session.get("participant_id")
        if pid is not None:
            participant = db.get_participant_by_id(pid)
            if participant is not None:
                if participant["has_drawn"] or db.get_assignment_for_giver(pid):
                    return redirect(url_for("result_page"))
                return redirect(url_for("wheel_page"))
            session.pop("participant_id", None)
            session.pop("participant_name", None)

        status_list = db.list_participants_status()
        total_count = len(status_list)
        remaining_count = sum(1 for p in status_list if not p["has_drawn"])
        return render_template(
            "login.html",
            total_count=total_count,
            remaining_count=remaining_count,
        )

    @app.route("/api/login", methods=["POST"])
    def api_login():
        if session.get("turn_completed"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Your turn is complete! Please pass the device to the organizer.",
                        "redirect": url_for("turn_complete_page"),
                    }
                ),
                403,
            )

        payload = request.get_json(silent=True) or {}
        raw_name = payload.get("name", "")
        clean_name = db.normalize_name(raw_name)

        if not clean_name:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Please enter your registered name to unwrap the wheel!",
                    }
                ),
                400,
            )

        participant = db.get_participant_by_name(clean_name)
        if participant is None:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": (
                            f'We could not find "{clean_name}" on the Christmas guest list. '
                            "Please check your spelling or ask the organizer."
                        ),
                    }
                ),
                404,
            )

        pid = participant["participant_id"]
        if participant["has_drawn"] or db.get_assignment_for_giver(pid) is not None:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": (
                            f"Ho ho hold on! {participant['participant_name']} has already "
                            "drawn a Christmas Friend and cannot participate again."
                        ),
                    }
                ),
                403,
            )

        available = db.get_available_participants_for(pid)
        if not available:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": (
                            "All eligible Christmas Friends have already been assigned! "
                            "Please contact the organizer."
                        ),
                    }
                ),
                409,
            )

        session["participant_id"] = pid
        session["participant_name"] = participant["participant_name"]

        return jsonify(
            {
                "ok": True,
                "participant_id": pid,
                "participant_name": participant["participant_name"],
                "redirect": url_for("wheel_page"),
            }
        )

    @app.route("/wheel", methods=["GET"])
    def wheel_page():
        if session.get("turn_completed"):
            return redirect(url_for("turn_complete_page"))

        pid = session.get("participant_id")
        if pid is None:
            return redirect(url_for("login_page"))

        participant = db.get_participant_by_id(pid)
        if participant is None:
            session.clear()
            return redirect(url_for("login_page"))

        if participant["has_drawn"] or db.get_assignment_for_giver(pid) is not None:
            return redirect(url_for("result_page"))

        available = db.get_available_participants_for(pid)
        return render_template(
            "wheel.html",
            participant=participant,
            available_count=len(available),
        )

    @app.route("/api/wheel-data", methods=["GET"])
    def api_wheel_data():
        if session.get("turn_completed"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Your turn is complete! Please pass the device to the organizer.",
                        "redirect": url_for("turn_complete_page"),
                    }
                ),
                403,
            )

        pid = session.get("participant_id")
        if pid is None:
            return jsonify({"ok": False, "error": "Not logged in."}), 401

        participant = db.get_participant_by_id(pid)
        if participant is None:
            session.clear()
            return jsonify({"ok": False, "error": "Participant not found."}), 401

        if participant["has_drawn"] or db.get_assignment_for_giver(pid) is not None:
            return (
                jsonify(
                    {
                        "ok": False,
                        "already_drawn": True,
                        "redirect": url_for("result_page"),
                        "error": "You have already drawn your Christmas Friend.",
                    }
                ),
                409,
            )

        available = db.get_available_participants_for(pid)
        return jsonify(
            {
                "ok": True,
                "participant": {
                    "participant_id": participant["participant_id"],
                    "participant_name": participant["participant_name"],
                },
                "available_count": len(available),
            }
        )

    @app.route("/api/spin", methods=["POST"])
    def api_spin():
        if session.get("turn_completed"):
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Your turn is complete! Please pass the device to the organizer.",
                        "redirect": url_for("turn_complete_page"),
                    }
                ),
                403,
            )

        pid = session.get("participant_id")
        if pid is None:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Your session expired. Please log in again.",
                        "redirect": url_for("login_page"),
                    }
                ),
                401,
            )

        try:
            assignment = db.perform_atomic_spin(pid)
        except db.AssignmentError as err:
            payload = {
                "ok": False,
                "error": err.message,
                "code": err.code,
            }
            if err.code == "already_drawn":
                payload["already_drawn"] = True
                payload["redirect"] = url_for("result_page")
            return jsonify(payload), err.status_code

        return jsonify(
            {
                "ok": True,
                "giver_id": assignment["giver_id"],
                "giver_name": assignment["giver_name"],
                "receiver_id": assignment["receiver_id"],
                "receiver_name": assignment["receiver_name"],
                "redirect": url_for("result_page"),
            }
        )

    @app.route("/result", methods=["GET"])
    def result_page():
        if session.get("turn_completed"):
            return redirect(url_for("turn_complete_page"))

        pid = session.get("participant_id")
        if pid is None:
            return redirect(url_for("login_page"))

        participant = db.get_participant_by_id(pid)
        if participant is None:
            session.clear()
            return redirect(url_for("login_page"))

        assignment = db.get_assignment_for_giver(pid)
        if assignment is None:
            return redirect(url_for("wheel_page"))

        return render_template(
            "result.html",
            giver_name=assignment["giver_name"],
            receiver_name=assignment["receiver_name"],
            assigned_at=assignment["assigned_at"],
        )

    @app.route("/turn-complete", methods=["GET", "POST"])
    def turn_complete_page():
        if request.method == "POST":
            session.pop("participant_id", None)
            session.pop("participant_name", None)
            session.pop("is_organizer", None)
            session["turn_completed"] = True
            return redirect(url_for("turn_complete_page"))

        if not session.get("turn_completed"):
            pid = session.get("participant_id")
            if pid is not None:
                participant = db.get_participant_by_id(pid)
                if participant is not None:
                    if participant["has_drawn"] or db.get_assignment_for_giver(pid):
                        return redirect(url_for("result_page"))
                    return redirect(url_for("wheel_page"))
            return redirect(url_for("login_page"))

        return render_template("turn_complete.html")

    @app.route("/logout", methods=["GET", "POST"])
    def logout():
        # Preserve organizer flag only if explicitly desired? No, clear participant session completely.
        session.pop("participant_id", None)
        session.pop("participant_name", None)
        if session.get("turn_completed"):
            return redirect(url_for("turn_complete_page"))
        return redirect(url_for("login_page"))

    # --- Organizer / Event Management (Never reveals giver->receiver pairings) ---

    @app.route("/organizer", methods=["GET"])
    def organizer_page():
        is_authed = bool(session.get("is_organizer"))
        device_locked = bool(session.get("turn_completed"))
        participants = db.list_participants_status() if is_authed else []
        return render_template(
            "organizer.html",
            is_authed=is_authed,
            device_locked=device_locked,
            participants=participants,
        )

    @app.route("/api/organizer/auth", methods=["POST"])
    def api_organizer_auth():
        if not Config.ORGANIZER_PIN:
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": "Organizer panel is disabled (ORGANIZER_PIN not configured).",
                    }
                ),
                503,
            )
        payload = request.get_json(silent=True) or {}
        pin = (payload.get("pin") or "").strip()
        if pin != Config.ORGANIZER_PIN:
            return jsonify({"ok": False, "error": "Invalid organizer passcode."}), 403
        session["is_organizer"] = True
        return jsonify({"ok": True})

    @app.route("/api/organizer/logout", methods=["POST"])
    def api_organizer_logout():
        session.pop("is_organizer", None)
        return jsonify({"ok": True})

    @app.route("/api/organizer/participants", methods=["GET", "POST"])
    def api_organizer_participants():
        if not session.get("is_organizer"):
            return jsonify({"ok": False, "error": "Organizer access required."}), 403

        if request.method == "GET":
            return jsonify({"ok": True, "participants": db.list_participants_status()})

        payload = request.get_json(silent=True) or {}
        name = payload.get("name", "")
        try:
            created = db.add_participant(name)
        except db.AssignmentError as err:
            return jsonify({"ok": False, "error": err.message}), err.status_code
        return jsonify({"ok": True, "participant": created}), 201

    @app.route("/api/organizer/participants/<int:participant_id>", methods=["DELETE"])
    def api_organizer_delete_participant(participant_id: int):
        if not session.get("is_organizer"):
            return jsonify({"ok": False, "error": "Organizer access required."}), 403
        try:
            db.remove_participant(participant_id)
        except db.AssignmentError as err:
            return jsonify({"ok": False, "error": err.message}), err.status_code
        return jsonify({"ok": True})

    @app.route("/api/organizer/reset-device", methods=["POST"])
    def api_organizer_reset_device():
        if not session.get("is_organizer"):
            return jsonify({"ok": False, "error": "Organizer access required."}), 403
        session.pop("turn_completed", None)
        session.pop("participant_id", None)
        session.pop("participant_name", None)
        session.pop("is_organizer", None)
        return jsonify({"ok": True, "redirect": url_for("login_page")})

    @app.route("/api/organizer/reset", methods=["POST"])
    def api_organizer_reset():
        if not session.get("is_organizer"):
            return jsonify({"ok": False, "error": "Organizer access required."}), 403
        payload = request.get_json(silent=True) or {}
        names = payload.get("names")
        try:
            db.reset_event(participant_names=names)
        except db.AssignmentError as err:
            return jsonify({"ok": False, "error": err.message}), err.status_code
        session.pop("participant_id", None)
        session.pop("participant_name", None)
        session.pop("turn_completed", None)
        return jsonify({"ok": True})

    return app


app = create_app(init_database=False, lazy_init_db=True)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    host = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"
    app.run(host=host, port=port, debug=False, threaded=True)
