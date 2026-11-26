import uuid
from decimal import Decimal, ROUND_HALF_UP

from psycopg.types.json import Jsonb

from . import providers
from .common import Problem


def wallet(db, user):
    row = db.execute("SELECT id, balance, currency FROM wallets WHERE user_id=%s ORDER BY created_at LIMIT 1 FOR UPDATE", (user,)).fetchone()
    if not row:
        raise Problem("Wallet unavailable.", 409)
    return row


def converted(amount, source, target):
    if source != target:
        rates = providers.exchange()
        if source not in rates or target not in rates:
            raise Problem("Currency conversion unavailable.", 503)
        amount = amount * Decimal(str(rates[target])) / Decimal(str(rates[source]))
    amount = amount.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise Problem("Amount is below the wallet minimum.")
    return amount


def debit(db, account, amount):
    if amount > account["balance"]:
        raise Problem("Insufficient wallet balance.", 409)
    db.execute("UPDATE wallets SET balance=balance-%s WHERE id=%s", (amount, account["id"]))


def record(db, user, account, kind, amount, description, metadata, status="pending", identifier=None):
    identifier = identifier or uuid.uuid4()
    db.execute("""INSERT INTO transactions (id,user_id,wallet_id,type,amount,currency,description,metadata,status)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (identifier, user, account["id"], kind, amount, account["currency"], description, Jsonb(metadata), status))
    return identifier
