"""Parser tests. Layouts are copied from real emails; every name, code, address
and most amounts are made up.   Run: python -m unittest discover -s tests"""

import base64
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from app.services.parsing.bank_rules import IGNORE, ParsedTransaction, parse_transaction_email
from app.services.parsing.email_body import extract_plain_text
from app.services.parsing.merchant import normalize_merchant
from app.services.parsing.money import parse_number
from app.services.parsing.redact import account_name_variants, redact

NOW = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
GRAB = "Grab <no-reply@grab.com>"
PLAY = "Google Play <googleplay-noreply@google.com>"
STEAM = "Steam Support <noreply@steampowered.com>"
BCA = "PasporBCA@klikbca.com"
M2U = "m2u@maybank.com.my"


def parse(sender, subject, body="", when=NOW):
    return parse_transaction_email(sender, subject, body, when)


class Templates(unittest.TestCase):
    def check(self, got, amount, currency, merchant, category=None, direction="debit", **extra):
        self.assertIsInstance(got, ParsedTransaction)
        self.assertEqual((got.amount, got.currency), (Decimal(amount), currency))
        self.assertEqual(normalize_merchant(got.merchant_raw), merchant)
        self.assertEqual((got.category, got.direction), (category, direction))
        for key, value in extra.items():
            self.assertEqual(getattr(got, key), value, key)

    def test_grab_ride(self):
        body = ("Hope you enjoyed your ride!\nPicked up on 21 December 2026\nTotal Paid\nRM 15.00\n"
                "Breakdown\nFare\n16.00\nPlatform Fee\n1.00\nTotal Paid\n15.00")
        self.check(parse(GRAB, "Your Grab E-Receipt", body), "15.00", "MYR", "Grab", "Transport",
                   txn_date=datetime(2026, 12, 21, tzinfo=timezone.utc))

    def test_grabfood_names_the_restaurant(self):
        body = ("Hope you enjoyed your food!\nTOTAL\nRM 38.80\nDATE | TIME\nPick-up time: 18 Dec 26 20:42 +0800\n"
                "Vehicle type: GrabFood\nOrder location: Burger Test - Bukit Contoh\nSubtotal\nRM 51.00")
        self.check(parse(GRAB, "Your Grab E-Receipt", body), "38.80", "MYR", "Burger Test", "Food & Dining",
                   txn_date=datetime(2026, 12, 18, 20, 42, tzinfo=timezone.utc))

    def test_grabfood_indonesian_whole_rupiah(self):
        body = ("Selamat menikmati makanan Anda!\nTOTAL\nRp 83717\nTANGGAL | WAKTU\n21 Dec 26 06:56 +0700\n"
                "Jenis Kendaraan: GrabFood\nPesanan Dari: Bakmi Contoh Noodle Bar - Pusat Jl. Contoh No.1")
        self.check(parse(GRAB, "Your Grab E-Receipt", body), "83717", "IDR", "Bakmi Contoh Noodle Bar", "Food & Dining")

    def test_grab_dine_in(self):
        body = "Hope you had a great meal!\nTOTAL\nMYR 44.79\nRestaurant: Test Fried Chicken - Outlet"
        self.check(parse(GRAB, "Your Grab E-Receipt", body), "44.79", "MYR", "Test Fried Chicken", "Food & Dining")

    def test_grabpay_payment_names_the_payee(self):
        body = "Order amount\nRM9.00\nOffer applied\n-RM0.00\nTotal\nRM9.00\nPayment to\nHippo\nPayment method"
        self.check(parse(GRAB, "You've made a payment to Hippo \U0001f389", body), "9.00", "MYR", "Hippo")

    def test_grabpay_statement_only_repeats_receipts(self):
        body = "Wallet balance\nMYR 6.70\nAmount spent\nMYR 19.00\nTop Up Mastercard 1234\n+20.00"
        self.assertEqual(parse(GRAB, "Your GrabPay Wallet Statement for 22 Jun 2026", body), IGNORE)

    def test_google_play(self):
        body = ("Your trial of YouTube has ended. Your subscription continues at RM 60.00/month.\n"
                "Order date: 14 Dec 2026 00:49:33 GMT+8\nItem\nPrice\nChannel membership (YouTube)\nRM 60.00/month\n"
                "Total: RM 60.00/month\n(Includes VAT of RM 4.44)\nMastercard-1234")
        got = parse(PLAY, "Your Google Play Order Receipt from 14 Dec 2026", body,
                    datetime(2026, 12, 14, 0, 49, tzinfo=timezone.utc))
        self.check(got, "60.00", "MYR", "YouTube", card_last4="1234",
                   txn_date=datetime(2026, 12, 14, 0, 49, tzinfo=timezone.utc))

    def test_google_play_game_purchase_uses_the_app_name(self):
        body = ("You've made a purchase from Some Studio Limited on Google Play.\nItem Price\n"
                "250 Diamonds (Mobile Legends: Bang Bang) RM 24.61\nTotal: RM 24.61")
        self.check(parse(PLAY, "Your Google Play Order Receipt from 21 Dec 2026", body),
                   "24.61", "MYR", "Mobile Legends: Bang Bang")

    def test_google_play_free_trial_is_not_a_purchase(self):
        body = "You will be charged (currently RM 60.00/month).\nItem Price\nThing (App) RM 0.00\nTotal: RM 0.00"
        self.assertEqual(parse(PLAY, "Your Google Play Order Receipt from 21 Dec 2026", body), IGNORE)
        self.assertEqual(parse(PLAY, "Payment declined for Chess subscription", "RM 30.00"), IGNORE)

    BCA_BODY = ("Yth. Bapak/Ibu JANE DOE,\nKartu Debit BCA :\nNomor Kartu\n: XXXX XXXX XXXX 1234\nMerchant\n: {}\n"
                "Transaksi\n: DEBIT ONLINE\nWaktu\n: 21-12-2026 02:27:34 WIB\nNilai Transaksi\n: {}")

    def test_bca_debit(self):
        got = parse(BCA, "Informasi Transaksi Online - Debit BCA [BERHASIL]",
                    self.BCA_BODY.format("GOOGLE*INSTAGRAM", "IDR 151,000.00"))
        self.check(got, "151000", "IDR", "Instagram", card_last4="1234", source="bank_alert",
                   txn_date=datetime(2026, 12, 21, 2, 27, tzinfo=timezone.utc))

    def test_bca_wallet_top_up_is_a_transfer(self):
        got = parse(BCA, "Informasi Transaksi Online - Debit BCA [BERHASIL]", self.BCA_BODY.format("GRABPAY-EC", "MYR 20"))
        self.check(got, "20", "MYR", "GrabPay top-up", "Transfers", source="bank_alert")

    def test_bca_failed_and_newsletters(self):
        body = self.BCA_BODY.format("SHOP", "MYR 20")
        self.assertEqual(parse(BCA, "Informasi Transaksi Online - Debit BCA [TIDAK BERHASIL]", body), IGNORE)
        self.assertEqual(parse("informasi@klikbca.com", "Diskon hingga 50%", "Rp 50.000"), IGNORE)

    MYBCA = ("Hello JANE DOE,\nYou just made a transaction through myBCA.\nStatus\n:\n{}\n"
             "Transaction Date\n:\n21 Dec 2026 08:43:28\n{}\nReference No.\n:\n2026122100001")

    def mybca(self, details, status="Successful"):
        return parse("BCA <bca@bca.co.id>", "Internet Transaction Journal", self.MYBCA.format(status, details))

    def test_mybca_qris_and_bills(self):
        qris = ("Transaction Type\n:\nQRIS Payment\nPayment to\n:\nPT CONTOH SEJAHTERA Tbk\nAcquirer\n:\nGOPAY\n"
                "Source of Fund\n:\nTAHAPAN - 1234****56\nTotal Payment\n:\nIDR 45,000.00")
        self.check(self.mybca(qris), "45000", "IDR", "Contoh Sejahtera", source="bank_alert", confidence=0.95,
                   txn_date=datetime(2026, 12, 21, 8, 43, tzinfo=timezone.utc))
        self.assertEqual(self.mybca(qris, "Failed"), IGNORE)
        va = "Name\n:\nJane\nCompany/Product Name\n:\n{}\nBill Total\n:\nIDR 90,000.00\nTotal Payment\n:\nIDR 90,000.00"
        self.check(self.mybca(va.format("CONTOH PT / TOKOPEDIA")), "90000", "IDR", "Tokopedia")
        self.check(self.mybca(va.format("DOMPET PT / GOPAY")), "90000", "IDR", "GoPay top-up", "Transfers", confidence=0.5)

    def test_mybca_transfers(self):
        body = ("Transfer Type\n:\nTransfer to BANK CONTOH\nBeneficiary Account\nBeneficiary Name\n:\n{}\n"
                "Beneficiary Bank\n:\nBANK CONTOH\nAmount\n:\nIDR 40,000.00\nFee\n:\nIDR 2,500.00")
        self.check(self.mybca(body.format("BUDI CONTOH")), "40000", "IDR", "Budi Contoh", confidence=0.5)
        self.check(self.mybca(body.format("BXXXXXXXXXXH")), "40000", "IDR", "Transfer to BANK CONTOH", confidence=0.5)
        for own in ("JANE DOE", "WISE"):
            self.assertEqual(self.mybca(body.format(own)).category, "Transfers")
        self.assertEqual(parse("Wise <noreply@wise.com>", "Transfer sent (#1)", "215.00 MYR is now in your account."), IGNORE)

    def test_bill_with_currency_in_the_label(self):
        got = parse("myTNB <x@tnb.com.my>", "Your Payment Was Successful",
                    "TRANSACTION DATE 20-Dec-2026 07:07:01 PM\nAMOUNT (RM)\n120.50\nTOTAL AMOUNT (RM)\n120.50")
        self.check(got, "120.50", "MYR", "TNB")

    def test_foodpanda_counts_the_receipt_once_and_refunds_cancellations(self):
        panda = "foodpanda <no-reply@mail.foodpanda.my>"
        body = "Order Receipt\nShop:\nName: Burger Test (Contoh Place)\nSubtotal\nRM {0}48.00\nVoucher\nRM -2.00\nOrder total\nRM {0}35.00"
        self.check(parse(panda, "Thanks for your order!", body.format("")), "35", "MYR", "Burger Test", "Food & Dining")
        self.check(parse(panda, "Your order was canceled.", body.format("-")), "35", "MYR", "Burger Test",
                   "Food & Dining", "credit")
        self.assertEqual(parse(panda, "Your order has been placed.", "Your order from Burger Test\nTotal RM 35.00"), IGNORE)

    def test_preply_renewal_only(self):
        preply = "Preply <noreply@trans.preply.com>"
        self.check(parse(preply, "Jane, your subscription has been renewed \U0001f389",
                         "Monthly lessons:\n4\nPrice per month:\n120.50 MYR\nSubscription renewal date:\n18"),
                   "120.50", "MYR", "Preply", "Education")
        self.assertEqual(parse(preply, "New message from X", "Total RM 5.00"), IGNORE)

    def test_order_received(self):
        self.check(parse("Tea Shop <a@tea.example>", "Your Tea Shop order has been received!",
                         "Subtotal: RM44.50\nShipping: RM10.00\nTotal: RM54.50"), "54.50", "MYR", "Tea Shop")

    def test_maybank(self):
        got = parse(M2U, "You've received money in your Maybank account",
                    "You have received RM 3,500.00 in your account ***4321 on 21 Dec 2026 15:54:16.")
        self.check(got, "3500", "MYR", "Incoming transfer", "Income", "credit", card_last4="4321")
        got = parse(M2U, "Maybank2u: You have paid a DuitNow Online Banking/Wallet",
                    "You have successfully paid RM 139.00 to TT dotcom Sdn Bhd (TFSB) Maybank / Maybank Islamic "
                    "account ending ***6543 for REF1.4.\nREF: 21 Dec 2026 23:45:49")
        self.check(got, "139.00", "MYR", "TIME Internet", source="bank_alert")

    def test_steam_counts_wallet_funding_once(self):
        self.check(parse(STEAM, "You have successfully added funds to your Steam Wallet",
                         "Hello x\nRM121.63 has been added to your Steam Wallet."), "121.63", "MYR", "Steam", "Entertainment")
        self.assertEqual(parse(STEAM, "Thank you for your recent purchase for Some Game",
                               "$29.99 has been debited from your Steam Wallet."), IGNORE)
        self.assertEqual(parse(STEAM, "Some Game is now available on Steam!", "RM 4.41"), IGNORE)

    def test_processors_name_the_real_shop(self):
        self.check(parse("Krill <receipts+acct_1@stripe.com>", "Your Krill Labs receipt [#1134-4112]",
                         "Receipt from Krill Labs\nAmount paid\n$5.00\nDate paid\nDec 21, 2026, 5:28:01 PM"),
                   "5", "USD", "Krill Labs", txn_date=datetime(2026, 12, 21, 5, 28, tzinfo=timezone.utc))
        self.check(parse("X <invoice@anoma.example>", "Your receipt from OpenThing #2067-3665", "Amount paid\n$10.00"),
                   "10", "USD", "OpenThing")
        self.check(parse("2C2P SERVICE <noreply@2c2p.com>", "RECEIPT FOR YOUR PAYMENT TO Steam",
                         "You made a payment of 29.48 MYR to Steam\nHere are the details"), "29.48", "MYR", "Steam")

    def test_generic_receipt_uses_sender_name(self):
        self.check(parse("Discord <noreply@discord.com>", "Discord Payment Succeeded",
                         "Payment Date:\nDec 21, 2026, 7:23:17 PM\nMASTERCARD 1234\nSubtotal:\nMYR30.00\nTotal:\nMYR31.99"),
                   "31.99", "MYR", "Discord", card_last4="1234")

    def test_refund_is_money_in_but_order_received_is_not(self):
        shop = "Shop <a@shop.example>"
        self.check(parse(shop, "Refund receipt", "Total\nRM 10.00"), "10", "MYR", "Shop", direction="credit")
        self.check(parse(shop, "Your receipt", "We've received your order.\nTotal: RM50"), "50", "MYR", "Shop")

    def test_fees_and_subtotals_are_not_the_total(self):
        got = parse("Shop <a@shop.example>", "Your receipt", "Transaction fee: RM1.00\nSubtotal: RM99.00\nTotal: RM100.00")
        self.check(got, "100", "MYR", "Shop")

    def test_other_dollars_are_not_usd(self):
        shop = "Shop <a@shop.example>"
        self.check(parse(shop, "Your receipt", "Total: S$5.00"), "5", "SGD", "Shop")
        self.assertEqual(parse(shop, "Your receipt", "Total: HK$5.00"), IGNORE)

    def test_marketing_is_never_spending(self):
        for sender, subject, body in [
            ("foodpanda <contact@info.foodpanda.my>", "Time? Ticking. Your 20% off? Waiting.", "Total RM1.75"),
            ("Traveloka <newsletter@your.traveloka.com>", "You deserve a last-minute staycation", "Total RM 281.00"),
            (GRAB, "Heading out? Get up to 40% off your total bill!", "Total RM 10.00"),
            ("Shop <a@shop.example>", "Payment failed for your order", "Total RM 10.00"),
            ("Shop <a@shop.example>", "Your payment didn\u2019t go through", "Total RM 10.00"),
        ]:
            self.assertEqual(parse(sender, subject, body), IGNORE, subject)

    def test_unknown_formats_go_to_the_llm(self):
        self.assertIsNone(parse("Clinic <hello@clinic.example>", "Your visit today", "Charged RM 80.00"))
        self.assertIsNone(parse("Shop <a@shop.example>", "Your receipt", "You owe: RM 5.00"))
        # Nothing to extract, so nothing is sent to the LLM.
        self.assertEqual(parse("Shop <a@shop.example>", "Your receipt", "no amount here"), IGNORE)

    def test_lookalike_domain_is_not_trusted(self):
        got = parse("Grab <no-reply@grab.com.evil.example>", "Your Grab E-Receipt", "Your ride\nTotal\nRM 15.00")
        self.assertEqual(got.parser, "generic:receipt")

    def test_dates_far_from_delivery_are_ignored(self):
        got = parse("Discord <a@discord.com>", "Payment received", "Renews 21 Dec 2027\nTotal: MYR31.99")
        self.assertEqual(got.txn_date, NOW)


