import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import nanza_paths
from openpyxl import load_workbook
from report_export import export_sections_excel


class LbpReportExportTests(unittest.TestCase):
    def test_lbp_amounts_keep_numeric_cells_and_two_decimal_places(self):
        amounts = [Decimal("1234567.00"), Decimal("125.50"), Decimal("0.00"),
                   Decimal("-125.50")]
        section = {
            "heading": "Trial balance",
            "headers": ["Account", "Movement (LBP)"],
            "rows": [["401", amount] for amount in amounts],
            "total_rows": [3],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.xlsx"
            export_sections_excel(path, "Trial Balance", [], [section])
            workbook = load_workbook(path)
            try:
                cells = [row[1] for row in workbook.active.iter_rows()
                         if row[0].value == "401"]
                self.assertEqual([cell.data_type for cell in cells], ["n"] * 4)
                self.assertEqual([Decimal(str(cell.value)) for cell in cells], amounts)
                self.assertEqual(
                    [cell.number_format for cell in cells],
                    ["#,##0.00"] * 4,
                )
                self.assertEqual(sum(Decimal(str(cell.value)) for cell in cells),
                                 Decimal("1234567.00"))
            finally:
                workbook.close()

    def test_equal_debit_and_credit_remain_visible_with_zero_closing(self):
        from unittest.mock import Mock, patch
        from ledger_reports import build_account_report

        db = Mock()
        db.currency_codes.return_value = ["USD", "LBP"]
        db.settings.return_value = {}
        supplier = {"code": "401", "name_en": "Test supplier", "account_currency": "USD"}
        entries = [
            {**supplier, "iso_date": "2025-01-05",
             "signed": {"USD": Decimal("-1000"), "LBP": Decimal("-89500000")}},
            {**supplier, "iso_date": "2025-01-20",
             "signed": {"USD": Decimal("1000"), "LBP": Decimal("89500000")}},
        ]
        for start, expected in [
            ("2025-01-05", (0, 1000, 1000, 0, 0, 89500000, 89500000, 0)),
            ("2025-01-20", (-1000, 1000, 0, 0, -89500000, 89500000, 0, 0)),
        ]:
            with self.subTest(start=start), patch("ledger_reports._load_lines", return_value=entries):
                result = build_account_report(db, {
                    "date_from": start, "date_to": "2025-01-20",
                    "first_column": "USD", "second_column": "LBP", "carry_forward": True,
                })
                self.assertEqual(tuple(result["sections"][0]["rows"][0][2:]), expected)

    def test_lbp_formats_in_report_view_and_pdf(self):
        from pypdf import PdfReader
        from report_export import export_sections_pdf, format_lbp_amount

        amounts = [Decimal("1234567"), Decimal("125.5"), Decimal("0"), Decimal("-12.5")]
        expected = ["1,234,567.00", "125.50", "0.00", "-12.50"]
        self.assertEqual([format_lbp_amount(value) for value in amounts], expected)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.pdf"
            section = {
                "heading": "Trial balance",
                "headers": ["Account", "Movement (LBP)"],
                "rows": [["401", value] for value in amounts],
            }
            export_sections_pdf(path, "Trial Balance", [], [section])
            text = "".join(page.extract_text() for page in PdfReader(path).pages)
            for value in expected:
                self.assertIn(value, text)
