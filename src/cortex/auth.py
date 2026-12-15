'''
    Sign-in with cookies the server sets. A short-lived access token (a signed JWT) proves who is calling; a long-lived refresh token
    (random, kept in Redis) gets a new access token. Both are HttpOnly cookies, so page scripts cannot read them.

    Redis is what makes a session revocable. Every sign-in starts a family of refresh tokens: each use of a refresh token swaps it for a
    new one and marks the old one as used. A used token shown again means someone copied it, so the whole family is revoked, and so
    are the access tokens that carry its id. Logout revokes the family too.
'''
import hashlib
import re
import secrets
import time
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from redis.exceptions import RedisError

from cortex import users
from cortex.logger import setup_logger
from cortex.redis_client import r
from cortex.settings import settings

logger = setup_logger('auth')

ACCESS, REFRESH = "cortex_access", "cortex_refresh"  # cookie names
ACCESS_TTL = settings.ACCESS_MINUTES * 60
REFRESH_TTL = settings.REFRESH_DAYS * 86400
GRACE = 10  # seconds: two tabs refreshing at once send the same token; the second one is not a theft
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60  # wrong passwords allowed per email and address, then a wait
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash("not a real password")  # checked when the email is unknown, so a miss takes as long as a wrong password


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # Redis holds the hash: a copy of the database does not hold usable tokens


def _unauthorized(detail: str = "Not signed in.") -> HTTPException:
    return HTTPException(401, detail)


def _access_token(user_id: str, family: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "fam": family, "typ": "access", "jti": uuid.uuid4().hex, "iat": now, "exp": now + ACCESS_TTL},
                      settings.JWT_SECRET.get_secret_value(), algorithm="HS256")


def _start_session(response: Response, user_id: str, family: str | None = None) -> None:
    '''
        Issues a new access token and a new refresh token, and sets both cookies.
    '''
    family = family or uuid.uuid4().hex
    refresh = secrets.token_urlsafe(32)
    r.set(f"rt:{_sha(refresh)}", f"{user_id}|{family}", ex=REFRESH_TTL)
    secure = settings.COOKIE_SECURE
    response.set_cookie(ACCESS, _access_token(user_id, family), max_age=ACCESS_TTL, httponly=True, secure=secure, samesite="lax", path="/")
    # strict: the refresh cookie is never sent with a request that another site starts
    response.set_cookie(REFRESH, refresh, max_age=REFRESH_TTL, httponly=True, secure=secure, samesite="strict", path="/")


def _end_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS, path="/")
    response.delete_cookie(REFRESH, path="/")


def _revoke_family(family: str) -> None:
    r.set(f"fam_revoked:{family}", 1, ex=REFRESH_TTL)  # as long as any token of the family could live


def current_user(request: Request) -> str:
    '''
        The signed-in user's id, or a 401. Every endpoint that needs a user depends on this.
    '''
    if not (token := request.cookies.get(ACCESS)):
        raise _unauthorized()
    try:
        claims = jwt.decode(token, settings.JWT_SECRET.get_secret_value(), algorithms=["HS256"], options={"require": ["exp", "iat", "sub", "fam"]})
    except jwt.PyJWTError:
        raise _unauthorized()
    if claims.get("typ") != "access":
        raise _unauthorized()
    try:
        revoked = r.exists(f"fam_revoked:{claims['fam']}")
    except RedisError:
        logger.exception("Redis is unreachable")
        raise HTTPException(503, "Sign-in is unavailable right now.")  # fail closed: a revoked session must not get through
    if revoked:
        raise _unauthorized()
    return claims["sub"]


