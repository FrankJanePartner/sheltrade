import os
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP

import requests

from . import providers
from .common import Problem, config, database, endpoint, field, money, positive
from .ledger import converted, debit, record, wallet


@endpoint("GET", private=False)
def health(user, data):
    return {"status": "ok"}


@endpoint("GET")
def quotes(user, data):
    symbols = data.get("coins", "BTC,ETH,USDT,BNB").upper().split(",")
    return {"data": providers.prices(symbols, data.get("currency", "usd").lower()),
            "addresses": {s: os.getenv("CRYPTO_RECEIVE_" + s, "") for s in symbols},
            "networks": {s: os.getenv("CRYPTO_NETWORK_" + s, "") for s in symbols}}


@endpoint("GET", private=False)
def exchange_rates(user, data):
    return {"rates": providers.exchange()}


@endpoint(once=True)
def crypto_trade(user, data):
    symbol, side = field(data, "cryptoType").upper(), field(data, "tradeType")
    if side not in ("buy", "sell"):
        raise Problem("Unsupported trade type.")
    rate = Decimal(str(providers.prices([symbol], "usd")[symbol]))
    if side == "buy":
        address = field(data, "walletAddress")
        usd = money(data["amount"])
        quantity = usd / rate
    else:
        address = config("CRYPTO_RECEIVE_" + symbol)
        network = config("CRYPTO_NETWORK_" + symbol)
        if data.get("walletAddress") != address or data.get("network") != network:
            raise Problem("Receiving details changed. Refresh your quote.", 409)
        quantity = positive(data["amount"])
        usd = rate * quantity
    with database() as db:
        account = wallet(db, user)
        amount = converted(usd, "USD", account["currency"])
        if side == "buy":
            debit(db, account, amount)
        identifier = record(db, user, account, "crypto_" + side, amount, f"{side.title()} {symbol}",
                            {"cryptoType": symbol, "cryptoAmount": str(quantity), "rateUSD": str(rate),
                             "walletAddress": address, "network": network if side == "sell" else None, "reserved": side == "buy"})
    return {"transactionId": identifier, "rate": float(rate), "message": "Trade submitted for confirmation."}


AIRTIME = {"mtn", "airtel", "glo", "etisalat"}
DATA = {s + "-data" for s in AIRTIME}
CABLE = {"dstv", "gotv", "startimes", "showmax"}
POWER = {"ikeja-electric", "eko-electric", "abuja-electric", "ibadan-electric", "phed", "jos-electric",
         "kaduna-electric", "kano-electric", "enugu-electric", "benin-electric"}


def settle(user, identifier, result):
    # Ambiguous/network responses retain the reservation until requery confirms a terminal state.
    details = (result.get("content") or {})
    transaction = details.get("transactions", {}) if isinstance(details, dict) else {}
    status = str(transaction.get("status", "")).lower() if isinstance(transaction, dict) else ""
    if status == "delivered" and result.get("code") == "000":
        final = "completed"
    elif status in ("failed", "reversed"):
        final = "failed"
    else:
        final = "pending"
    with database() as db:
        row = db.execute("SELECT * FROM transactions WHERE id=%s AND user_id=%s FOR UPDATE", (identifier, user)).fetchone()
        if row["status"] == "pending" and final != "pending":
            db.execute("UPDATE transactions SET status=%s WHERE id=%s", (final, identifier))
            credit = row["amount"] if final == "failed" else Decimal(row["metadata"].get("cashback", "0"))
            if credit:
                db.execute("UPDATE wallets SET balance=balance+%s WHERE id=%s", (credit, row["wallet_id"]))
        else:
            final = row["status"]
    return payment_result(identifier, final)


def payment_result(identifier, status):
    return {"transactionId": identifier, "success": status != "failed", "status": status,
            "message": {"completed": "Payment completed.", "pending": "Payment pending provider confirmation.",
                        "failed": "Payment failed. Wallet reservation released."}[status]}


