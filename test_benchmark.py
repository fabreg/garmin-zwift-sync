import unittest

from benchmark import order_sources
from test_fitmerge import fixture


class BenchmarkTests(unittest.TestCase):
    def test_both_argument_orders(self):
        g, z = fixture(), fixture(virtual=True)
        self.assertEqual(order_sources(g,z),(g,z))
        self.assertEqual(order_sources(z,g),(g,z))

    def test_duplicate_source(self):
        g = fixture()
        with self.assertRaisesRegex(ValueError,'same source'):
            order_sources(g,g)


if __name__ == '__main__':
    unittest.main()
