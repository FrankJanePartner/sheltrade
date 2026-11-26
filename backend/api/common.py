from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
import uuid
from decimal import Decimal, InvalidOperation
from functools import wraps

import psycopg
import requests
from django.http import JsonResponse
from psycopg.rows import dict_row


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def config(name):
    value = os.getenv(name)
    if not value:
        raise Problem(f"Server configuration missing: {name}", 503)
    return value


active_connection = ContextVar("active_connection", default=None)


@contextmanager
def database():
    current = active_connection.get()
    if current is not None:
        yield current
        return
    with psycopg.connect(config("DATABASE_URL"), row_factory=dict_row, connect_timeout=5) as connection:
        yield connection


def identity(request):
    token = request.headers.get("Authorization", "")
    if not token.startswith("Bearer ") or not token[7:].strip():
        raise Problem("Please sign in.", 401)
    response = requests.get(config("SUPABASE_URL").rstrip("/") + "/auth/v1/user",
                            headers={"apikey": config("SUPABASE_PUBLISHABLE_KEY"), "Authorization": token},
                            timeout=8)
    if response.status_code in (401, 403):
        raise Problem("Session expired. Please sign in again.", 401)
    response.raise_for_status()
    return uuid.UUID(response.json()["id"])


def run_once(user, data, fn, key):
    # The receipt commits with the ledger change. Only a successful request is cached.
    from psycopg.types.json import Jsonb
    from django.core.serializers.json import DjangoJSONEncoder

    identifier = uuid.UUID(key)
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    with database() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(identifier),))
        row = db.execute("SELECT * FROM sheltrade_private.receipts WHERE id=%s", (identifier,)).fetchone()
        if row:
            if (row["user_id"], row["operation"], row["digest"]) != (user, fn.__name__, digest):
                raise Problem("Request reference already used.", 409)
            return row["response"]
        token = active_connection.set(db)
        try:
            result = json.loads(json.dumps(fn(user, data), cls=DjangoJSONEncoder))
        finally:
            active_connection.reset(token)
        db.execute("INSERT INTO sheltrade_private.receipts VALUES (%s,%s,%s,%s,%s)",
                   (identifier, user, fn.__name__, digest, Jsonb(result)))
        return result


def endpoint(method="POST", private=True, once=False):
    def decorate(fn):
        @wraps(fn)
        def handle(request):
            try:
                if request.method != method:
                    raise Problem("Method not allowed.", 405)
                user = identity(request) if private else None
                data = json.loads(request.body or b"{}") if method == "POST" else request.GET
                if not isinstance(data, dict):
                    raise Problem("Expected a JSON object.")
                result = run_once(user, data, fn, request.headers.get("Idempotency-Key", "")) if once else fn(user, data)
                return JsonResponse({"success": True, **result})
            except Problem as exc:
                return JsonResponse({"success": False, "message": str(exc)}, status=exc.status)
            except (ValueError, KeyError, TypeError, InvalidOperation):
                return JsonResponse({"success": False, "message": "Invalid request or response."}, status=400)
            except (requests.RequestException, psycopg.Error):
                return JsonResponse({"success": False, "message": "Service temporarily unavailable."}, status=503)
        return handle
    return decorate


def field(data, key, limit=255):
    value = data.get(key)
    if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
        raise Problem(f"Invalid {key}.")
    return value.strip()


def positive(value):
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0 or number >= 10**10:
        raise Problem("Amount is outside the supported range.")
    return number


def money(value):
    number = positive(value)
    if number != number.quantize(Decimal(".01")):
        raise Problem("Amounts must use at most two decimal places.")
    return number