class Helpers(unittest.TestCase):
    def test_numbers(self):
        for raw, want in {"3,500.00": "3500", "1.234.567,89": "1234567.89", "50.000": "50000", "151,000": "151000",
                          "83717": "83717", "9.5": "9.5", "20": "20", "1,234.5": "1234.5"}.items():
            self.assertEqual(parse_number(raw), Decimal(want), raw)

    def test_html_wins_over_placeholder_plain_text(self):
        def part(mime, text):
            return {"mimeType": mime, "body": {"data": base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")}}
        html = "<style>x{}</style><td>Nilai&nbsp;Transaksi</td><td>: <b>MYR 20</b></td>"
        payload = {"mimeType": "multipart/alternative", "parts": [part("text/plain", "-"), part("text/html", html)]}
        self.assertEqual(extract_plain_text(payload), "Nilai Transaksi\n: MYR 20")

    def test_merchants(self):
        for raw, want in {
            "Grab* A-X1Y2Z3W4": "Grab", "GOOGLE*TRUECALLER": "Truecaller", "Google GOOGLE *": "Google Play",
            "OpenAI OpCo, LLC": "OpenAI", "Digi Telecommunications Sdn Bhd-Subang Hi-Tech": "Digi",
            "Google Getcontact": "Getcontact", "Google One": "Google One", "Truecaller Spa": "Truecaller",
            "Digital Bakery": "Digital Bakery", "KEDAI MAKAN ALI SDN BHD": "Kedai Makan Ali", "": None,
        }.items():
            self.assertEqual(normalize_merchant(raw), want, raw)


class Redaction(unittest.TestCase):
    TEXT = ("Subject: Hey J.Doe.Q, your order\n\nHi JANE DOE QUINN,\nReceipt issued by the driver TAN AH KOW.\n"
            "Passenger\nJ.Doe.Q\nOrder location: Burger Test\nDelivery location: Contoh Residence - Block C\n"
            "Pinnacle Jalan Contoh 5, 57000 KL\nCard 4111 1111 1111 4321, call +60 12-345 6789, jane.doe@mail.com\n"
            "https://shop.example/r?token=SECRET\nTotal RM 48.00 on 21-12-2026")

    def test_pii_is_removed(self):
        out, summary = redact(self.TEXT, account_name_variants("jane.doe@mail.com", "Jane Doe Quinn"))
        for secret in ("JANE", "Doe", "QUINN", "TAN AH KOW", "Contoh Residence", "Jalan", "4321", "345 6789",
                       "mail.com", "SECRET"):
            self.assertNotIn(secret.lower(), out.lower())
        self.assertGreaterEqual(summary.total, 8)

    def test_what_the_model_needs_survives(self):
        out, _ = redact(self.TEXT, ["Jane"])
        for kept in ("RM 48.00", "21-12-2026", "Burger Test"):
            self.assertIn(kept, out)


if __name__ == "__main__":
    unittest.main()
