"""A passing problem at GitHub must not fail a publish, but a lasting one must."""

import subprocess
import unittest
from unittest import mock

from boxbox import laps


class Clone(unittest.TestCase):
    def test_a_failed_clone_is_tried_again(self):
        failure = subprocess.CalledProcessError(128, "git")
        with mock.patch.object(laps, "git", side_effect=[failure, ""]) as git:
            with mock.patch.object(laps.time, "sleep"):
                laps.clone("https://example.invalid/x.git", "folder")
        self.assertEqual(git.call_count, 2)

    def test_it_gives_up_after_the_last_attempt(self):
        failure = subprocess.CalledProcessError(128, "git")
        with mock.patch.object(laps, "git", side_effect=failure) as git:
            with mock.patch.object(laps.time, "sleep"):
                with self.assertRaises(subprocess.CalledProcessError):
                    laps.clone("https://example.invalid/x.git", "folder")
        self.assertEqual(git.call_count, laps.CLONE_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
