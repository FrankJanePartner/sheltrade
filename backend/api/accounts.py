import os
import uuid

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from .common import Problem, database, endpoint, field, money
from .ledger import debit, record, wallet


@endpoint("GET")
def banks(user, data):
    with database() as db:
        db.execute("INSERT INTO bank_details_access_log(user_id) VALUES (%s)", (user,))
        return {"data": db.execute("""SELECT id,bank_name,account_name,account_number,account_type
                                      FROM sheltradeadmin_bankdetail WHERE is_active ORDER BY bank_name""").fetchall()}


@endpoint(once=True)
def funds(user, data):
    kind, amount = field(data, "type"), money(data["amount"])
    with database() as db:
        account = wallet(db, user)
        ref = uuid.uuid4().hex
        if kind == "withdrawal":
            bank, name, number, subtype = [field(data, k) for k in ("bank_name", "account_name", "account_number", "account_type")]
            debit(db, account, amount)
            identifier = record(db, user, account, kind, amount, "Withdrawal to " + bank, {"reserved": True})
            row = db.execute("""INSERT INTO wallet_withdrawal
                (user_id,wallet_id,amount,currency,bank_name,account_name,account_number,account_type,reference_number,transaction_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (user, account["id"], amount, account["currency"], bank, name, number, subtype, ref, identifier)).fetchone()
            db.execute("UPDATE transactions SET wallet_withdrawal_id=%s WHERE id=%s", (row["id"], identifier))
        elif kind == "deposit":
            method, narration = field(data, "method"), field(data, "narration")
            bank = uuid.UUID(field(data, "bankId"))
            if method not in ("bank_deposit", "bank_transfer") or not db.execute(
                    "SELECT id FROM sheltradeadmin_bankdetail WHERE id=%s AND is_active", (bank,)).fetchone():
                raise Problem("Select an available deposit account.")
            identifier = record(db, user, account, kind, amount, "Deposit via " + method, {"narration": narration})
            row = db.execute("""INSERT INTO wallet_deposit
                (user_id,wallet_id,amount,currency,deposit_method,bank_detail_id,narration,reference_number,transaction_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (user, account["id"], amount, account["currency"], method, bank, narration, ref, identifier)).fetchone()
            db.execute("UPDATE transactions SET wallet_deposit_id=%s WHERE id=%s", (row["id"], identifier))
        else:
            raise Problem("Unsupported wallet operation.")
    return {"transactionId": identifier, "message": "Request submitted."}


def admin(user):
    if str(user) not in os.getenv("ADMIN_USER_IDS", "").split(","):
        raise Problem("Administrator access required.", 403)


@endpoint("GET")
def review_queue(user, data):
    admin(user)
    with database() as db:
        rows = db.execute("SELECT * FROM transactions ORDER BY created_at DESC LIMIT 50").fetchall()
    for row in rows:
        row["amount"] = float(row["amount"])
    return {"data": rows}


@endpoint()
def review(user, data):
    admin(user)
    status = field(data, "new_status")
    if status == "approved":
        status = "completed"
    if status not in ("completed", "failed", "cancelled"):
        raise Problem("Unsupported status.")
    with database() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=%s FOR UPDATE", (uuid.UUID(field(data, "transaction_id")),)).fetchone()
        if not row:
            raise Problem("Transaction not found.", 404)
        if row["status"] == status:
            return {}
        if row["status"] != "pending":
            raise Problem("Transaction has already been reviewed.", 409)
        kind, meta = row["type"], row["metadata"] or {}
        if meta.get("providerReference"):
            raise Problem("Use the provider status check for this payment.", 409)
        delta = 0
        if status == "completed":
            if kind in ("deposit", "crypto_sell", "giftcard_sale"):
                delta = row["amount"]
            elif kind in ("withdrawal", "crypto_buy") and not meta.get("reserved"):
                delta = -row["amount"]
        elif meta.get("reserved"):
            delta = row["amount"]
        if delta and not db.execute("""UPDATE wallets SET balance=balance+%s WHERE id=%s
                                       AND balance+%s >= 0 RETURNING id""", (delta, row["wallet_id"], delta)).fetchone():
            raise Problem("Insufficient wallet balance.", 409)
        db.execute("UPDATE transactions SET status=%s WHERE id=%s", (status, row["id"]))
        detail_status = "failed" if status == "cancelled" else status
        if kind == "deposit":
            db.execute("UPDATE wallet_deposit SET status=%s WHERE transaction_id=%s", (detail_status, row["id"]))
        if kind == "withdrawal":
            db.execute("UPDATE wallet_withdrawal SET status=%s WHERE transaction_id=%s", (detail_status, row["id"]))
    return {"message": "Transaction updated."}


@endpoint(private=False)
def contact(user, data):
    name, email, subject, message = field(data, "name"), field(data, "email"), field(data, "subject"), field(data, "message", 8000)
    try:
        validate_email(email)
    except ValidationError:
        raise Problem("Enter a valid email address.")
    with database() as db:
        db.execute("INSERT INTO sheltrade_private.contacts (name,email,subject,message) VALUES (%s,%s,%s,%s)",
                   (name, email, subject, message))
    return {"message": "Message received."}
