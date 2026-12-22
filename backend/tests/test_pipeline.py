"""End-to-end ingestion against a real (temporary, encrypted) database, with
Gmail, the FX API and the LLM replaced by fakes."""

import base64
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import mock

from fastapi.testclient import TestClient
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.main import app
from app.models import (
    Budget, EmailMessage, MerchantCategory, OAuthCredential, Transaction,
)
from app.schemas import LLMResult
from app.security import crypto
from app.services import fx, gmail, llm
from app.services.timeutil import local_now, month_key, recent_months

RATES = {"MYR": Decimal(1), "USD": Decimal(4), "IDR": Decimal("0.00025")}
GRAB = "Grab <no-reply@grab.com>"
BCA = "PasporBCA@klikbca.com"
RIDE = "Hope you enjoyed your ride!\nTotal Paid\nRM {}"


def bca(merchant, amount):
    return (BCA, "Debit BCA [BERHASIL]",
            f"Nomor Kartu\n: XXXX 1234\nMerchant\n: {merchant}\nNilai Transaksi\n: {amount}")


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.client.__enter__()  # runs startup: tables + migrations
        cls.addClassCleanup(cls.client.__exit__, None, None, None)

    def setUp(self):
        with SessionLocal() as db:
            for model in (Transaction, EmailMessage, MerchantCategory, Budget, OAuthCredential):
                db.execute(delete(model))
            db.commit()
        self.inbox = {}
        gmail.quota.reset()
        gmail._listings.clear()
        account = self.account = mock.Mock(email_address="jane.doe@mail.com", sync_left=0, sync_months=0)
        for target, name, fake in (
            (gmail, "_open", lambda db: (None, account)),
            (gmail, "_list_ids", lambda service, q: list(self.inbox)),
            (gmail, "_read", lambda service, ids: {i: self.inbox[i] for i in ids}),
            (fx, "get_rate", lambda db, day, ccy: RATES.get(ccy)),
        ):
            patcher = mock.patch.object(target, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def mail(self, mid, sender, subject, body, when=None):
        when = when or datetime.now(timezone.utc)
        self.inbox[mid] = {
            "internalDate": str(int(when.timestamp() * 1000)),
            "payload": {
                "mimeType": "text/plain",
                "headers": [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}],
                "body": {"data": base64.urlsafe_b64encode(body.encode()).decode()},
            },
        }

    def sync(self):
        r = self.client.post("/api/gmail/sync?months=6")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def txns(self):
        return self.client.get("/api/transactions").json()

    def summary(self, **params):
        return self.client.get("/api/dashboard/summary", params=params).json()

    def test_receipt_and_card_alert_count_once_and_receipt_wins(self):
        self.mail("r", GRAB, "Your Grab E-Receipt", "TOTAL\nRp 100000\nPesanan Dari: Warung Contoh - Pusat")
        self.mail("a", *bca("Grab* A-XYZ123", "IDR 100000"))
        self.sync()
        rows = {t["source"]: t for t in self.txns()}
        self.assertEqual(rows["receipt"]["merchant"], "Warung Contoh")
        self.assertEqual(rows["receipt"]["category"], "Food & Dining")
        self.assertEqual(rows["bank_alert"]["duplicate_of_id"], rows["receipt"]["id"])
        self.assertFalse(any(t["needs_review"] for t in rows.values()))  # settled silently
        self.assertEqual(Decimal(self.summary()["spend_base"]), Decimal("25.00"))

    def test_two_identical_rides_pair_one_to_one(self):
        for i in "12":
            self.mail("r" + i, GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
            self.mail("a" + i, *bca("Grab* A-1", "MYR 9"))
        self.sync()
        linked = [t["duplicate_of_id"] for t in self.txns() if t["duplicate_of_id"]]
        self.assertEqual(len(set(linked)), 2)
        self.assertEqual(Decimal(self.summary()["spend_base"]), Decimal("18.00"))

    def test_unrelated_same_amount_is_not_a_duplicate(self):
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.mail("a", *bca("SOME BAKERY", "MYR 9"))
        self.sync()
        self.assertFalse(any(t["duplicate_of_id"] for t in self.txns()))

    def test_wallet_top_up_is_not_spending(self):
        self.mail("t", *bca("GRABPAY-EC", "MYR 20"))
        self.mail("s", GRAB, "Your GrabPay Wallet Statement for 1 Jun 2026", "Amount spent\nMYR 9.00")
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.sync()
        self.assertEqual(Decimal(self.summary()["spend_base"]), Decimal("9.00"))
        self.assertEqual(len(self.txns()), 2)

    def test_sync_is_idempotent(self):
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.assertEqual(self.sync()["created"], 1)
        again = self.sync()
        self.assertEqual((again["processed"], again["created"], len(self.txns())), (0, 0, 1))

    def test_large_backlog_runs_in_steps(self):
        for i in range(gmail.SYNC_STEP + 5):
            self.mail(f"r{i}", GRAB, "Your Grab E-Receipt", RIDE.format(f"{i + 1}.00"))
        self.assertEqual(self.sync()["remaining"], 5)
        self.assertEqual(self.sync()["remaining"], 0)
        self.assertEqual(len(self.txns()), gmail.SYNC_STEP + 5)

    def test_google_rate_limit_pauses_instead_of_failing(self):
        busy = HttpError(mock.Mock(status=403, reason="x"), b'{"reason": "rateLimitExceeded"}')
        self.mail("a", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.mail("b", GRAB, "Your Grab E-Receipt", RIDE.format("8.00"))
        good, self.inbox["b"] = self.inbox["b"], busy
        r = self.sync()
        self.assertEqual((r["processed"], r["failed"], r["remaining"], r["wait"]), (1, 0, 1, 30))
        self.assertEqual(self.account.sync_left, 1)
        self.inbox["b"] = good
        r = self.sync()  # too early: nothing is read, nothing is lost
        self.assertEqual((r["processed"], r["remaining"], r["wait"] > 0), (0, 1, True))
        gmail.quota.reset()
        self.assertEqual((self.sync()["remaining"], self.account.sync_left, len(self.txns())), (0, 0, 2))

        with mock.patch.object(gmail, "_list_ids", side_effect=busy):
            self.assertEqual(self.sync()["wait"], 30)
        with mock.patch.object(gmail, "_list_ids", side_effect=HttpError(mock.Mock(status=500, reason="x"), b"")):
            r = self.client.post("/api/gmail/sync")
        self.assertEqual((r.status_code, "Gmail" in r.json()["detail"]), (502, True))

    def test_quota_never_exceeds_the_minute_limit(self):
        clock, sent = [0.0], []
        q = gmail._Quota()
        with mock.patch.object(gmail.time, "monotonic", lambda: clock[0]):
            for _ in range(40):
                while wait := q.wait_for(1500):
                    clock[0] += wait
                sent.append(clock[0])
                clock[0] += 2
        for t in sent:
            self.assertLessEqual(1500 * sum(t - 60 < s <= t for s in sent), 6000)
        self.assertLess(sent[-1], 40 / 3 * 60 + 60)  # and no slower than it must be

    def test_promotions_read_earlier_are_dropped_but_not_older_mail(self):
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            for mid, days, status in (("promo", 5, "unmatched"), ("old", 300, "unmatched"), ("paid", 5, "parsed")):
                db.add(EmailMessage(gmail_message_id=mid, parse_status=status, parser_version=gmail.PARSER_VERSION,
                                    internal_date=now - timedelta(days=days)))
            db.add(Transaction(gmail_message_id="paid", merchant="Grab", amount=1, currency="MYR", category="Transport",
                               source="receipt", parser="x", txn_date=now))
            db.commit()
        self.assertEqual(self.sync()["for_ai"], 1)  # only "old", outside this sync's range
        with SessionLocal() as db:
            got = {e.gmail_message_id: e.parse_status for e in db.scalars(select(EmailMessage))}
        self.assertEqual(got, {"promo": "ignored", "old": "unmatched", "paid": "parsed"})

    def test_money_in_is_income_but_refunds_and_own_transfers_are_not(self):
        m2u, now = "m2u@maybank.com.my", local_now().replace(day=10, hour=12, minute=0, second=0, microsecond=0)
        def received(mid, amount, when):
            self.mail(mid, m2u, "You've received money in your Maybank account",
                      f"You have received RM {amount} in your account ***4321 on {when:%d %b %Y %H:%M}:16.", now)
        received("pay", "3000.00", now)
        received("wise", "240.00", now + timedelta(minutes=2))
        panda = "foodpanda <no-reply@mail.foodpanda.my>"
        self.mail("order", panda, "Thanks for your order!", "Shop:\nName: Burger Test\nOrder total\nRM 35.00", now)
        self.mail("cancel", panda, "Your order was canceled.", "Shop:\nName: Burger Test\nOrder total\nRM -35.00", now)
        self.mail("sent", "BCA <bca@bca.co.id>", "Internet Transaction Journal",
                  f"Status\n: Successful\nTransaction Date\n: {now - timedelta(hours=1):%d %b %Y %H:%M}:00\n"
                  "Beneficiary Name\n: WISE\nAmount\n: IDR 1,000,000.00", now)
        self.sync()
        s = self.summary(month=month_key(now))
        self.assertEqual((Decimal(s["income_base"]), Decimal(s["spend_base"]), s["by_category"]), (3000, 0, []))
        # Relabelling one incoming transfer must not relabel or teach the others.
        pay = next(t for t in self.txns() if t["amount"] == "3000.00")
        self.client.patch(f"/api/transactions/{pay['id']}", json={"category": "Transfers"})
        received("next", "500.00", now)
        self.sync()
        self.assertEqual(Decimal(self.summary(month=month_key(now))["income_base"]), 500)

    def test_short_sync_keeps_a_longer_unfinished_one(self):
        self.account.sync_left, self.account.sync_months = 500, 6
        self.client.post("/api/gmail/sync?months=1")
        self.assertEqual((self.account.sync_left, self.account.sync_months), (500, 6))

    def test_chart_window_stays_put_for_recent_months(self):
        now = month_key(local_now())
        months = recent_months(now, 8)
        trend = lambda m: [x["month"] for x in self.summary(month=m)["monthly_trend"]]
        self.assertEqual(trend(months[-2]), months[2:])
        self.assertEqual(trend(months[0]), recent_months(months[0], 6))

    def test_new_parser_version_repairs_old_mistakes_but_not_user_edits(self):
        self.mail("promo", "foodpanda <contact@info.foodpanda.my>", "20% off!", "Total RM1.75")
        self.mail("hippo", GRAB, "You've made a payment to Hippo", "Total\nRM9.00\nPayment to\nHippo")
        self.mail("mine", GRAB, "Your Grab E-Receipt", RIDE.format("5.00"))
        with SessionLocal() as db:  # what the first version left behind
            for mid in self.inbox:
                db.add(EmailMessage(gmail_message_id=mid, parse_status="parsed", parser_version=0))
                db.add(Transaction(gmail_message_id=mid, merchant="Grab", merchant_raw="Grab", amount=1,
                                   currency="MYR", category="Transport", source="receipt", parser="receipt:Grab",
                                   user_edited=mid == "mine", txn_date=datetime.now(timezone.utc)))
            db.commit()
        self.sync()
        self.assertEqual({(t["merchant"], t["amount"]) for t in self.txns()}, {("Hippo", "9.00"), ("Grab", "1.00")})

    def test_deleted_transaction_stays_deleted(self):
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.sync()
        self.client.delete(f"/api/transactions/{self.txns()[0]['id']}")
        with SessionLocal() as db:
            db.execute(select(EmailMessage)).scalar_one().parser_version = 0
            db.commit()
        self.sync()
        self.assertEqual(self.txns(), [])

    def test_deleting_the_receipt_frees_its_alert(self):
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"))
        self.mail("a", *bca("Grab* A-1", "MYR 9"))
        self.sync()
        receipt = next(t for t in self.txns() if t["source"] == "receipt")
        self.assertEqual(self.client.delete(f"/api/transactions/{receipt['id']}").status_code, 204)
        self.assertIsNone(self.txns()[0]["duplicate_of_id"])

    def test_corrections_are_learned(self):
        self.mail("1", "Kopi X <a@kopi.example>", "Your receipt", "Total RM 8.00")
        self.sync()
        first = self.txns()[0]
        self.client.patch(f"/api/transactions/{first['id']}", json={"category": "Groceries"})
        self.mail("2", "Kopi X <a@kopi.example>", "Your receipt", "Total RM 9.00")
        self.sync()
        self.assertEqual({t["category"] for t in self.txns()}, {"Groceries"})

    def test_late_night_purchase_belongs_to_the_local_month(self):
        # 17:30 UTC on 31 May is 01:30 on 1 June in Malaysia
        self.mail("r", GRAB, "Your Grab E-Receipt", RIDE.format("9.00"), datetime(2026, 5, 31, 17, 30, tzinfo=timezone.utc))
        self.sync()
        self.assertEqual(self.txns()[0]["date"][:10], "2026-06-01")
        self.assertEqual(Decimal(self.summary(month="2026-06")["spend_base"]), 9)
        self.assertEqual(Decimal(self.summary(month="2026-05")["spend_base"]), 0)

    def test_expired_google_sign_in_is_reported(self):
        mock.patch.stopall()
        with SessionLocal() as db, mock.patch.object(crypto, "encrypt", str.encode):
            db.add(OAuthCredential(provider="google", encrypted_token=b"x"))
            db.commit()
        info = '{"token":"t","refresh_token":"r","client_id":"c","client_secret":"s","expiry":"2020-01-01T00:00:00Z"}'
        with mock.patch.object(crypto, "decrypt", lambda _: info), \
                mock.patch("google.oauth2.credentials.Credentials.refresh", side_effect=RefreshError("invalid_grant")):
            r = self.client.post("/api/gmail/sync")
        self.assertEqual(r.status_code, 409)
        self.assertIn("Reconnect", r.json()["detail"])
        self.assertTrue(self.client.get("/api/auth/status").json()["needs_reconnect"])

    def test_llm_sees_only_redacted_text_and_cannot_invent_amounts(self):
        self.mail("ok", "Clinic <a@clinic.example>", "Jane, about your visit", "Hi Jane Doe,\nCharged RM 80.00")
        self.mail("bad", "Clinic <a@clinic.example>", "Another note", "Hi Jane Doe,\nCharged RM 70.00")
        self.assertEqual(self.sync()["for_ai"], 2)
        sent = []

        def fake(text):
            sent.append(text)
            amount = "80" if "80.00" in text else "7000"
            return True, LLMResult(is_transaction=True, merchant="Test Clinic", amount=amount, category="Health", confidence=.9)

        with mock.patch.object(llm, "is_configured", lambda: True), mock.patch.object(llm, "extract", fake):
            r = self.client.post("/api/gmail/parse-llm").json()
        self.assertEqual((r["created"], r["skipped"], r["remaining"]), (1, 1, 0))
        self.assertNotIn("jane", " ".join(sent).lower())
        self.assertEqual([(t["merchant"], t["category"], t["from_ai"]) for t in self.txns()], [("Test Clinic", "Health", True)])

    def test_recurring_budgets_and_anomalies(self):
        now = local_now()
        def add(merchant, amount, days, category="Entertainment"):
            r = self.client.post("/api/transactions", json={
                "merchant": merchant, "amount": amount, "category": category,
                "date": (now - timedelta(days=days)).isoformat()})
            self.assertEqual(r.status_code, 201, r.text)
        for d in (60, 30, 0):
            add("Netflix", "55.00", d)
        for d in (200, 170, 140):
            add("Cancelled", "10.00", d)
        for d in (9, 7, 5, 3):
            add("Cafe", "10.00", d, "Food & Dining")
        add("Cafe", "95.00", 0, "Food & Dining")
        self.client.put("/api/budgets/Entertainment", json={"limit": 50})
        subs = self.client.get("/api/recurring").json()
        self.assertEqual([(s["merchant"], s["period"]) for s in subs["subscriptions"]], [("Netflix", "monthly")])
        self.assertEqual(self.client.get("/api/budgets").json()[0]["status"], "over")
        self.assertEqual([(a["type"], a["merchant"]) for a in self.client.get("/api/anomalies").json()], [("large_amount", "Cafe")])

    def test_input_validation(self):
        good = {"merchant": "X", "amount": "1.00"}
        for bad in ({"amount": "-1"}, {"currency": "12$"}, {"category": "Nope"}, {"merchant": ""}):
            self.assertEqual(self.client.post("/api/transactions", json=good | bad).status_code, 422, bad)
        self.assertEqual(self.client.get("/api/dashboard/summary?month=2026-13").status_code, 422)

    def test_csv_export_neutralizes_formulas(self):
        self.client.post("/api/transactions", json={"merchant": "=HYPERLINK(1)", "amount": "1.00"})
        self.assertIn("'=HYPERLINK(1)", self.client.get("/api/export/transactions.csv").text)
        self.assertEqual(self.client.get("/api/export/summary.pdf").content[:4], b"%PDF")


if __name__ == "__main__":
    unittest.main()