def _rotate(response: Response, refresh_token: str | None) -> str:
    '''
        Swaps a valid refresh token for a new one (and a new access token). Returns the user id.
    '''
    if not refresh_token:
        raise _unauthorized()
    key = _sha(refresh_token)
    try:
        value = r.getdel(f"rt:{key}")  # take it in one step, so two requests cannot both use it
        if value is None:
            if used := r.get(f"rt_used:{key}"):
                family, when = used.split("|")
                if time.time() - float(when) > GRACE:  # shown again later: a copy was used, so end the whole session
                    _revoke_family(family)
                    logger.warning("Refresh token reuse: family %s revoked", family)
            raise _unauthorized()
        user_id, family = value.split("|")
        if r.exists(f"fam_revoked:{family}"):
            raise _unauthorized()
        r.set(f"rt_used:{key}", f"{family}|{time.time()}", ex=REFRESH_TTL)
    except RedisError:
        logger.exception("Redis is unreachable")
        raise HTTPException(503, "Sign-in is unavailable right now.")
    if users.get(user_id) is None:  # the account is gone
        _revoke_family(family)
        raise _unauthorized()
    _start_session(response, user_id, family)
    return user_id


router = APIRouter(prefix="/auth", tags=["auth"])


SPECIAL = re.compile(r"[^\w\s]|_")  # not a letter, digit or space; \w also covers letters like é, so those do not count


def _normal_email(v: str) -> str:
    v = v.strip().lower()
    if not EMAIL.match(v):
        raise ValueError("Enter a valid email address.")
    return v


class Registration(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=128)  # the cap keeps a huge password from costing the server time to hash

    _email = field_validator("email")(_normal_email)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter.")
        if not SPECIAL.search(v[1:]):
            raise ValueError("Password must contain at least one special character apart from the first character.")
        if v[0].isdigit():
            raise ValueError("Password should not start with a number.")
        return v


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    _email = field_validator("email")(_normal_email)


def _public(user: dict) -> dict:
    return {"id": str(user["id"]), "email": user["email"]}


@router.post("/register", status_code=201)
def register(req: Registration, response: Response) -> dict:
    if not settings.ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is closed.")
    email = req.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    if (user := users.create(email, hasher.hash(req.password))) is None:
        raise HTTPException(409, "An account with this email already exists.")
    _start_session(response, str(user["id"]))
    return _public(user)


@router.post("/login")
def login(req: Login, request: Request, response: Response) -> dict:
    email = req.email.strip().lower()
    fails = f"login_fail:{request.client.host if request.client else '-'}:{email}"
    try:
        if int(r.get(fails) or 0) >= MAX_FAILS:
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    except RedisError:
        logger.exception("Redis is unreachable")
        raise HTTPException(503, "Sign-in is unavailable right now.")
    user = users.by_email(email)
    try:
        hasher.verify(user["password_hash"] if user else DUMMY_HASH, req.password)
        ok = user is not None
    except (VerifyMismatchError, InvalidHashError):
        ok = False
    if not ok:
        pipe = r.pipeline()
        pipe.incr(fails)
        pipe.expire(fails, FAIL_WINDOW)
        pipe.execute()
        raise _unauthorized("Wrong email or password.")
    r.delete(fails)
    _start_session(response, str(user["id"]))
    return _public(user)


@router.post("/refresh")
def refresh(request: Request, response: Response) -> dict:
    user = users.get(_rotate(response, request.cookies.get(REFRESH)))
    return _public(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    '''
        Ends the session: its refresh token is deleted and its family is revoked, which also stops the access token that is still valid.
        Never fails for the caller: whatever cookies they have are cleared.
    '''
    # two separate tries: the cookies can each be missing or unusable, and a failure on one must not skip the other
    try:
        if token := request.cookies.get(REFRESH):
            if value := r.getdel(f"rt:{_sha(token)}"):
                _revoke_family(value.split("|")[1])
    except RedisError:
        logger.exception("Could not revoke a session through its refresh token on logout")
    try:
        if token := request.cookies.get(ACCESS):
            claims = jwt.decode(token, settings.JWT_SECRET.get_secret_value(), algorithms=["HS256"], options={"verify_exp": False})
            if claims.get("fam"):
                _revoke_family(claims["fam"])
    except (RedisError, jwt.PyJWTError):
        logger.exception("Could not revoke a session through its access token on logout")
    _end_cookies(response)


@router.get("/me")
def me(user_id: str = Depends(current_user)) -> dict:
    if (user := users.get(user_id)) is None:
        raise _unauthorized()
    return _public(user)
