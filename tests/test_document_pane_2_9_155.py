"""2.9.155: the document beside its entry, and documents on a Journal Voucher."""
import tests_setup  # noqa: F401
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try: from tests import test_purchase_header_layout as layout
except ImportError: import test_purchase_header_layout as layout


def pdf(pages=2):
    from pypdf import PdfWriter
    writer = PdfWriter(); [writer.add_blank_page(width=300, height=400) for _ in range(pages)]
    out = io.BytesIO(); writer.write(out); return out.getvalue()


@unittest.skipUnless(layout.HAVE_DISPLAY, "needs a display for the program window")
class DocumentPaneTest(unittest.TestCase):
    setUpClass = classmethod(layout.PurchaseHeaderLayoutTest.setUpClass.__func__)
    tearDownClass = classmethod(layout.PurchaseHeaderLayoutTest.tearDownClass.__func__)
    open = layout.PurchaseHeaderLayoutTest.open

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "invoice 1.pdf"; self.path.write_bytes(pdf())
        kept = mock.patch("desktop_layout._settings_file", return_value=Path(self.folder.name) / "layout.json"); kept.start(); self.addCleanup(kept.stop)

    def settle(self, app):
        import time
        for _ in range(12): app.update(); time.sleep(0.02)

    def page(self, app, name): app.select_main_tab(app.main_tab_pages[app._page_attributes.index(name)]); app.update()

    def shown(self, app):
        pane = getattr(app, "_document_pane", None); self.settle(app)
        return bool(pane and pane.frame.winfo_ismapped())

    def lines(self, app, amount):
        app.new_manual_voucher(confirm=False); app.voucher_sheet.clear()
        for account, side in (("531", "D"), ("512", "C")):
            row = app.new_voucher_line(account); row.update(side=side, amount=amount, description="paper"); app.voucher_sheet.insert(app.recalculate_voucher_line(row))

    def test_voucher_document_is_kept_shown_and_marked(self):
        from desktop_document_pane import CLIP
        app = self.open(); self.page(app, "manual_tab")
        self.lines(app, 25)
        with mock.patch("desktop_brains.filedialog.askopenfilename", return_value=str(self.path)): app.attach_to_voucher()
        self.assertTrue(self.shown(app)); self.assertEqual(app._document_pane.pages.count, 2)
        app.save_manual_invoice(); entry = app.editing_voucher_id; self.assertTrue(entry, self.messages)
        items = app.client.entry_documents(entry)
        self.assertEqual([(i["file_name"], i["kind"]) for i in items], [("invoice 1.pdf", "voucher")])
        self.assertEqual(app.client.download_entry_document(items[0]), self.path.read_bytes())
        self.assertTrue(self.shown(app)); self.assertIsNone(app._document_pane.problem or None)
        # editing keeps the document; saving again does not attach it twice
        app.save_manual_invoice(); self.assertEqual(app.editing_voucher_id, entry); self.assertEqual(len(app.client.entry_documents(entry)), 1)
        app.load_journal(); number = app.manual_no.get()
        marked = [app.journal_tree.item(i, "values")[0] for i in app.journal_tree.get_children()]
        self.assertIn(number + CLIP, marked)
        # another screen: hidden; a new voucher: nothing beside it
        self.page(app, "dashboard_tab"); self.assertFalse(self.shown(app))
        app.new_manual_voucher(confirm=False); self.assertFalse(app._document_pane.owners)

    def test_purchase_document_beside_the_entry_and_close(self):
        app = self.open(); invoice, items = {"invoice_number": "PANE-1", "invoice_date": "2024-03-02", "party_name": "Pane supplier", "currency": "USD", "org": "Yes", "kind": "purchase",
                                             "expense_account": "601100000"}, [{"description": "Goods", "quantity": 1, "unit_price": 100, "vat_rate": 11}]
        number = app.client.create_manual_invoice(invoice, items); number = number["invoice_id"] if isinstance(number, dict) else number
        app.client.upload_attachment(number, "a.pdf", "application/pdf", self.path.read_bytes()); app.client.upload_attachment(number, "broken.pdf", "application/pdf", b"%PDF-nothing")
        app.load_purchases(); app.purchase_form["selected_id"] = str(number); app.edit_purchase()
        self.assertTrue(self.shown(app)); pane = app._document_pane
        self.assertEqual(len(pane.choice["values"]), 2); self.assertTrue(pane.problem)  # the newest is damaged: said in the pane
        pane.choice.current(1); pane._choose(1); self.settle(app); self.assertEqual(pane.pages.count, 2)
        pane.go(1); self.assertEqual(pane.label.cget("text"), "2 / 2"); pane.go(1); self.assertEqual(pane.page, 1)
        # moved to the other side and made wider: beside the entry, never over it; kept for the next time
        import desktop_layout
        for _ in range(2):
            pane.swap(); self.settle(app); a, b = pane.frame, app.main_notebook
            left, right = (a, b) if pane.side == "left" else (b, a)
            self.assertLessEqual(left.winfo_rootx() + left.winfo_width(), right.winfo_rootx())
            self.assertEqual(desktop_layout.layout_settings()["document_pane"]["side"], pane.side)
        edge = pane.host.winfo_rootx() + pane.host.winfo_width()
        pane._drag(mock.Mock(x_root=edge - 508)); self.settle(app); self.assertEqual(pane.frame.winfo_width(), 500)
        pane.close(); self.assertFalse(self.shown(app)); app.edit_purchase(); self.assertFalse(self.shown(app))
        app.show_attachments_for(number, "PANE-1"); self.assertTrue(self.shown(app))
        entry = next(r["entry_id"] for r in app.client.journal() if r["source_type"] == "invoice" and r["source_id"] == number)
        self.assertEqual({i["kind"] for i in app.client.entry_documents(entry)}, {"invoice"})
        with self.assertRaises(RuntimeError): app.client.upload_voucher_attachment(entry, "x.pdf", "application/pdf", b"%PDF-1")
        app.new_purchase(); self.assertFalse(self.shown(app))
        # later: from the General Journal the entry opens with its document, from Uploaded Data its window shows it too
        self.page(app, "journal_tab"); app.load_journal(); line = app.journal_tree.get_children()[0]; app.journal_tree.selection_set(line); app.edit_journal_selection()
        self.assertTrue(self.shown(app)); self.assertEqual(app.purchase_form["vars"]["number"].get(), "PANE-1")
        self.page(app, "invoices_tab"); app.load_invoices(); app.update(); app.invoice_tree.selection_set(str(number)); app.edit_selected_invoice()
        # a slow computer: the pane is placed before the window is drawn
        self.assertTrue(next(w for w in app.winfo_children() if hasattr(w, "_document_pane"))._document_pane.frame.winfo_manager()); self.settle(app)
        window = next(w for w in app.winfo_children() if hasattr(w, "_document_pane")); self.assertTrue(window._document_pane.frame.winfo_ismapped()); window.destroy()

    def test_drawn_while_the_reader_draws(self):
        """PDFium in two threads closed the program: drawing for the screen and for the reader wait for each other."""
        import threading
        from desktop_document_pane import Pages
        from pdf_import import _ocr_pdf_pages
        with mock.patch("pdf_import._tesseract_text", return_value="Invoice 1"), mock.patch("pytesseract.get_languages", return_value=["eng"]):
            big = Path(self.folder.name) / "big.pdf"; big.write_bytes(pdf(12)); failed = []
            def read():
                try: [_ocr_pdf_pages(big) for _ in range(3)]
                except Exception as exc: failed.append(exc)
            reader = threading.Thread(target=read); reader.start()
            while reader.is_alive():
                pages = Pages("big.pdf", big.read_bytes()); [pages.picture(i, 500) for i in range(pages.count)]; pages.close()
            reader.join(); self.assertEqual(failed, [])


if __name__ == "__main__": unittest.main()
