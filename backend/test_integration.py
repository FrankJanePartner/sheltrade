"""Run against an empty disposable Postgres database named sheltrade_test only."""
import json
import os
from pathlib import Path
from decimal import Decimal
import unittest
from unittest.mock import patch
import uuid

import django
import psycopg
from django.test import Client

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "api.settings")
django.setup()
from api.common import database


@unittest.skipUnless(os.getenv("SHELTRADE_TEST_DATABASE_URL"), "Set SHELTRADE_TEST_DATABASE_URL")
class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {"DATABASE_URL": os.environ["SHELTRADE_TEST_DATABASE_URL"],
                             "VTPASS_API_KEY": "test", "VTPASS_SECRET_KEY": "test", "CRYPTO_RECEIVE_BTC": "test-address", "CRYPTO_NETWORK_BTC":"Bitcoin"})
        cls.env.start()
        cls.addClassCleanup(cls.env.stop)
        with database() as db:
            if not (db.info.dbname == "sheltrade_test" or db.info.dbname.startswith("sheltrade_test_")) or db.execute("SELECT to_regclass('public.wallets') AS t").fetchone()["t"]:
                raise RuntimeError("Use an empty sheltrade_test database.")
            for role in ("anon", "authenticated"):
                if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                    db.execute("CREATE ROLE " + role)
            db.execute("""CREATE SCHEMA auth;
                          CREATE TABLE auth.users (id uuid PRIMARY KEY,email text,raw_user_meta_data jsonb);
                          CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS 'SELECT NULL::uuid';
                          CREATE PUBLICATION supabase_realtime""")
            for migration in sorted((Path(__file__).resolve().parents[1] / "frontend/supabase/migrations").glob("*.sql")):
                db.execute(migration.read_text(encoding="utf-8-sig"))
        cls.client = Client(HTTP_HOST="localhost")

    def setUp(self):
        self.user = uuid.uuid4()
        with database() as db:
            db.execute("INSERT INTO auth.users VALUES (%s,%s,'{}')", (self.user, str(self.user)+"@example.test"))
            db.execute("UPDATE wallets SET balance=100 WHERE user_id=%s", (self.user,))
        self.auth = patch("api.common.identity", return_value=self.user)
        self.auth.start()
        self.addCleanup(self.auth.stop)

    def post(self, path, body, status=200, key=None):
        response = self.client.post("/api/"+path, json.dumps(body), content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY=str(key or uuid.uuid4()))
        self.assertEqual(response.status_code, status, response.content)
        return response.json()

    def balance(self):
        with database() as db:
            return db.execute("SELECT balance FROM wallets WHERE user_id=%s", (self.user,)).fetchone()["balance"]

    @patch("api.providers.prices", return_value={"BTC": 50000})
    def test_trade_reservation_and_review(self, prices):
        self.assertEqual(self.client.get("/api/crypto/quotes?coins=BTC").json()["data"]["BTC"], 50000)
        order = {"amount": 20, "walletAddress": "buyer-address", "tradeType": "buy", "cryptoType": "BTC"}
        key = uuid.uuid4()
        first = self.post("crypto/trades", order, key=key)
        self.assertEqual(first, self.post("crypto/trades", order, key=key))
        self.assertEqual(self.balance(), 80)
        review = {"new_status": "failed", "transaction_id": first["transactionId"]}
        self.post("admin/review", review, 403)
        with patch.dict(os.environ, {"ADMIN_USER_IDS": str(self.user)}):
            self.post("admin/review", review)
            self.post("admin/review", review)
            self.assertEqual(self.balance(), 100)
            sell = self.post("crypto/trades", {"amount": ".001","tradeType":"sell","cryptoType":"BTC","walletAddress":"test-address","network":"Bitcoin"})
            self.post("admin/review", {"new_status":"approved", "transaction_id":sell["transactionId"]})
            self.assertEqual(self.balance(), 150)
        self.post("crypto/trades", {**order, "amount": 151}, 409)

    @patch("api.providers.exchange", return_value={"USD":1, "NGN":1000})
    @patch("api.providers.vtpass")
    def test_vtpass_timeout_retry_requery(self, vt, exchange):
        import requests
        vt.side_effect = requests.Timeout()
        order = {"action":"buy-airtime", "serviceID":"mtn", "phone":"08012345678","amount":1000,"orderId":str(uuid.uuid4())}
        self.assertEqual(self.post("services", order)["status"], "pending")
        self.assertEqual(self.balance(), 99)
        self.assertEqual(self.post("services", order)["status"], "pending")
        vt.assert_called_once()
        vt.side_effect = None
        vt.return_value = {"content":{"transactions":{"status":"reversed"}}}
        self.post("services", {"action":"query-transaction","request_id":order["orderId"]})
        self.assertEqual(self.balance(), 100)

    @patch("api.providers.exchange", return_value={"USD":1, "NGN":1000})
    @patch("api.providers.vtpass")
    def test_data_electricity_and_cable(self, vt, rates):
        plans = {"content":{"varations":[{"variation_code":"plan-1","variation_amount":"1000"}]}}
        delivered = {"code":"000","content":{"transactions":{"status":"delivered"}}}
        for service,action in [("mtn-data","buy-data"),("dstv","pay"),("ikeja-electric","pay")]:
            order = {"serviceID":service,"action":action,"phone":"08012345678","billersCode":"123456",
                     "amount":1000,"variation_code":"prepaid" if service=="ikeja-electric" else "plan-1","orderId":str(uuid.uuid4())}
            vt.side_effect = [delivered] if service=="ikeja-electric" else [plans,delivered]
            self.assertEqual(self.post("services",order)["status"],"completed")
        self.assertEqual(self.balance(), Decimal("97.15"))

    def test_cards(self):
        with database() as db:
            card = db.execute("""INSERT INTO giftcards(brand,denomination,category,stock_quantity)
                                 VALUES ('Demo',10,'test',1) RETURNING id""").fetchone()["id"]
            db.execute("INSERT INTO sheltrade_private.card_inventory(giftcard_id,code) VALUES (%s,'CARD-FIXTURE')", (card,))
        order = {"giftcardId":str(card),"quantity":1}
        self.assertEqual(self.client.get("/api/cards/catalog").json()["data"][0]["stock_quantity"], 1)
        result = self.post("cards/purchase",order)
        self.assertEqual(result["codes"],["CARD-FIXTURE"])
        self.post("cards/purchase",order,409)
        self.assertEqual(self.balance(),90)
        with patch("api.common.identity",return_value=uuid.uuid4()):
            self.post("cards/inspect",{"code":"CARD-FIXTURE"},404)
        self.assertTrue(self.post("cards/inspect",{"code":"CARD-FIXTURE"})["data"]["isValid"])
        self.post("cards/inspect",{"code":"CARD-FIXTURE","redeem":True})
        self.post("cards/inspect",{"code":"CARD-FIXTURE","redeem":True},409)
        self.post("cards/sell",{"brand":"Test","amount":100,"code":"seller-code","pin":"1234"})

    def test_wallet_and_contact(self):
        with database() as db:
            db.execute("""INSERT INTO sheltradeadmin_bankdetail(bank_name,account_name,account_number)
                          VALUES ('Demo','Demo','123')""")
        banks = self.client.get("/api/wallet/banks").json()["data"]
        deposit = self.post("wallet/requests",{"type":"deposit","amount":15,"method":"bank_transfer","narration":"sample","bankId":banks[0]["id"]})
        with patch.dict(os.environ,{"ADMIN_USER_IDS":str(self.user)}):
            self.post("admin/review",{"transaction_id":deposit["transactionId"],"new_status":"completed"})
        self.assertEqual(self.balance(),115)
        self.post("wallet/requests",{"type":"withdrawal","amount":20,"bank_name":"Demo","account_name":"Demo","account_number":"123","account_type":"savings"})
        self.assertEqual(self.balance(),95)
        self.post("contact",{"name":"Demo","email":"test@example.org","subject":"test","message":"hello"})

    def test_auth_and_health(self):
        self.auth.stop()
        self.assertEqual(self.client.get("/api/health").status_code,200)
        self.assertEqual(self.client.get("/api/crypto/quotes").status_code,401)
        self.assertEqual(self.client.get("/api/crypto/trades").status_code,405)


if __name__ == "__main__":
    unittest.main()
