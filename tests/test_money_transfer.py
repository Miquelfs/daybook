"""A transfer made in one go: two linked rows (− on From, + on To); deleting or editing one moves both."""

import sqlite3
import unittest
from pathlib import Path

try:   # the router needs pydantic / fastapi (the Pi's venv)
    from fastapi import HTTPException
    from infrastructure.api.models.money import TransactionCreate, TransactionPatch
    from infrastructure.api.routers import money as router
except ImportError:
    router = None

SCHEMA = Path(__file__).resolve().parents[1] / "infrastructure" / "db" / "money_schema.sql"


@unittest.skipIf(router is None, "needs pydantic (the API's venv)")
class TransferPairTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA.read_text())

    def rows(self):
        return {r["account"]: r["amount"] for r in self.conn.execute(
            "SELECT account, amount FROM transactions WHERE deleted_at IS NULL")}

    def make(self, **kw):
        body = dict(date="2026-12-17", name="Savings", amount=250, category="Transfer",
                    account="BBVA", to_account="Revolut")
        body.update(kw)
        return router.create_transaction(TransactionCreate(**body), conn=self.conn)

    def test_one_transfer_two_lines(self):
        out = self.make()
        self.assertEqual(out.amount, -250)
        self.assertEqual(self.rows(), {"BBVA": -250, "Revolut": 250})
        types = {r[0] for r in self.conn.execute("SELECT transaction_type FROM transactions")}
        self.assertEqual(types, {"Transfer"})

    def test_same_account_is_refused(self):
        with self.assertRaises(HTTPException):
            self.make(to_account="BBVA")

    def test_delete_one_leg_deletes_both(self):
        out = self.make()
        router.delete_transaction(out.id, conn=self.conn)
        self.assertEqual(self.rows(), {})

    def test_edit_amount_and_date_follow(self):
        out = self.make()
        router.patch_transaction(out.id, TransactionPatch(amount=300, sign="-", date="2026-12-18"), conn=self.conn)
        got = {r["account"]: (r["amount"], r["date"]) for r in self.conn.execute("SELECT * FROM transactions")}
        self.assertEqual(got, {"BBVA": (-300, "2026-12-18"), "Revolut": (300, "2026-12-18")})

    def test_without_to_account_it_is_a_single_line(self):
        self.make(to_account=None, sign="+")
        self.assertEqual(self.rows(), {"BBVA": 250})


if __name__ == "__main__":
    unittest.main()
