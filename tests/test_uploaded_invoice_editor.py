"""Exercise the real purchase/editor widgets and normal HTTP persistence."""
from decimal import Decimal
import unittest
import tkinter as tk
from tests import test_purchase_header_layout as purchase_ui


@unittest.skipUnless(purchase_ui.HAVE_DISPLAY, 'needs a display for the invoice editor')
class UploadedInvoiceEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        purchase_ui.PurchaseHeaderLayoutTest.setUpClass()

    @classmethod
    def tearDownClass(cls):
        purchase_ui.PurchaseHeaderLayoutTest.tearDownClass()

    def open(self, language='en'):
        harness = purchase_ui.PurchaseHeaderLayoutTest('runTest')
        self.addCleanup(harness.doCleanups)
        app = harness.open(language)
        year = app.current_fiscal_year
        number = 'EDIT-SYN-' + self._testMethodName
        app.client.import_invoices([{'invoice_number': number, 'invoice_date': f'15-01-{year}',
            'party_name': 'SYNTHETIC UPLOADED EDIT SUPPLIER', 'kind': 'purchase', 'entry_type': 'purchases',
            'currency': 'USD', 'subtotal': '100', 'deductible_subtotal': '100',
            'non_deductible_subtotal': '0', 'vat': '11', 'total': '111',
            'status': 'posted', 'source_file': 'synthetic-upload.xlsx'}])
        row = next(r for r in app.client.invoices(kind='purchase') if r['invoice_number'] == number)
        app.load_purchases()
        app.purchase_form['selected_id'] = str(row['id'])
        app.edit_purchase()
        window = app.edit_purchase_accounts()
        app.update()
        self.addCleanup(lambda: window.destroy() if window.winfo_exists() else None)
        return app, window, row, harness

    def test_original_total_stays_fixed_and_difference_blocks_save_until_reconciled(self):
        app, window, row, harness = self.open()
        state = window.invoice_editor; values = state['variables']
        values['deductible_subtotal'].set('80')
        app.update()
        self.assertEqual(Decimal(values['total'].get()), Decimal('111'))
        self.assertEqual(Decimal(values['vat'].get()), Decimal('8.80'))
        self.assertIn('22.20', state['difference'].get())
        state['save']()
        self.assertTrue(window.winfo_exists())
        self.assertEqual(Decimal(app.client.invoice_detail(row['id'])['invoice']['total']), Decimal('111'))
        values['non_deductible_subtotal'].set('22.20')
        state['save'](); app.update()
        actual = app.client.invoice_detail(row['id'])['invoice']
        self.assertEqual(Decimal(actual['total']), Decimal('111'))
        self.assertEqual(Decimal(actual['deductible_subtotal']), Decimal('80'))
        self.assertEqual(Decimal(actual['non_deductible_subtotal']), Decimal('22.20'))
        self.assertEqual(Decimal(actual['vat']), Decimal('8.80'))
        self.assertFalse(any(name == 'showerror' for name, _ in harness.messages), harness.messages)

    def test_both_accounts_can_be_saved_from_purchase_with_long_names_visible(self):
        app, window, row, harness = self.open('ar')
        long_name = 'حساب تجريبي طويل للمورد والمصاريف للتأكد من ظهور الاسم الكامل من دون قص في نافذة التعديل'
        for code, kind in [('626200091', 'expense'), ('401100091', 'liability')]:
            app.client.save_account({'code': code, 'name_en': long_name, 'type': kind})
        app._all_accounts = {str(a['code']): a.get('name_en') or '' for a in app.client.accounts()}
        state = window.invoice_editor
        state['variables']['expense_account'].set('626200091')
        state['variables']['supplier_account'].set('401100091')
        app.update()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        labels = [w for w in descendants(window) if isinstance(w, tk.Label)]
        written = [w for w in labels if str(w.cget('text')) == long_name]  # 2.9.150: the name only, without the number
        self.assertEqual(len(written), 2)
        for shown in written:
            self.assertTrue(shown.winfo_ismapped())
            self.assertGreater(int(shown.cget('wraplength')), 80)
        state['save'](); app.update()
        actual = app.client.invoice_detail(row['id'])['invoice']
        self.assertEqual(actual['expense_account'], '626200091')
        self.assertEqual(actual['supplier_account'], '401100091')
        self.assertEqual(Decimal(actual['total']), Decimal('111'))
        self.assertEqual(app.purchase_form['id'], row['id'])
        self.assertEqual(app.purchase_form['vars']['account'].get(), '626200091')
        self.assertTrue(app.purchase_form['edit_accounts_button'].winfo_ismapped())
        self.assertFalse(any(name == 'showerror' for name, _ in harness.messages), harness.messages)


if __name__ == '__main__':
    unittest.main()
