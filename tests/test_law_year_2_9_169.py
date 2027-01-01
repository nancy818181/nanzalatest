"""2.9.169 (owner): the law button only when a law came down, the year of "Load Lebanese Law", and the transport law that this button erased.
Expected: Decree 4021 - 450,000 a day until 21-10-2026, 689,419 from 22-10-2026; Decree 4506 - 3,000,000 for the spouse from 01-01-2027."""
import tests_setup  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import law_updates as law
import test_law_alert_2_9_165 as before


class WhatWaits(unittest.TestCase):
    def test_a_new_law_waits_until_the_list_is_opened(self):
        with tempfile.TemporaryDirectory() as folder:
            law.mark_seen(folder, 1, law.alerts(folder, 1, None)); self.assertEqual(law.alerts(folder, 1, None)["unread"], [])
            new = {**law.LAWS[-1], "id": "test-2027", "date": "2027-02-01", "values": {}, "status": "in_force"}
            with mock.patch.object(law, "current", return_value=([*law.LAWS, new], "2027-02-02")):
                found = law.alerts(folder, 1, None); self.assertEqual([item["id"] for item in found["unread"]], ["test-2027"])
                law.mark_seen(folder, 1, found); after = law.alerts(folder, 1, None)
                self.assertEqual(([item["id"] for item in after["unread"]], after["tell"]), (["test-2027"], False))  # told once, still on the button
                law.mark_opened(folder, 1); self.assertEqual(law.alerts(folder, 1, None)["unread"], [])


class ImpossibleVat(unittest.TestCase):
    """Invented invoice: the advanced reader takes a quantity of 9 for the VAT and the total; the first reading has the total 1,110.00."""

    def read(self, advanced, local):
        import neural_reader
        with mock.patch.object(neural_reader, "read", return_value=[{"texts": [], "scores": []}]), mock.patch.object(neural_reader, "reading_text", return_value="invoice"), \
                mock.patch("pdf_import._parse_invoice_text", side_effect=lambda *a: dict(advanced)), mock.patch("pdf_import._photo_reading_score", side_effect=lambda text: len(text)):
            return neural_reader.enhance("photo.jpg", local)

    def amounts(self, result): return [result.get(key) for key in ("subtotal", "vat", "total")]

    def test_a_vat_as_large_as_the_total_is_not_used(self):
        bad = {"subtotal": None, "vat": 9.0, "total": 9.0, "invoice_number": "", "text": "invoice"}
        result = self.read(bad, {"text": "", "total": 1110.0}); self.assertEqual(self.amounts(result), [None, None, 1110.0])
        self.assertTrue(any("impossible" in text for text in result["review_warnings"]))
        self.assertEqual(self.amounts(self.read(bad, {"text": ""})), [None, None, None])

    def test_a_correct_reading_stays(self):
        good = {"subtotal": 1000.0, "vat": 110.0, "total": 1110.0, "invoice_number": "", "text": "invoice"}
        self.assertEqual(self.amounts(self.read(good, {"text": "", "total": 9.0})), [1000.0, 110.0, 1110.0])


class AdvancedReaderFails(unittest.TestCase):
    """The advanced reader took too long on a photo: the built-in reader must still be asked (it was left out)."""

    def read(self, local, light):
        import light_reader
        import neural_reader
        import pdf_import
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup); photo = Path(folder.name) / "photo.jpg"; photo.write_bytes(b"x"); real = neural_reader.enhance
        asked = []

        def enhance(path, result, reader=None):
            asked.append(reader)
            return {**result, **light} if reader is light_reader else real(path, result)
        with mock.patch.object(neural_reader, "ready", return_value=True), mock.patch.object(neural_reader, "read", side_effect=neural_reader.NeuralReaderError("took too long")), \
                mock.patch.object(light_reader, "ready", return_value=True), mock.patch.object(neural_reader, "enhance", side_effect=enhance), \
                mock.patch.object(pdf_import, "_read_invoice_pdf_local", return_value=local):
            return pdf_import.read_invoice_pdf(photo), asked

    def test_the_built_in_reader_is_asked(self):
        result, asked = self.read({"text": ""}, {"total": 1110.0}); self.assertEqual((result["total"], len(asked)), (1110.0, 2)); self.assertNotIn("reader_failed", result)

    def test_impossible_amounts_are_left_empty(self):
        result, _asked = self.read({"text": "", "vat": 9.0, "total": 9.0}, {}); self.assertEqual((result["vat"], result["total"]), (None, None))


class AzureLink(unittest.TestCase):
    def test_the_connection_is_tested_without_sending_a_document(self):
        import io
        import azure_reader
        from urllib.error import HTTPError
        asked = []

        class Answer(io.BytesIO):
            status, headers = 200, {}

        def good(request, timeout=0): asked.append(request); return Answer(b"{}")

        def refused(request, timeout=0): raise HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b"{}"))
        address = "https://invented.cognitiveservices.azure.com"
        self.assertIn("Connected", azure_reader.test_connection(address + "/", "invented-key", good))
        self.assertEqual((asked[0].get_method(), asked[0].data), ("GET", None)); self.assertTrue(asked[0].full_url.startswith(address + "/documentintelligence/info?"))
        with self.assertRaisesRegex(azure_reader.AzureReaderError, "refused the key"): azure_reader.test_connection(address, "wrong", refused)
        with self.assertRaises(azure_reader.AzureReaderError): azure_reader.test_connection(address, "", good)


@unittest.skipUnless(before.HAVE_DISPLAY, "needs a display for the program window")
class InTheProgram(unittest.TestCase):
    setUp = before.LawButtonAndTransport.setUp
    old_transport = before.LawButtonAndTransport.old_transport

    def test_the_button_is_there_only_when_something_waits(self):
        app = self.app; nothing = {"missing": [], "new": [], "unread": [], "transport": "", "tell": False}
        app.show_law_button(nothing); app.update(); self.assertFalse(app.law_button.winfo_manager())
        app.show_law_button({**nothing, "transport": "11-2026"}); app.update(); self.assertEqual((app.law_button.cget("text"), bool(app.law_button.winfo_manager())), ("Transport 11-2026", True))
        app.show_law_button({**nothing, "unread": [law.LAWS[0]], "transport": "11-2026"}); self.assertEqual((app.law_button.cget("text"), app.law_button.cget("bg")), ("Law Update (1)", "#B42318"))

    def test_loading_the_law_keeps_the_transport_of_the_decree_and_the_typed_month(self):
        app = self.app; app.load_payroll_settings()
        item = law.transport_of_month("11-2026", "2800000")  # 2,800,000 / 4 = 700,000
        for period in law.periods_with(item, self.api.payroll_settings_list()): self.api.save_payroll_settings(period)
        app.apply_lebanese_payroll_rules(); self.assertEqual([m for m in self.messages if m[0] == "showerror"], [])
        days = {day: float(self.api.payroll_settings(day)["transport_daily_exempt"]) for day in ("2026-10-21", "2026-10-25", "2026-11-15")}
        self.assertEqual(days, {"2026-10-21": 450000, "2026-10-25": 689419, "2026-11-15": 700000})
        self.assertEqual(float(self.api.payroll_settings("2027-03-01")["family_allowance_spouse"]), 3000000)

    def test_the_year_follows_the_open_year(self):
        app = self.app
        for year, shown in ((2024, 2026), (2026, 2026), (2027, 2027), (2030, 2030)):
            app.current_fiscal_year = year; self.assertEqual(app.law_year(), shown)


if __name__ == "__main__": unittest.main()
