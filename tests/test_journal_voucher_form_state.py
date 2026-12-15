import nanza_paths
import unittest
from unittest.mock import patch

from desktop_brains import BrainsScreensMixin


class Variable:
    def __init__(self, value=""): self.value = value
    def get(self): return self.value
    def set(self, value): self.value = value


class Text:
    def __init__(self, value=""): self.value = value
    def get(self, *_args): return self.value
    def delete(self, *_args): self.value = ""
    def insert(self, _index, value): self.value = value


class Sheet:
    def __init__(self, rows): self.rows = rows
    def ordered(self): return self.rows
    def clear(self): self.rows = []
    def insert(self, row): self.rows.append(row)


class Label:
    def config(self, **kwargs): self.text = kwargs.get("text", "")


class VoucherFormStateTests(unittest.TestCase):
    def form(self):
        app = object.__new__(BrainsScreensMixin)
        app.editing_voucher_id = None; app.voucher_revision = None; app._manual_force_draft = True
        app.manual_no = Variable("JV-2025-000001"); app.manual_date = Variable("10-01-2025")
        app.manual_type = Variable("01 - General Voucher"); app.manual_currency = Variable("USD")
        app.manual_branch = Variable("Head Office"); app.manual_details = Text("Original detail\n")
        app.manual_not_deductible = Variable(False)
        app.voucher_sheet = Sheet([{"account":"531","amount":"10","side":"D"},
                                   {"account":"713","amount":"10","side":"C"}])
        app.unpost_button = None; app.manual_line_info = Label()
        app.update_manual_totals = lambda: None
        return app

    def test_cancel_restores_new_or_duplicate_form_without_saving(self):
        app = self.form(); app._capture_manual_snapshot()
        app.manual_date.set("11-01-2025"); app.manual_details.value = "Changed detail\n"
        app.voucher_sheet.rows[0]["amount"] = "25"
        with patch("desktop_brains.messagebox.askyesno", return_value=True) as confirm:
            self.assertEqual(app.cancel_manual_changes(), "break")
        confirm.assert_called_once()
        self.assertIsNone(app.editing_voucher_id)
        self.assertTrue(app._manual_force_draft)
        self.assertEqual(app.manual_date.get(), "10-01-2025")
        self.assertEqual(app.manual_details.get(), "Original detail\n")
        self.assertEqual(app.voucher_sheet.ordered()[0]["amount"], "10")

    def test_cancel_with_no_changes_does_not_prompt(self):
        app = self.form(); app._capture_manual_snapshot()
        with patch("desktop_brains.messagebox.askyesno") as confirm:
            self.assertEqual(app.cancel_manual_changes(), "break")
        confirm.assert_not_called()
