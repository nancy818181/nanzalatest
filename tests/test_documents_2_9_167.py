"""2.9.167 (owner): the documents folder of each company and what a document is (asset, expense, goods). The expected type and account of every
example are chosen by hand from the Lebanese chart; the documents are invented."""
import tests_setup  # noqa: F401
import os
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import document_folder as store
import document_type as kinds
from lebanese_accounts import LEBANESE_ACCOUNTS

CHART = [{"code": row[0], "name_en": row[1], "is_active": 1, "is_posting": 1} for row in LEBANESE_ACCOUNTS]
HEAD = "Cedar Trading\nInvoice No: 77\nDate: 05-11-2026\nDescription   Qty   Unit price   Total\n"
END = "\nSubtotal 100.00\nVAT 11.00\nTotal 111.00"


def one(line): return HEAD + line + END


class TheKindOfADocument(unittest.TestCase):
    def test_examples(self):
        for line, kind, account in (
                ("Laptop Dell Latitude   1   900.00   900.00", "Assets", "2262.2"),
                ("Printer HP LaserJet   1   300.00   300.00", "Assets", "2262.2"),
                ("Office chairs   4   75.00   300.00", "Assets", "2263"),
                ("Generator 100 KVA   1   9000.00   9000.00", "Assets", "2243"),
                ("Air conditioner 24000 BTU   2   500.00   1000.00", "Assets", "2261"),
                ("لابتوب   1   900.00   900.00", "Assets", "2262.2"),
                ("Laptop repair   1   40.00   40.00", "Expenses", "6262"),
                ("صيانة مكيفات   1   100.00   100.00", "Expenses", "6262"),
                ("Printer toner   2   35.00   70.00", "Expenses", "6269.4"),
                ("Office rent November   1   800.00   800.00", "Expenses", "6263.1"),
                ("Audit fee 2026   1   1500.00   1500.00", "Expenses", "6265.3")):
            found = kinds.document_type(one(line)); self.assertEqual((found["type"], found["account"]), (kind, account), line)
            self.assertTrue(found["why"], line)

    def test_what_is_left_to_the_user(self):
        both = kinds.document_type(one("Laptop Dell   1   900.00   900.00\nOffice rent   1   800.00   800.00"))
        self.assertEqual(both["type"], ""); self.assertIn("two parts", both["why"])
        self.assertEqual(kinds.document_type("Thank you for your visit")["type"], "")
        self.assertEqual(kinds.document_type(one("Laptop Dell   10   900.00   9000.00") + "\nGoods for resale")["type"], "Purchases")  # the document says so
        goods = kinds.document_type("Invoice", [{"description": "Olive oil 5L", "quantity": 10, "unit_price": 40, "total": 400}]); self.assertEqual(goods["type"], "Purchases")

    def test_the_account_is_one_of_the_company(self):
        laptop = kinds.document_type(one("Laptop Dell   1   900.00   900.00")); self.assertEqual(kinds.chart_account(laptop, CHART), "2262.2")
        self.assertEqual(kinds.chart_account(laptop, [{"code": "226220001"}]), "226220001")
        for chart in ([], [{"code": "2262.2", "is_active": 0}], [{"code": "226220001"}, {"code": "226220002"}]): self.assertEqual(kinds.chart_account(laptop, chart), "")

    def test_only_the_item_goes_to_the_internet(self):
        words = kinds.web_question(one("Laptop Dell Latitude 5540   1   900.00   900.00"))
        self.assertEqual(words, "Laptop Dell Latitude fixed asset or expense accounting example")
        self.assertEqual(kinds.web_question("no item here"), "")


