"""Local team registration, credentials, and revocable browser sessions."""

from hashlib import pbkdf2_hmac, sha256
import hmac
import os
import secrets
from time import time
from typing import Literal

from dotenv import dotenv_values
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from .store import Store


Team = Literal["product", "design"]
TEAMS = {"product": "Product Team", "design": "Design Team"}
SESSION_SECONDS = 12 * 60 * 60
LOGIN_WINDOW_SECONDS = 60
MAX_LOGIN_FAILURES = 8
PASSWORD_ITERATIONS = 600_000


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=256)


class Registration(Credentials):
    password: SecretStr = Field(min_length=15, max_length=256)
    signup_code: SecretStr = Field(min_length=1, max_length=256)


def session_cookie(team: Team) -> str:
    return f"artworkiq_{team}_session"


def _password_digest(password: str, salt: bytes) -> bytes:
    return pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)


def _team_settings(local, setting: str) -> dict[Team, str]:
    values = {}
    for team in TEAMS:
        key = f"ARTWORKIQ_{team.upper()}_{setting}"
        values[team] = os.getenv(key, local.get(key) or "")
    return values


def _attempt_window(database, key: str, now: int) -> tuple[int, int]:
    attempt = database.execute("SELECT failures, reset_at FROM team_login_attempts WHERE team = ?", (key,)).fetchone()
    failures, reset_at = attempt if attempt and attempt[1] > now else (0, now + LOGIN_WINDOW_SECONDS)
    if failures >= MAX_LOGIN_FAILURES:
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.",
                            headers={"Retry-After": str(reset_at - now)})
    return failures, reset_at


def _record_failure(database, key: str, failures: int, reset_at: int) -> None:
    database.execute("""INSERT INTO team_login_attempts VALUES (?, ?, ?)
        ON CONFLICT(team) DO UPDATE SET failures = excluded.failures, reset_at = excluded.reset_at""",
                     (key, failures + 1, reset_at))


