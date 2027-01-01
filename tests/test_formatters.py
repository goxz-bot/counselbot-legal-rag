import unittest

from backend.app.services.formatters import format_inr_lakh


class TestFormatters(unittest.TestCase):
    def test_format_inr_lakh_and_crore(self):
        self.assertEqual(format_inr_lakh(0.0), "INR 0.00 Lakh")
        self.assertEqual(format_inr_lakh(45.5), "INR 45.50 Lakh")
        self.assertEqual(format_inr_lakh(100.0), "INR 1.00 Cr")
        self.assertEqual(format_inr_lakh(250.0), "INR 2.50 Cr")

    def test_format_inr_lakh_rejects_negative(self):
        with self.assertRaises(ValueError):
            format_inr_lakh(-1.0)


if __name__ == "__main__":
    unittest.main()