class TheFolder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); base = Path(folder.name)
        self.home, self.main = base / "data", base / "Documents"; self.home.mkdir(); self.main.mkdir(); store.set_folder(self.home, self.main)

    def drop(self, place, name, text="x", age=60):
        place.mkdir(parents=True, exist_ok=True); path = place / name; path.write_text(text); old = time.time() - age; os.utime(path, (old, old)); return path

    def test_each_company_has_its_own_documents(self):
        a = store.company_folder(self.home, "Alpha SARL"); store.company_folder(self.home, "Beta / Co."); self.assertTrue((self.main / "Beta Co").is_dir())
        self.drop(a, "1.pdf", "one"); self.drop(a, "note.txt"); self.drop(a, "copying.pdf", "two", age=0); loose = self.drop(self.main, "1.pdf", "three")
        self.assertEqual([p.name for p in store.new_files(self.home, "Alpha SARL")], ["1.pdf"]); self.assertEqual(store.new_files(self.home, "Beta / Co."), [])
        self.assertEqual(store.unassigned(self.home), [loose]); moved = store.give_to(self.home, loose, "Alpha SARL")
        self.assertEqual((moved.name, moved.read_text(), (a / "1.pdf").read_text(), loose.exists()), ("1 (2).pdf", "three", "one", False))  # nothing overwritten

    def test_a_document_entered_is_not_proposed_again_and_stays_in_the_folder(self):
        a = store.company_folder(self.home, "Alpha"); b = store.company_folder(self.home, "Beta"); path = self.drop(a, "1.pdf", "one"); self.drop(b, "1.pdf", "one")
        store.mark_done(self.home, "Alpha", [path]); self.drop(a, "copy of 1.pdf", "one")
        self.assertEqual(store.new_files(self.home, "Alpha"), []); self.assertTrue(path.exists()); self.assertEqual(len(store.new_files(self.home, "Beta")), 1)
        self.drop(a, "1.pdf", "another document"); self.assertEqual([p.name for p in store.new_files(self.home, "Alpha")], ["1.pdf"])

    def test_no_folder_chosen_or_a_damaged_file(self):
        (self.home / "document_folder.json").write_text("{broken"); self.assertEqual((store.new_files(self.home, "A"), store.unassigned(self.home)), ([], []))
        with self.assertRaises(ValueError): store.give_to(self.home, self.main / "x.pdf", "A")


class IntoTheImport(unittest.TestCase):
    def rows(self, *lines, vat=11.0):
        from desktop_stage3 import Stage3Mixin
        import invoice_classification as words
        documents = []
        for line in lines:
            text = one(line); category = words.expense_category(text)
            documents.append({"file": "a.pdf", "page_range": "Page 1", "text": text, "invoice_number": "77", "invoice_date": "05-11-2026", "party_name": "Cedar", "currency": "USD",
                              "subtotal": 100.0, "vat": vat, "total": 100.0 + vat, "expense_category": category[0] if category else "", "suggested_type": words.suggest_invoice_type(text)})
        screen = types.SimpleNamespace(import_type=types.SimpleNamespace(get=lambda: "Purchases"), file_label=mock.Mock(), populate_import_preview=mock.Mock(),
                                       client=types.SimpleNamespace(accounts=lambda: CHART))
        with mock.patch("desktop_stage3.read_invoice_pdf_pages", return_value=documents): Stage3Mixin.read_import_pdfs(screen, ["a.pdf"])
        return screen.import_rows

    def test_type_account_and_reason_are_filled(self):
        laptop, rent, power = self.rows("Laptop Dell   1   100.00   100.00", "Office rent   1   100.00   100.00", "Electricity November kwh   1   100.00   100.00")
        self.assertEqual([(r["entry_type"], r["expense_account"]) for r in (laptop, rent, power)], [("Assets", "2262.2"), ("Expenses", "6263.1"), ("Expenses", "6263.4")])
        self.assertIn("Asset: computer equipment", laptop["notes"]); self.assertNotIn("_vat_use", rent)
        self.assertEqual(power["_vat_use"], "utilities"); self.assertIn("VAT NOT recovered", power["notes"])  # Budget Law 2026, Art. 30


try:
    import tkinter as tk
    _probe = tk.Tk(); _probe.destroy(); HAVE_DISPLAY = True
