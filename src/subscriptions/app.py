"""Subscription API router: signup, status check, admin list/manage."""
import os
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from security_tokens import MIN_TOKEN_LENGTH, token_is_insecure
from subscriptions import store
from subscriptions.store import SubscriptionCapacityError

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])

VALID_TIERS = {"starter", "professional", "enterprise"}
FunctionId = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$")]
SubscriptionStatus = Literal["new", "contacted", "onboarding", "active", "cancelled"]


class SignupRequest(BaseModel):
    company: str = Field(min_length=2, max_length=200)
    contactName: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=40)
    industry: str | None = Field(default=None, max_length=80)
    tier: str
    sites: int | None = Field(default=1, ge=1, le=1000)
    cameras: int | None = Field(default=None, ge=1, le=100000)
    functions: list[FunctionId] = Field(default_factory=list, max_length=105)
    notes: str | None = Field(default=None, max_length=2000)


class AdminStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: SubscriptionStatus


def _admin_ok(x_admin_token: str | None):
    """Validate admin token; reject empty, placeholder, or short values."""
    expected = os.environ.get("VISION_ADMIN_TOKEN", "")
    if token_is_insecure(expected):
        raise HTTPException(
            503,
            "admin token not configured or insecure (must be 16+ chars, not 'change-me')",
        )
    if x_admin_token is None or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(401, "invalid admin token")


def _client_source(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(request: Request, attr: str, detail: str) -> None:
    limiter = getattr(request.app.state, attr, None)
    if limiter is None or not limiter.allow(_client_source(request)):
        raise HTTPException(429, detail, headers={"Retry-After": "60"})


@router.post("")
def signup(request: Request, body: SignupRequest):
    _enforce_rate_limit(request, "signup_rate_limiter", "signup rate limit exceeded")
    if body.tier not in VALID_TIERS:
        raise HTTPException(400, f"tier must be one of {sorted(VALID_TIERS)}")
    try:
        row = store.create_sub(body.model_dump())
    except SubscriptionCapacityError as exc:
        raise HTTPException(503, "signup storage capacity reached") from exc
    forwarded = store.forward_to_base44(row)
    return {"ok": True, "id": row["id"], "tier": row["tier"], "forwardedToPipeline": forwarded}


@router.get("/{sub_id}")
def status(request: Request, sub_id: str, x_admin_token: str | None = Header(default=None)):
    _enforce_rate_limit(request, "admin_rate_limiter", "admin rate limit exceeded")
    _admin_ok(x_admin_token)
    row = store.get_sub(sub_id)
    if not row:
        raise HTTPException(404, "subscription not found")
    return {
        "id": row["id"], "company": row["company"], "tier": row["tier"],
        "status": row["status"], "created_at": row["created_at"],
        "functions": row["functions"],
    }


@router.get("")
def admin_list(
    request: Request,
    status: str | None = None,
    x_admin_token: str | None = Header(default=None),
):
    _enforce_rate_limit(request, "admin_rate_limiter", "admin rate limit exceeded")
    _admin_ok(x_admin_token)
    return {"subscriptions": store.list_subs(status)}


@router.patch("/{sub_id}")
def admin_set_status(
    request: Request,
    sub_id: str,
    body: AdminStatusUpdate,
    x_admin_token: str | None = Header(default=None),
):
    _enforce_rate_limit(request, "admin_mutate_rate_limiter", "admin rate limit exceeded")
    _admin_ok(x_admin_token)
    if not store.set_status(sub_id, body.status):
        raise HTTPException(404, "subscription not found")
    return {"ok": True, "id": sub_id, "status": body.status}
