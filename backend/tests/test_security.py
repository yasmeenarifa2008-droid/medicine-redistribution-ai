import unittest

from app.security import hash_password, verify_password


class PasswordHashTests(unittest.TestCase):
    def test_password_hash_is_salted_and_verifiable(self):
        first_hash = hash_password("demo-password-123")
        second_hash = hash_password("demo-password-123")

        self.assertNotEqual(first_hash, second_hash)
        self.assertTrue(verify_password("demo-password-123", first_hash))
        self.assertFalse(verify_password("wrong-password", first_hash))
        self.assertFalse(verify_password("demo-password-123", None))


if __name__ == "__main__":
    unittest.main()