except (ImportError, RuntimeError, tk.TclError):
    HAVE_DISPLAY = False


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class Rows(unittest.TestCase):
    """Found in the review of 2.9.166 on Windows: the four buttons of the payroll form were one under the other."""
    def test_buttons_in_a_row_that_continues_stay_side_by_side_and_a_name_stays_beside_its_box(self):
        from desktop_common import flow_cut_rows, flow_toolbar
        root = tk.Tk(); self.addCleanup(root.destroy); root.geometry("500x300+0+0")
        top = tk.Frame(root); top.pack(fill="x"); tk.Frame(top, width=400, height=30).pack(side="left"); inner = tk.Frame(top); inner.pack(side="right")
        buttons = [tk.Label(inner, text=str(n), width=8) for n in range(4)]
        for button in buttons: button.pack(side="left")

        def settle():
            for _ in range(6): root.update()
        settle(); self.assertEqual(flow_cut_rows(root), 1)
        for button in buttons: button.config(width=11)  # wider letters: the frame has still its old width at this moment
        flow_cut_rows(root); settle(); flow_cut_rows(root); settle()
        self.assertEqual(len({button.winfo_rooty() for button in buttons}), 1); self.assertGreater(inner.winfo_y(), 0)
        row = tk.Frame(root); row.pack(fill="x"); tk.Frame(row, width=380, height=20).pack(side="left"); name = tk.Label(row, text="Recoverable"); name.pack(side="left")
        box = tk.Entry(row, width=20); box.pack(side="left"); flow_toolbar(row); settle()
        self.assertLess(abs(name.winfo_y() - box.winfo_y()), 8); self.assertGreater(name.winfo_y(), 5)


