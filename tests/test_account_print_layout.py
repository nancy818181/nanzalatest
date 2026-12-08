"""Actual PDF acceptance: two currencies together, intact amounts and all rows."""
import copy
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

import tests_setup  # noqa: F401
import arabic_ui
from database import Database
import ledger_reports
import report_export
import pymupdf
from openpyxl import load_workbook


class AccountPrintLayoutTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.db = Database(self.root / 'synthetic.db', pooled=True)
        self.db.initialize('Synthetic-print-layout-only!')
        self.addCleanup(self.db.release)
        previous = arabic_ui.ON
        self.addCleanup(setattr, arabic_ui, 'ON', previous)
        arabic_ui.ON = False
        self.db.save_settings({'company_name': 'SYNTHETIC PRINT ONLY'}, 1)
        self.db.save_exchange_rate({'date_from': '01-01-2026', 'from_currency': 'USD',
                                   'to_currency': 'LBP', 'rate': '89500'}, 1)
        self.party = self.db.save_party({'name': 'Print customer with a readable name',
                                        'kind': 'customer', 'currency': 'USD'}, 1)
        self.transactions(6)

    def transactions(self, count, start=0):
        for index in range(start, start + count):
            amount = str(Decimal('12345678.90') + index * Decimal('.01'))
            debit, credit = (amount, '0') if index % 2 == 0 else ('0', amount)
            self.db.save_journal_voucher({'entry_number': f'PRINT-{index:05}',
                'entry_date': '15-03-2026', 'currency': 'USD',
                'description': 'Document and settlement reference retained in print'},
                [{'account_code': self.party['account_number'], 'debit': debit, 'credit': credit},
                 {'account_code': '531', 'debit': credit, 'credit': debit}], 1)

    def report(self, detailed=False, **options):
        params = {'date_from': '01-03-2026', 'date_to': '31-03-2026',
                  'first_column': 'USD', 'second_column': 'LBP', 'carry_forward': True,
                  'detailed': detailed, 'statement': detailed, **options}
        if detailed:
            params.update(account_from=self.party['account_number'], account_to=self.party['account_number'])
        return ledger_reports.build_account_report(self.db, params)

    def pdf(self, report, name='report'):
        path = self.root / (name + '.pdf')
        before = copy.deepcopy(report)
        report_export.export_sections_pdf(path, report['title'], report['meta'], report['sections'])
        self.assertEqual(before, report, 'Printing must not modify the source figures or filters')
        return pymupdf.open(path)

    def test_two_currency_trial_balance_and_statement_fit_one_page_in_both_languages(self):
        for language in ('en', 'ar'):
            arabic_ui.ON = language == 'ar'
            for detailed in (False, True):
                with self.subTest(language=language, detailed=detailed):
                    with self.pdf(self.report(detailed), f'{language}-{detailed}') as pdf:
                        self.assertEqual(len(pdf), 1)
                        text = pdf[0].get_text()
                        self.assertIn('USD', text)
                        self.assertIn('LBP', text)
                        self.assertNotIn('first column repeated', text)
                        self.assertIn('12,345,678.90' if detailed else '37,037,036.76', text)
                        self.assertIn('1,104,938,261,550' if detailed else '3,314,814,790,020', text)
                        self.assertIn('(0.03)', text)
                        # No figure/date is broken onto a second line.
                        self.assertIn('15-03-2026', text) if detailed else None

    def test_classic_trial_balance_headers_and_period_figures_share_page(self):
        self.db.save_settings({"company_address": "Beirut", "company_mof": "123456"}, 1)
        self.db.save_journal_voucher({"entry_number": "OUTSIDE", "entry_date": "24-02-2026",
                                      "currency": "USD", "description": "Prior period"},
                                     [{"account_code": self.party["account_number"], "debit": "600"},
                                      {"account_code": "531", "credit": "600"}], 1)
        report = self.report(carry_forward=False, print_date="06-12-2026")
        with self.pdf(report) as pdf:
            self.assertEqual(len(pdf), 1)
            text = pdf[0].get_text()
            for label in ("SYNTHETIC PRINT ONLY", "Beirut - MOF #123456", "Page", "06-12-2026",
                          "From 01/03/2026", "To 31/03/2026", "Account No", "Curr", "Description",
                          "USD", "LBP", "Balance Dr", "Balance Cr", "37,037,036.76", "3,314,814,790,020"):
                self.assertIn(label, text)
            self.assertNotIn("37,037,636.76", text)
            self.assertNotIn("first column repeated", text)

    def test_show_columns_keep_both_currencies_and_split_totals(self):
        original = self.report(carry_forward=False)["sections"][0]
        section = report_export.classic_trial_columns(original, currency_labels=True)
        self.assertEqual(section["headers"], ["Account No", "Curr", "Description", "Debit USD", "Credit USD",
                         "Balance Dr USD", "Balance Cr USD", "Debit LBP", "Credit LBP", "Balance LBP"])
        self.assertEqual(section["rows"][0][:2], [self.party["account_number"], "USD"])
        self.assertEqual(section["rows"][-1][5:7], [Decimal("0.03"), Decimal("0.03")])
        self.assertEqual(len(original["headers"]), 8)

    def test_all_figures_and_closing_totals_remain_in_pdf(self):
        report = self.report(True)
        with self.pdf(report) as pdf:
            text = pdf[0].get_text()
            section = report['sections'][0]
            start = section['print_text_columns']
            lbp_group = next(g for g in section['print_currency_groups'] if g['label'] == 'LBP')
            lbp_range = range(lbp_group['start'], lbp_group['start'] + lbp_group['count'])
            for row in section['rows']:
                for column, value in enumerate(row[start:], start):
                    if column in lbp_range and value != '':
                        self.assertIn(f'{value:,.2f}', text)
                    elif value:
                        self.assertIn(report_export._cell_text(value), text)
            self.assertIn('TOTAL / CLOSING BALANCE', text)

    def test_long_statement_paginates_vertically_without_losing_a_transaction(self):
        self.transactions(150, start=6)
        with self.pdf(self.report(True)) as pdf:
            self.assertGreater(len(pdf), 1)
            full_text = '\n'.join(page.get_text() for page in pdf)
            self.assertNotIn('first column repeated', full_text)
            for index in range(156):
                self.assertEqual(full_text.count(f'PRINT-{index:05}'), 1)
            for page in pdf:
                text = page.get_text()
                self.assertIn('USD', text)
                self.assertIn('LBP', text)
                self.assertIn(self.party['account_number'], text)
            self.assertIn('TOTAL / CLOSING BALANCE', pdf[-1].get_text())

    def test_excel_print_fits_page_width_and_keeps_numeric_cells(self):
        for detailed in (False, True):
            report = self.report(detailed)
            path = self.root / f'excel-{detailed}.xlsx'
            report_export.export_sections_excel(path, report['title'], report['meta'], report['sections'])
            sheet = load_workbook(path, data_only=True).active
            self.assertEqual(sheet.page_setup.fitToWidth, 1)
            self.assertEqual(sheet.page_setup.fitToHeight, 0)
            self.assertEqual(sheet.page_setup.orientation, 'landscape')
            self.assertTrue(sheet.sheet_properties.pageSetUpPr.fitToPage)
            self.assertTrue(sheet.print_area)
            values = [cell.value for row in sheet for cell in row]
            self.assertIn(12345678.90 if detailed else 37037036.76, values)

    def test_single_currency_and_balance_columns_keep_all_output(self):
        for options in ({'second_column': 'none'}, {'balance_format': True}, {'carry_forward': False}):
            with self.subTest(options=options):
                with self.pdf(self.report(**options)) as pdf:
                    self.assertEqual(len(pdf), 1)
                    self.assertIn('GRAND TOTAL', pdf[0].get_text())
                    self.assertNotIn('first column repeated', pdf[0].get_text())


if __name__ == '__main__':
    unittest.main()
