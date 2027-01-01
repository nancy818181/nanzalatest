"""2.9.170: what failed when every button of every screen was pressed in an invented company.
Expected, by hand (rate 89,500): sales 1,000.00 + VAT 110.00 and a purchase 200.00 + VAT 22.00 in USD ->
base of the sales 89,500,000 LBP, base of the purchases 17,900,000 LBP, net VAT 88.00 x 89,500 = 7,876,000, payable 7,880,000 (rounded up to 10,000)."""
import tests_setup  # noqa: F401
import unittest
from unittest import mock

import test_documents_2_9_167 as documents
import vat_return


@unittest.skipUnless(documents.HAVE_DISPLAY, "needs a display for the program window")
class EveryButton(unittest.TestCase):
    setUp = documents.FromTheFolderToTheBooks.setUp

    def test_the_filing_worksheet_of_figures_that_came_through_the_data_service(self):
        for kind, who, amount in (("sale", "Test Client", 1000), ("purchase", "Test Supplier", 200)):
            self.api.create_manual_invoice({"invoice_date": "10-02-2026", "party_name": who, "kind": kind, "currency": "USD"}, [{"description": "x", "quantity": 1, "unit_price": amount}])
        result = self.api.vat_return(2026, 1); self.assertEqual({float(d["lbp_rate"]) for d in result["documents"]}, {89500.0})
        _notices, sections = vat_return.filing_worksheet(result, {})
        rows = {row[0]: row for section in sections for row in section["rows"]}
        self.assertEqual((float(rows["A1"][3]), float(rows["F2"][4])), (89500000, 7880000))
        self.assertIn(17900000, [float(rows[ref][3] or 0) for ref in ("C1", "C2", "C3", "C4")])

    def test_auto_calculate_on_an_empty_purchase(self):
        self.assertEqual(self.app.purchase_auto_calculate(), 0.0)

    def test_the_long_hints_are_not_on_the_screen(self):
        shown = []

        def walk(widget):
            for child in widget.winfo_children():
                if child.winfo_class() == "Label": shown.append(str(child.cget("text")))
                walk(child)
        for page in ("journal_tab", "import_tab"):
            self.app.select_main_tab(self.app.main_tab_pages[self.app._page_attributes.index(page)]); self.app.update()
        walk(self.app); self.assertIn("Ctrl+F", shown); self.assertFalse([text for text in shown if "searches every column" in text or text.startswith("Select preview rows")])


class SlowAdvancedReader(unittest.TestCase):
    def test_after_one_slow_photo_the_next_one_does_not_wait(self):
        import neural_reader
        with mock.patch.object(neural_reader, "ready", return_value=True), mock.patch.object(neural_reader._WORKER, "alive", return_value=True), \
                mock.patch.object(neural_reader._WORKER, "process", mock.Mock()), mock.patch.object(neural_reader._WORKER, "stop"), \
                mock.patch.object(neural_reader._WORKER, "_receive", side_effect=TimeoutError) as wait, mock.patch.object(neural_reader._WORKER, "slow_until", 0.0):
            self.assertIn("too long", str(neural_reader.enhance("one.jpg", {"text": ""})["review_warnings"]))
            self.assertIn("too slow", str(neural_reader.enhance("two.jpg", {"text": ""})["review_warnings"]))
            self.assertEqual(wait.call_count, 1)


if __name__ == "__main__": unittest.main()
