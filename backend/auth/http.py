"""Cookie session endpoints and administrator management HTTP boundary."""

import hmac
from urllib.parse import urlsplit

from flask import Blueprint, g, jsonify, request

from backend.api_support import ApiError, json_body
from backend.auth.store import COOKIE, csrf_token, token_hash
from backend.identity import current_actor

PUBLIC = {"/api/v1/auth/session", "/api/v1/auth/login"}
WRITES = {"POST", "PATCH", "PUT", "DELETE"}


def snapshot(session=None, demo=False):
    return {"authenticated": bool(session) or demo, "demo": demo, **(session or {})}


def same_origin():
    # Non-browser clients may omit Origin but must still supply action and CSRF headers.
    origin = request.headers.get("Origin")
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise ApiError("Use a same-origin request.", 403)
    if origin:

        def parts(value):
            parsed = urlsplit(value)
            return (
                parsed.scheme,
                parsed.hostname,
                parsed.port or {"http": 80, "https": 443}.get(parsed.scheme),
            )

        try:
            valid = parts(origin) == parts(request.host_url)
        except ValueError:
            valid = False
        if not valid:
            raise ApiError("Use a same-origin request.", 403)


def install_auth(app, get_accounts, is_demo):
    routes = Blueprint("authentication", __name__)

    @app.before_request
    def session_identity():
        if not request.path.startswith("/api/"):
            return
        if request.method in WRITES:
            same_origin()
            if request.headers.get("X-Declarack-Action") != "1":
                raise ApiError("Action requires a request from Declarack.", 403)
        if is_demo():
            g.auth = {
                "user": {
                    "id": "demo",
                    "username": "demo",
                    "role": "admin",
                    "disabled": False,
                }
            }
        else:
            token = request.cookies.get(COOKIE)
            session = get_accounts().session(token)
            if session:
                g.auth = {**session, "csrf_token": csrf_token(token)}
                g.principal = {
                    "id": session["user"]["id"],
                    "session_hash": token_hash(token),
                }
            elif request.path not in PUBLIC:
                raise ApiError("Sign in to continue.", 401)
            if request.method in WRITES and request.path not in PUBLIC:
                if not hmac.compare_digest(
                    request.headers.get("X-Declarack-CSRF", ""), g.auth["csrf_token"]
                ):
                    raise ApiError(
                        "Session verification failed. Reload and try again.", 403
                    )
        if getattr(g, "auth", None):
            g.actor_token = current_actor.set(
                {key: g.auth["user"][key] for key in ("id", "username", "role")}
            )

    @app.teardown_request
    def clear_identity(_error):
        token = g.pop("actor_token", None)
        if token is not None:
            current_actor.reset(token)

    @routes.get("/api/v1/auth/session")
    def session_info():
        return snapshot(getattr(g, "auth", None), is_demo())

    @routes.post("/api/v1/auth/login")
    def login():
        if is_demo():
            return snapshot(g.auth, True)
        body = json_body()
        session = get_accounts().login(
            body.get("username"), body.get("password"), request.remote_addr
        )
        token = session.pop("token")
        response = jsonify(snapshot({**session, "csrf_token": csrf_token(token)}))
        response.set_cookie(
            COOKIE,
            token,
            max_age=get_accounts().lifetime,
            secure=request.is_secure,
            httponly=True,
            samesite="Lax",
            path="/",
        )
        return response

    @routes.post("/api/v1/auth/logout")
    def logout():
        if not is_demo():
            get_accounts().logout(request.cookies.get(COOKIE, ""))
        response = jsonify(ok=True)
        response.delete_cookie(
            COOKIE, path="/", secure=request.is_secure, httponly=True, samesite="Lax"
        )
        return response

    def accounts():
        if is_demo():
            raise ApiError("User management is unavailable in demo mode.", 409)
        return get_accounts()

    @routes.get("/api/v1/users")
    def users():
        return {"users": accounts().list(), "current_user_id": g.auth["user"]["id"]}

    @routes.get("/api/v1/users/activity")
    def account_activity():
        return {"events": accounts().activity()}

    @routes.post("/api/v1/users")
    def create_user():
        body = json_body()
        if set(body) - {"username", "password"}:
            raise ApiError("Provide username and password only.")
        return {
            "user": accounts().create(
                body.get("username"), body.get("password"), g.principal
            )
        }, 201

    @routes.patch("/api/v1/users/<identifier>")
    def update_user(identifier):
        return {"user": accounts().change(identifier, json_body(), g.principal)}

    @routes.post("/api/v1/users/<identifier>/revoke-sessions")
    def revoke_user(identifier):
        accounts().revoke(identifier, g.principal)
        return {"ok": True}

    app.register_blueprint(routes)
