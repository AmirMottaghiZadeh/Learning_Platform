from pathlib import Path
import tempfile
from zipfile import ZipFile

from django.test import SimpleTestCase

from apps.ai_lab.management.commands.evaluate_clinical_bank import extract_doses, fact_terms, read_xlsx_rows


class ClinicalBankHelpersTests(SimpleTestCase):
    def test_persian_digits_and_units_are_normalized_to_english_doses(self):
        doses = extract_doses("دوز ۵۰۰ میلی‌گرم روزانه و ۲.۵ میلی گرم دیگر", "20 mg once daily")
        self.assertIn("500 mg", doses)
        self.assertIn("2.5 mg", doses)
        self.assertIn("20 mg", doses)

    def test_fact_terms_drop_stop_words(self):
        terms = fact_terms("First-line treatment with penicillin V for 10 days", limit=4)
        self.assertIn("penicillin", terms)
        self.assertNotIn("with", terms)

    def test_xlsx_reader_parses_inline_strings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bank.xlsx"
            with ZipFile(path, "w") as archive:
                archive.writestr("xl/workbook.xml",
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="s" sheetId="1" r:id="rId1"/></sheets></workbook>')
                archive.writestr("xl/_rels/workbook.xml.rels",
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
                archive.writestr("xl/worksheets/sheet1.xml",
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    '<row r="1"><c r="A1" t="inlineStr"><is><t>id</t></is></c><c r="B1" t="inlineStr"><is><t>question</t></is></c></row>'
                    '<row r="2"><c r="A2" t="inlineStr"><is><t>Q1</t></is></c><c r="B2" t="inlineStr"><is><t>پرسش</t></is></c></row>'
                    '</sheetData></worksheet>')
            rows = read_xlsx_rows(path)
        self.assertEqual(rows, [{"id": "Q1", "question": "پرسش"}])