@endpoint()
def service(user, data):
    action = field(data, "action")
    if action == "query-transaction":
        identifier = uuid.UUID(field(data, "request_id"))
        with database() as db:
            row = db.execute("""SELECT metadata,status FROM transactions WHERE user_id=%s AND id=%s
                                AND type IN ('bill_payment','mobile_topup')""", (user, identifier)).fetchone()
        if not row or not row["metadata"].get("providerReference"):
            raise Problem("Payment not found.", 404)
        if row["status"] != "pending":
            return payment_result(identifier, row["status"])
        return settle(user, identifier, providers.vtpass("requery", {"request_id": row["metadata"]["providerReference"]}))
    service_id = field(data, "serviceID")
    if service_id not in AIRTIME | DATA | CABLE | POWER:
        raise Problem("Unknown provider.")
    if action in ("get-services", "get-variations"):
        return {"data": providers.vtpass("service-variations", {"serviceID": service_id}, read=True)}
    if action in ("verify-meter", "verify-smartcard"):
        payload = {"serviceID": service_id, "billersCode": field(data, "billersCode")}
        if service_id in POWER:
            payload["type"] = field(data, "type")
        return {"data": providers.vtpass("merchant-verify", payload)}
    allowed = {"buy-airtime": AIRTIME, "buy-data": DATA, "pay": CABLE | POWER}
    if service_id not in allowed.get(action, set()):
        raise Problem("Invalid payment service.")
    identifier = uuid.UUID(field(data, "orderId"))
    # A retry uses the committed reservation and never issues a second provider payment.
    with database() as db:
        account = wallet(db, user)
        prior = db.execute("SELECT status,type,metadata FROM transactions WHERE id=%s AND user_id=%s", (identifier, user)).fetchone()
        if prior:
            if prior["metadata"].get("serviceID") != service_id:
                raise Problem("Payment reference already used.", 409)
            return payment_result(identifier, prior["status"])
        price = money(data["amount"])
        phone = field(data, "phone", 15)
        if not re.fullmatch(r"[0-9]{10,13}", phone):
            raise Problem("Invalid phone number.")
        ref = providers.reference()
        payload = {"request_id": ref, "serviceID": service_id, "phone": phone, "amount": str(price)}
        if service_id not in AIRTIME:
            payload["billersCode"] = phone if service_id in DATA else field(data, "billersCode")
            payload["variation_code"] = field(data, "variation_code")
        if service_id in DATA | CABLE:
            plans = providers.vtpass("service-variations", {"serviceID": service_id}, read=True)
            plan = next((p for p in plans["content"]["varations"] if p["variation_code"] == payload["variation_code"]), None)
            if not plan or money(plan["variation_amount"]) != price:
                raise Problem("Plan price changed. Refresh the available plans.", 409)
        if service_id in CABLE:
            payload["subscription_type"] = "change"
        if service_id in POWER and payload["variation_code"] not in ("prepaid", "postpaid"):
            raise Problem("Invalid meter type.")
        config("VTPASS_API_KEY")
        config("VTPASS_SECRET_KEY")
        charge = converted(price, "NGN", account["currency"])
        percent = Decimal(os.getenv("VTPASS_CASHBACK_PERCENT", "5"))
        if not percent.is_finite() or not 0 <= percent <= 100:
            raise Problem("Invalid cashback configuration.", 503)
        cashback = (charge * percent / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        debit(db, account, charge)
        record(db, user, account, "bill_payment" if action == "pay" else "mobile_topup", charge, service_id,
               {"providerReference": ref, "serviceID": service_id, "amountNGN": str(price), "cashback": str(cashback)}, identifier=identifier)
    try:
        result = providers.vtpass("pay", payload)
    except (requests.RequestException, ValueError):
        return payment_result(identifier, "pending")
    return settle(user, identifier, result)