@unittest.skipUnless(HAVE_DISPLAY, "needs a display for the program window")
class FromTheFolderToTheBooks(unittest.TestCase):
    def setUp(self):
        import secrets, socket, threading
        from client import ApiClient
        from server import run_server
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(folder.cleanup); self.base = Path(folder.name)
        password = secrets.token_urlsafe(24); database = self.base / "SaberAccounting" / "saber.db"; database.parent.mkdir(parents=True)
        probe = socket.socket(); probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]; probe.close()
        threading.Thread(target=run_server, daemon=True, kwargs={"host": "127.0.0.1", "port": port, "database": str(database), "admin_password": password}).start()
        self.api = ApiClient(f"http://127.0.0.1:{port}")
        for _ in range(100):
            try: self.api.login("admin", password); break
            except (RuntimeError, OSError): time.sleep(0.1)
        company = self.api.companies()[0]; self.year = 2026
        for year in range(company["years"][0]["year"] + 1, 2027): company = self.api.create_fiscal_year(company["id"], year)
        self.api.select_company_year(company["id"], self.year); self.messages = []
        for name in ("showerror", "showwarning", "showinfo", "askyesno"):
            patch = mock.patch(f"tkinter.messagebox.{name}", side_effect=lambda *a, n=name, **k: self.messages.append((n, a)) or True)
            patch.start(); self.addCleanup(patch.stop)
        import gc
        import desktop
        self.addCleanup(gc.collect); self.app = desktop.SaberApp(); self.addCleanup(self.app.destroy)
        self.app.server.set(self.api.base_url); self.app.password.set(password); self.app.login()
        self.app.client.select_company_year(company["id"], self.year); self.app.current_company = company; self.app.current_fiscal_year = int(self.year)
        self.home = self.base / "home"; self.home.mkdir(); self.app._documents_home = lambda: self.home; self.app.main_screen(); self.app.update(); self.company = company["name"]

    def test_an_electricity_bill_dropped_in_the_folder(self):
        main = self.base / "Documents"; main.mkdir(); store.set_folder(self.home, main); paper = store.company_folder(self.home, self.company) / "bill.pdf"
        paper.write_bytes(b"%PDF-1.4 test"); old = time.time() - 60; os.utime(paper, (old, old)); app = self.app; self.assertEqual(app.show_documents_button(), 1)
        self.assertEqual(app.documents_button.cget("text"), "Documents Folder (1)")
        text = one("Electricity kwh   1   100.00   100.00")
        reading = {"file": "bill.pdf", "page_range": "Page 1", "text": text, "invoice_number": "E-77", "invoice_date": "05-11-2026", "party_name": "Electricity office",
                   "currency": "USD", "subtotal": 100.0, "vat": 11.0, "total": 111.0, "expense_category": "Electricity", "items": []}
        with mock.patch("desktop_stage3.read_invoice_pdf_pages", return_value=[reading]):
            app.read_new_documents()
            for _ in range(60):
                app.update(); time.sleep(0.05)
                if app.import_sheet.rows: break
        row = app.import_sheet.ordered()[0]; self.assertEqual((row["entry_type"], row["expense_account"][:6]), ("Expenses", "6263.4"), self.messages)
        app.send_import(); self.assertEqual(self.api.expenses(), [])  # nothing is saved before the original was reviewed
        row["_human_reviewed"] = True; row["supplier_account"] = "531"; self.messages.clear(); app.send_import()
        saved = self.api.expenses()
        self.assertEqual([(e["reference"], float(e["with_vat_subtotal"]), float(e["vat"]), e["vat_use"]) for e in saved], [("E-77", 100.0, 11.0, "utilities")], self.messages)
        self.assertEqual(app.show_documents_button(), 0); self.assertTrue(paper.exists())  # entered once, and the file stays

    def test_the_invoice_of_an_asset_is_in_the_register_and_in_the_books(self):
        paper = self.base / "laptop.pdf"; paper.write_bytes(b"%PDF-1.4 laptop"); app = self.app
        reading = {"file": "laptop.pdf", "page_range": "Page 1", "text": one("Laptop Dell   1   900.00   900.00"), "invoice_number": "L-5", "invoice_date": "05-11-2026",
                   "party_name": "Test Computers", "currency": "USD", "subtotal": 900.0, "vat": 99.0, "total": 999.0, "asset_name": "Laptop Dell", "acquisition_cost": 900.0, "items": []}
        with mock.patch("desktop_stage3.read_invoice_pdf_pages", return_value=[reading]):
            app.read_import_pdfs([str(paper)])
            for _ in range(60):
                app.update(); time.sleep(0.05)
                if app.import_sheet.rows: break
        row = app.import_sheet.ordered()[0]; self.assertEqual((row["entry_type"], row["expense_account"]), ("Assets", "2262.2")); app.send_import(); app.update()
        fields = app.asset_fields; fields["asset_code"].set("PC-1"); fields["depreciation_account"].set("6512.5"); fields["accumulated_account"].set("2826"); app.asset_rate.set("20")
        window = [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == "Review PDF fixed asset"][-1]

        def inside(widget):
            for child in widget.winfo_children(): yield child; yield from inside(child)
        parts = list(inside(window)); next(w for w in parts if isinstance(w, tk.Checkbutton)).invoke()
        next(w for w in parts if isinstance(w, tk.Button) and w.cget("text") == "Create register item").invoke()
        asset, = self.api.fixed_assets(); bill, = [i for i in self.api.invoices() if i["invoice_number"] == "L-5"]
        self.assertEqual((asset["asset_code"], float(asset["cost"]), asset["invoice_id"], bill["entry_type"]), ("PC-1", 900.0, bill["id"], "assets"), self.messages)
        lines = {line["code"]: (round(line["debit"], 2), round(line["credit"], 2)) for line in self.balances()}
        self.assertEqual(lines["2262.2"], (900.0, 0.0)); self.assertEqual(sorted(lines.values()), [(0.0, 999.0), (99.0, 0.0), (900.0, 0.0)])  # asset + VAT / supplier, once
        self.assertEqual(app.import_sheet.ordered(), [])

    def balances(self):
        import sqlite3
        found = []
        for file in self.base.rglob("*.db"):
            with sqlite3.connect(file) as db:
                db.row_factory = sqlite3.Row
                try: rows = db.execute("""SELECT a.code,SUM(CAST(l.debit AS REAL)) debit,SUM(CAST(l.credit AS REAL)) credit FROM journal_lines l
                        JOIN journal_entries e ON e.id=l.entry_id JOIN accounts a ON a.id=l.account_id
                        JOIN invoices i ON i.id=e.source_id AND e.source_type='invoice' WHERE i.invoice_number='L-5' GROUP BY a.code""").fetchall()
                except sqlite3.Error: continue
                found += [dict(row) for row in rows]
        return found


if __name__ == "__main__": unittest.main()