class TeamSessions:
    def __init__(self, store: Store, passwords: dict[Team, str] | None = None,
                 signup_codes: dict[Team, str] | None = None):
        self.store = store
        local = dotenv_values(store.root / "team-access.env", interpolate=False)
        self.passwords = passwords if passwords is not None else _team_settings(local, "PASSWORD")
        self.signup_codes = signup_codes if signup_codes is not None else _team_settings(local, "SIGNUP_CODE")
        with store.db() as database, database:
            database.execute("BEGIN IMMEDIATE")
            database.execute("""CREATE TABLE IF NOT EXISTS team_sessions (
                team TEXT NOT NULL, digest TEXT PRIMARY KEY, expires_at INTEGER NOT NULL, username TEXT
            )""")
            columns = {row[1] for row in database.execute("PRAGMA table_info(team_sessions)")}
            if "username" not in columns:
                database.execute("ALTER TABLE team_sessions ADD COLUMN username TEXT")
            database.execute("""CREATE TABLE IF NOT EXISTS team_accounts (
                team TEXT NOT NULL, username TEXT NOT NULL, salt BLOB NOT NULL, password_digest BLOB NOT NULL,
                PRIMARY KEY (team, username)
            )""")
            database.execute("""CREATE TABLE IF NOT EXISTS team_login_attempts (
                team TEXT PRIMARY KEY, failures INTEGER NOT NULL, reset_at INTEGER NOT NULL
            )""")

    def _session_digests(self, team: Team, token: str) -> tuple[str, str]:
        token_bytes = token.encode()
        digest = sha256(token_bytes).hexdigest()
        shared_password = self.passwords.get(team)
        # Older sessions use a password-keyed digest so rotating a shared password revokes them.
        shared_digest = hmac.new(shared_password.encode(), token_bytes, sha256).hexdigest() if shared_password else digest
        return digest, shared_digest

    def _revoke_session(self, database, team: Team, token: str) -> None:
        database.execute("DELETE FROM team_sessions WHERE team = ? AND digest IN (?, ?)",
                         (team, *self._session_digests(team, token)))

    def _start_session(self, database, team: Team, username: str, previous: str | None, now: int) -> str:
        token = secrets.token_urlsafe(32)
        digest, shared_digest = self._session_digests(team, token)
        database.execute("DELETE FROM team_sessions WHERE expires_at <= ?", (now,))
        if previous:
            self._revoke_session(database, team, previous)
        database.execute("INSERT INTO team_sessions (team, digest, expires_at, username) VALUES (?, ?, ?, ?)",
                         (team, shared_digest if username == team else digest, now + SESSION_SECONDS, username))
        return token

    def sign_in(self, team: Team, credentials: Credentials, previous: str | None) -> tuple[str, str]:
        username = credentials.username.strip().casefold()
        password = credentials.password.get_secret_value()
        with self.store.db() as database:
            _attempt_window(database, team, int(time()))
            account = database.execute("SELECT salt, password_digest FROM team_accounts WHERE team = ? AND username = ?",
                                       (team, username)).fetchone()
        if username == team:
            shared_password = self.passwords.get(team)
            if not shared_password:
                raise HTTPException(503, f"Ask the workspace owner to configure {TEAMS[team]} access.")
            valid = hmac.compare_digest(password.encode(), shared_password.encode())
        else:
            salt, expected = account if account else (bytes(16), bytes(32))
            valid = hmac.compare_digest(_password_digest(password, salt), expected) and account is not None
        with self.store.db() as database, database:
            database.execute("BEGIN IMMEDIATE")
            now = int(time())
            failures, reset_at = _attempt_window(database, team, now)
            if valid:
                database.execute("DELETE FROM team_login_attempts WHERE team = ?", (team,))
                return self._start_session(database, team, username, previous, now), username
            _record_failure(database, team, failures, reset_at)
        raise HTTPException(401, "The username or password is incorrect for this workspace.")

    def sign_up(self, team: Team, registration: Registration, previous: str | None) -> tuple[str, str]:
        code = self.signup_codes.get(team)
        if not code:
            raise HTTPException(503, f"Ask the workspace owner to configure a {TEAMS[team]} signup code.")
        username = registration.username.strip().casefold()
        if not 3 <= len(username) <= 100 or any(not char.isalnum() and char not in "-._@" for char in username):
            raise HTTPException(422, "Use 3 to 100 letters, numbers, or characters from . _ - @ in your username.")
        if username in TEAMS:
            raise HTTPException(422, "Choose a personal username for your account.")

        key = f"{team}:signup"
        with self.store.db() as database:
            _attempt_window(database, key, int(time()))
        matches = hmac.compare_digest(registration.signup_code.get_secret_value().strip().encode(), code.encode())
        if matches:
            salt = secrets.token_bytes(16)
            digest = _password_digest(registration.password.get_secret_value(), salt)
        with self.store.db() as database, database:
            database.execute("BEGIN IMMEDIATE")
            now = int(time())
            failures, reset_at = _attempt_window(database, key, now)
            if matches:
                created = database.execute("""INSERT INTO team_accounts VALUES (?, ?, ?, ?)
                    ON CONFLICT(team, username) DO NOTHING""", (team, username, salt, digest))
                if created.rowcount != 1:
                    raise HTTPException(409, "That username is already in use for this team.")
                database.execute("DELETE FROM team_login_attempts WHERE team = ?", (key,))
                return self._start_session(database, team, username, previous, now), username
            _record_failure(database, key, failures, reset_at)
        raise HTTPException(403, "The signup code is incorrect for this team.")

    def require(self, team: Team, request: Request) -> str:
        token = request.cookies.get(session_cookie(team))
        if token:
            with self.store.db() as database:
                active = database.execute(
                    "SELECT username FROM team_sessions WHERE team = ? AND digest IN (?, ?) AND expires_at > ?",
                    (team, *self._session_digests(team, token), int(time())),
                ).fetchone()
            if active:
                return active[0] or team
        raise HTTPException(401, f"Sign in to the {TEAMS[team]} workspace.")

    def sign_out(self, team: Team, request: Request) -> None:
        token = request.cookies.get(session_cookie(team))
        if token:
            with self.store.db() as database, database:
                self._revoke_session(database, team, token)


def auth_routes(sessions: TeamSessions) -> APIRouter:
    router = APIRouter(prefix="/api/auth")

    def authenticated(team: Team, token: str, username: str, request: Request, response: Response):
        response.set_cookie(session_cookie(team), token, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.url.scheme == "https", samesite="lax", path="/")
        return {"team": team, "username": username}

    @router.post("/{team}/login")
    def sign_in(team: Team, credentials: Credentials, request: Request, response: Response):
        token, username = sessions.sign_in(team, credentials, request.cookies.get(session_cookie(team)))
        return authenticated(team, token, username, request, response)

    @router.post("/{team}/signup", status_code=201)
    def sign_up(team: Team, registration: Registration, request: Request, response: Response):
        token, username = sessions.sign_up(team, registration, request.cookies.get(session_cookie(team)))
        return authenticated(team, token, username, request, response)

    @router.get("/{team}/session")
    def session(team: Team, request: Request):
        return {"team": team, "username": sessions.require(team, request)}

    @router.post("/{team}/logout")
    def sign_out(team: Team, request: Request, response: Response):
        sessions.sign_out(team, request)
        response.delete_cookie(session_cookie(team), path="/", httponly=True,
                               secure=request.url.scheme == "https", samesite="lax")
        return {"signed_out": True}

    return router
