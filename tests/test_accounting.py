import unittest
from decimal import Decimal

from onchain_accounting.accounting import token_amount


class TokenAmountTests(unittest.TestCase):
    def test_weth_amount(self):
        self.assertEqual(token_amount("1000000000000000000", 18), Decimal("1"))

    def test_usdc_amount(self):
        self.assertEqual(token_amount("1234567", 6), Decimal("1.234567"))

    def test_zero_decimals(self):
        self.assertEqual(token_amount("42", 0), Decimal("42"))


if __name__ == "__main__":
    unittest.main()