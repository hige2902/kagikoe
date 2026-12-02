import unittest

from kagikoe import gui, speaker

FALLBACK = "\u53c2\u7167\u97f3\u58f0\u304c\u4f7f\u3048\u307e\u305b\u3093\u3002\u4eca\u307e\u3067\u306e\u58f0\u3067\u7d9a\u3051\u307e\u3059"


class MessageLengthTests(unittest.TestCase):
    def test_wait_messages_fit_the_lamp(self):
        for level, (color, message) in speaker._WAIT_MESSAGES.items():
            self.assertLessEqual(len(message), gui.MAX_CHARS, msg="level " + str(level))

    def test_fallback_message_fits_the_lamp(self):
        self.assertLessEqual(len(FALLBACK), gui.MAX_CHARS)
        with open(speaker.__file__, encoding="utf-8-sig") as f:
            self.assertIn(FALLBACK, f.read())


if __name__ == "__main__":
    unittest.main()
# END_OF_TEST_MSGFIT
