from hashlib import sha256
import hmac
import secrets
from time import time

from fastapi.testclient import TestClient

from artworkiq.api import create_app
from artworkiq.store import Store


def test_team_signup_creates_a_persistent_account(tmp_path):
    codes = {"design": "design-enrollment-for-api-tests", "product": "product-enrollment-for-api-tests"}
    app = create_app(tmp_path, team_passwords={}, team_signup_codes=codes)
    credentials = {"username": "Casey.Designer", "password": "a private password for Casey"}

    with TestClient(app) as client:
        unauthorized = client.post("/api/auth/design/signup", json={**credentials, "signup_code": codes["product"]})
        assert unauthorized.status_code == 403
        assert client.get("/api/projects").status_code == 401
        assert client.post("/api/auth/design/login", json=credentials).status_code == 401
        assert client.post("/api/auth/design/signup", json={**credentials, "username": "design",
                                                           "signup_code": codes["design"]}).status_code == 422

        registration = {**credentials, "signup_code": codes["design"]}
        response = client.post("/api/auth/design/signup", json=registration)
        assert response.status_code == 201, response.text
        assert response.json() == {"team": "design", "username": "casey.designer"}
        assert "httponly" in response.headers["set-cookie"].lower()
        assert client.get("/api/projects").status_code == 200
        assert client.get("/api/product/requests").status_code == 401
        assert client.post("/api/auth/design/signup", json={**registration, "username": "casey.designer",
                                                           "password": "duplicate attempt password"}).status_code == 409
        with app.state.store.db() as database:
            salt, digest = database.execute("SELECT salt, password_digest FROM team_accounts").fetchone()
        assert len(salt) == 16 and len(digest) == 32
        assert client.post("/api/auth/design/logout").status_code == 200
        assert client.get("/api/projects").status_code == 401

    # Named accounts continue to work after restart even if team enrollment is closed.
    with TestClient(create_app(tmp_path, team_passwords={}, team_signup_codes={})) as client:
        assert client.post("/api/auth/product/login", json=credentials).status_code == 401
        assert client.post("/api/auth/design/login", json=credentials).status_code == 200
        assert client.get("/api/auth/design/session").json()["username"] == "casey.designer"
        assert client.get("/api/projects").status_code == 200


def test_signup_preserves_a_session_created_before_the_upgrade(tmp_path):
    store = Store(tmp_path)
    password = "existing-shared-design-password"
    token = secrets.token_urlsafe(32)
    digest = hmac.new(password.encode(), token.encode(), sha256).hexdigest()
    with store.db() as database, database:
        database.execute("CREATE TABLE team_sessions (team TEXT NOT NULL, digest TEXT PRIMARY KEY, expires_at INTEGER NOT NULL)")
        database.execute("INSERT INTO team_sessions VALUES (?, ?, ?)", ("design", digest, int(time()) + 3600))

    app = create_app(tmp_path, team_passwords={"design": password}, team_signup_codes={"product": "product-enrollment"})
    with TestClient(app) as client:
        client.cookies.set("artworkiq_design_session", token)
        assert client.get("/api/auth/design/session").json()["username"] == "design"
        assert client.get("/api/projects").status_code == 200
        response = client.post("/api/auth/product/signup", json={"username": "new.product", "password": "a private product password",
                                                                 "signup_code": "product-enrollment"})
        assert response.status_code == 201
        assert client.get("/api/product/requests").status_code == 200
        assert client.post("/api/auth/product/logout").status_code == 200
        assert client.get("/api/product/requests").status_code == 401
        assert client.get("/api/projects").status_code == 200
