import uuid
from datetime import datetime, timezone
from decimal import Decimal

from .common import Problem, database, endpoint, field, money
from .ledger import converted, debit, record, wallet


@endpoint(once=True)
def purchase(user, data):
    quantity = data["quantity"]
    if type(quantity) is not int or not 1 <= quantity <= 100:
        raise Problem("Invalid quantity.")
    with database() as db:
        account = wallet(db, user)
        card = db.execute("SELECT * FROM giftcards WHERE id=%s AND is_active FOR UPDATE",
                          (uuid.UUID(field(data, "giftcardId")),)).fetchone()
        if not card or card["stock_quantity"] < quantity:
            raise Problem("Insufficient gift card stock.", 409)
        items = db.execute("""SELECT id,code FROM sheltrade_private.card_inventory WHERE giftcard_id=%s AND issued=false
                              ORDER BY id LIMIT %s FOR UPDATE""", (card["id"], quantity)).fetchall()
        if len(items) != quantity:
            raise Problem("Verified gift cards are currently unavailable.", 409)
        price = card["denomination"] * quantity * (1 - (card["discount_percentage"] or Decimal(0)) / 100)
        amount = converted(price, card["currency"], account["currency"])
        debit(db, account, amount)
        identifier = record(db, user, account, "giftcard_purchase", amount, "Purchase of " + card["brand"],
                            {"giftcard_id": str(card["id"]), "quantity": quantity}, "completed")
        for item in items:
            db.execute("""INSERT INTO user_giftcards (user_id,giftcard_id,transaction_id,code)
                          VALUES (%s,%s,%s,%s)""", (user, card["id"], identifier, item["code"]))
            db.execute("UPDATE sheltrade_private.card_inventory SET issued=true WHERE id=%s", (item["id"],))
        db.execute("UPDATE giftcards SET stock_quantity=stock_quantity-%s WHERE id=%s", (quantity, card["id"]))
    return {"transactionId": identifier, "codes": [i["code"] for i in items], "message": "Purchase completed."}


@endpoint(once=True)
def sell(user, data):
    brand, code = field(data, "brand"), field(data, "code")
    pin = data.get("pin") or ""
    if not isinstance(pin, str) or len(pin) > 128:
        raise Problem("Invalid PIN.")
    face = money(data["amount"])
    with database() as db:
        account = wallet(db, user)
        amount = converted(face * Decimal(".85"), "USD", account["currency"])
        identifier = record(db, user, account, "giftcard_sale", amount, "Sale of " + brand,
                            {"brand": brand, "faceValueUSD": str(face)})
        saved = db.execute("""INSERT INTO sheltrade_private.card_submissions (transaction_id,brand,code,pin)
                              VALUES (%s,%s,%s,%s) ON CONFLICT (brand,code) DO NOTHING RETURNING transaction_id""",
                           (identifier, brand, code, pin)).fetchone()
        if not saved:
            raise Problem("Card already submitted.", 409)
    return {"transactionId": identifier, "message": "Submitted for verification."}


@endpoint()
def inspect_card(user, data):
    with database() as db:
        row = db.execute("""SELECT u.id,u.status,u.expires_at,g.brand,g.denomination,g.currency
                            FROM user_giftcards u JOIN giftcards g ON g.id=u.giftcard_id
                            WHERE u.user_id=%s AND u.code=%s FOR UPDATE OF u""", (user, field(data, "code"))).fetchone()
        if not row:
            raise Problem("Card not found.", 404)
        status = row["status"]
        if row["expires_at"] and row["expires_at"] <= datetime.now(timezone.utc):
            status = "expired"
        if data.get("redeem"):
            if status != "active":
                raise Problem("Card is " + status, 409)
            db.execute("UPDATE user_giftcards SET status='used',used_at=now() WHERE id=%s", (row["id"],))
            return {"amount": float(row["denomination"]), "message": "Card marked as redeemed."}
        return {"data": {"brand": row["brand"], "currency": row["currency"], "denomination": float(row["denomination"]),
                         "expiresAt": row["expires_at"], "status": status, "isValid": status == "active"},
                "message": "Card is " + status}


@endpoint("GET")
def catalog(user, data):
    with database() as db:
        rows = db.execute("""SELECT g.*, least(g.stock_quantity, i.available) AS available
                             FROM giftcards g JOIN (
                               SELECT giftcard_id,count(*) available FROM sheltrade_private.card_inventory
                               WHERE NOT issued GROUP BY giftcard_id
                             ) i ON i.giftcard_id=g.id
                             WHERE g.is_active AND g.stock_quantity>0 ORDER BY g.brand""").fetchall()
    for row in rows:
        row["stock_quantity"] = row.pop("available")
        row["denomination"] = float(row["denomination"])
        row["discount_percentage"] = float(row["discount_percentage"] or 0)
    return {"data": rows}
