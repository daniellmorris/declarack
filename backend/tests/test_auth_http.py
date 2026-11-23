"""Session/CSRF boundaries exercised through real Flask request hooks."""

import tempfile
import unittest

from flask import Flask

from backend.api_support import ApiError
from backend.auth.http import install_auth
from backend.auth.store import COOKIE, Accounts
from backend.errors import OperationError
from backend.identity import current_actor
from backend.storage import Storage

PASSWORD = "http-fixture-password"


class AuthenticationHTTP(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.storage = Storage(self.temp.name)
        self.addCleanup(self.storage.engine.dispose)
        self.accounts = Accounts(self.storage)
        self.accounts.bootstrap(lambda: ("admin", PASSWORD))
        self.app = Flask(__name__)
        for error_type in (ApiError, OperationError):
            self.app.register_error_handler(
                error_type, lambda error: ({"error": str(error)}, error.status)
            )
        install_auth(self.app, lambda: self.accounts, lambda: False)
        self.app.add_url_rule(
            "/", endpoint="shell", view_func=lambda: "public application shell"
        )
        self.app.add_url_rule(
            "/api/private",
            endpoint="private",
            view_func=lambda: {"actor": current_actor.get()},
        )
        self.client = self.app.test_client()

    def login(self, base_url="http://localhost"):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": PASSWORD},
            headers={"X-Declarack-Action": "1"},
            base_url=base_url,
        )
        self.assertEqual(response.status_code, 200, response.json)
        return response

    def test_shell_and_session_are_public_but_every_api_requires_a_cookie(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertFalse(self.client.get("/api/v1/auth/session").json["authenticated"])
        denied = self.client.get(
            "/api/private", headers={"Authorization": "Basic invalid"}
        )
        self.assertEqual(denied.status_code, 401)
        self.assertNotIn("WWW-Authenticate", denied.headers)
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
            ).status_code,
            403,
        )

    def test_https_cookie_csrf_and_logout(self):
        response = self.login("https://localhost")
        cookie = response.headers["Set-Cookie"]
        for attribute in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(attribute, cookie)
        headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": response.json["csrf_token"],
        }
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/logout",
                json={},
                headers={"X-Declarack-Action": "1"},
                base_url="https://localhost",
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/logout",
                json={},
                headers=headers,
                base_url="https://localhost",
            ).status_code,
            200,
        )
        self.assertFalse(
            self.client.get("/api/v1/auth/session", base_url="https://localhost").json[
                "authenticated"
            ]
        )

    def test_cross_origin_login_and_mutations_are_rejected_and_identity_cleared(self):
        login = self.login()
        self.assertIsNone(current_actor.get())
        self.assertEqual(
            self.client.get("/api/private").json["actor"]["username"], "admin"
        )
        self.assertIsNone(current_actor.get())
        headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": login.json["csrf_token"],
            "Origin": "https://attacker.invalid",
        }
        self.assertEqual(
            self.client.post(
                "/api/v1/users",
                json={"username": "other", "password": PASSWORD},
                headers=headers,
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": PASSWORD},
                headers=headers,
            ).status_code,
            403,
        )

    def test_admin_creation_self_disable_and_revocation(self):
        login = self.login()
        headers = {
            "X-Declarack-Action": "1",
            "X-Declarack-CSRF": login.json["csrf_token"],
        }
        created = self.client.post(
            "/api/v1/users",
            json={"username": "newadmin", "password": PASSWORD},
            headers=headers,
        )
        self.assertEqual(created.status_code, 201)
        users = self.client.get("/api/v1/users").json
        self.assertEqual(len(users["users"]), 2)
        self.assertEqual(
            self.client.patch(
                "/api/v1/users/" + users["current_user_id"],
                json={"disabled": True},
                headers=headers,
            ).status_code,
            409,
        )
        response = self.client.post(
            "/api/v1/users/" + users["current_user_id"] + "/revoke-sessions",
            json={},
            headers=headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/private").status_code, 401)
        self.assertIsNone(self.accounts.session(self.client.get_cookie(COOKIE).value))
