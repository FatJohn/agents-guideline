import unittest


class CiRedProbe(unittest.TestCase):
    def test_ci_turns_red(self) -> None:
        self.fail("deliberate failure to show that the check turns red")
