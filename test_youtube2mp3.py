"""Tests for youtube2mp3 argument handling."""

import unittest
from unittest import mock

import youtube2mp3 as y


class NormalizeDashedValuesTests(unittest.TestCase):
    def test_dashed_video_id_is_merged_into_option(self):
        args = ["-v", "-c9NX1NCp1s", "-n"]
        self.assertEqual(
            y._normalize_dashed_values(args),
            ["-v=-c9NX1NCp1s", "-n"],
        )

    def test_long_option_with_dashed_value_is_merged(self):
        args = ["--video_id", "-c9NX1NCp1s"]
        self.assertEqual(
            y._normalize_dashed_values(args),
            ["--video_id=-c9NX1NCp1s"],
        )

    def test_dashed_artist_is_merged(self):
        args = ["-v", "lzjuW73W644", "-a", "-Some Artist"]
        self.assertEqual(
            y._normalize_dashed_values(args),
            ["-v", "lzjuW73W644", "-a=-Some Artist"],
        )

    def test_normal_values_are_left_untouched(self):
        args = ["-v", "lzjuW73W644", "-n", "-q", "192K"]
        self.assertEqual(y._normalize_dashed_values(args), args)

    def test_real_flags_are_not_consumed_as_values(self):
        args = ["-v", "-b"]
        self.assertEqual(y._normalize_dashed_values(args), args)


class MainArgumentParsingTests(unittest.TestCase):
    def test_main_accepts_video_id_starting_with_dash(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        with mock.patch.object(y, "download_youtube_audio", fake_download):
            y.main(["-v", "-c9NX1NCp1s", "-n"])

        self.assertEqual(captured["video_ref"], "-c9NX1NCp1s")
        self.assertTrue(captured["add_account_name"])


if __name__ == "__main__":
    unittest.main()
