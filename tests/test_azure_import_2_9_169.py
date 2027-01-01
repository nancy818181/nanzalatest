"""2.9.169 (owner): photos the free readers cannot read are sent, after a Yes that names them, to the user's own Azure - from Import too.
No test calls the internet; the documents are invented."""
import tests_setup  # noqa: F401
import unittest
from unittest import mock

import azure_reader
import test_documents_2_9_167 as documents

READ = {"invoice_number": "A-9", "invoice_date": "05-11-2026", "party_name": "Test Mills", "currency": "USD", "subtotal": 300.0, "vat": 33.0, "total": 333.0,
        "text": "Cement bags", "items": [{"description": "Cement bags", "quantity": 3, "unit_price": 100.0, "total": 300.0}], "notes": "Read by Azure", "review_warnings": []}
POOR = {"file": "x", "page_range": "Page 1", "text": "", "invoice_number": "", "invoice_date": "", "party_name": "", "currency": "USD", "subtotal": None, "vat": None, "total": None, "items": []}


@unittest.skipUnless(documents.HAVE_DISPLAY, "needs a display for the program window")
class AzureFromImport(unittest.TestCase):
    setUp = documents.FromTheFolderToTheBooks.setUp

    def load(self):
        papers = [self.base / name for name in ("one.jpg", "two.jpg")]
        for paper in papers: paper.write_bytes(b"photo")
        with mock.patch("desktop_stage3.read_invoice_pdf_pages", side_effect=lambda *a, **k: [dict(POOR)]):
            self.app.read_import_pdfs([str(p) for p in papers]); self.wait(lambda: len(self.app.import_sheet.rows) == 2)
        return papers

    def wait(self, ready):
        import time
        for _ in range(100):
            self.app.update(); time.sleep(0.03)
            if ready(): return
        self.fail("the screen did not answer")

    def test_nothing_is_sent_without_a_key_or_without_yes(self):
        self.load(); self.app.select_all_import_rows(); self.messages.clear()
        with mock.patch.object(azure_reader, "read_invoice") as send:
            with mock.patch.object(azure_reader, "ready", return_value=False): self.app.azure_read_import_rows()
            self.assertIn("not set up", self.messages[-1][1][1]); self.assertEqual(self.app.winfo_children()[-1].title(), "Photo Readers")
            with mock.patch.object(azure_reader, "ready", return_value=True), mock.patch("tkinter.messagebox.askyesno", return_value=False) as ask: self.app.azure_read_import_rows()
            self.assertIn("one.jpg", ask.call_args.args[1]); self.assertIn("SENT", ask.call_args.args[1]); send.assert_not_called()

    def test_the_rows_read_are_replaced_and_the_others_stay(self):
        one, two = self.load(); app = self.app; app.select_all_import_rows(); app.import_sheet.ordered()[1]["party_name"] = "typed by hand"

        def read(path, *_a, **_k):
            if str(path) == str(two): raise azure_reader.AzureReaderError("limit reached")
            return dict(READ)
        self.messages.clear()
        with mock.patch.object(azure_reader, "ready", return_value=True), mock.patch.object(azure_reader, "read_invoice", side_effect=read):
            app.azure_read_import_rows(); self.wait(lambda: any(m[0] == "showwarning" for m in self.messages))
        first, second = app.import_sheet.ordered()
        self.assertEqual((first["invoice_number"], first["total"], first["entry_type"], first["_path"]), ("A-9", 333.0, "Purchases", str(one)))
        self.assertEqual((second["party_name"], second["total"]), ("typed by hand", None)); self.assertIn("two.jpg: limit reached", self.messages[-1][1][1])
        self.assertFalse(first.get("_human_reviewed"))  # the original is still reviewed before Save

    def test_a_removed_row_does_not_come_back(self):
        one, _two = self.load(); app = self.app; app.import_tree.focus(app.import_tree.get_children()[1]); app.import_sheet.delete_selected(); self.assertEqual(len(app.import_sheet.rows), 1)
        app.replace_import_document(str(one), dict(READ)); self.assertEqual([row["invoice_number"] for row in app.import_sheet.ordered()], ["A-9"])


if __name__ == "__main__": unittest.main()
