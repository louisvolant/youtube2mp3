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

    def test_main_accepts_multiple_ids_with_dash_v_and_flag_n(self):
        calls = []

        def fake_download(video_ref, **kwargs):
            calls.append((video_ref, kwargs))
            return f"{video_ref}.mp3"

        with mock.patch.object(y, "get_shared_cookiejar", return_value=None):
            with mock.patch.object(y, "download_youtube_audio", fake_download):
                y.main(["-v", "id1,id2,id3;id4", "-n"])

        self.assertEqual(len(calls), 4)
        downloaded_ids = [c[0] for c in calls]
        self.assertEqual(set(downloaded_ids), {"id1", "id2", "id3", "id4"})
        for _, kwargs in calls:
            self.assertTrue(kwargs.get("add_account_name"))

    def test_main_accepts_positional_multiple_ids_with_flag_n(self):
        calls = []

        def fake_download(video_ref, **kwargs):
            calls.append((video_ref, kwargs))
            return f"{video_ref}.mp3"

        with mock.patch.object(y, "get_shared_cookiejar", return_value=None):
            with mock.patch.object(y, "download_youtube_audio", fake_download):
                y.main(["id1,id2,id3;id4", "-n"])

        self.assertEqual(len(calls), 4)
        downloaded_ids = [c[0] for c in calls]
        self.assertEqual(set(downloaded_ids), {"id1", "id2", "id3", "id4"})
        for _, kwargs in calls:
            self.assertTrue(kwargs.get("add_account_name"))

    def test_main_accepts_invert_flag(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        with mock.patch.object(y, "download_youtube_audio", fake_download):
            y.main(["-v", "lzjuW73W644", "-i"])

        self.assertEqual(captured["video_ref"], "lzjuW73W644")
        self.assertTrue(captured["invert"])

    def test_main_accepts_long_invert_flag(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        with mock.patch.object(y, "download_youtube_audio", fake_download):
            y.main(["-v", "lzjuW73W644", "--invert"])

        self.assertEqual(captured["video_ref"], "lzjuW73W644")
        self.assertTrue(captured["invert"])

    def test_main_does_not_load_cookies_by_default(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        with mock.patch.object(y, "get_shared_cookiejar") as mock_cookies:
            with mock.patch.object(y, "download_youtube_audio", fake_download):
                y.main(["-v", "lzjuW73W644"])

        mock_cookies.assert_not_called()
        self.assertIsNone(captured.get("cookies_from_browser"))
        self.assertIsNone(captured.get("cookiejar"))

    def test_main_accepts_bare_cookies_flag_defaults_to_chrome(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        fake_jar = mock.MagicMock()
        with mock.patch.object(y, "get_shared_cookiejar", return_value=fake_jar) as mock_cookies:
            with mock.patch.object(y, "download_youtube_audio", fake_download):
                y.main(["-v", "lzjuW73W644", "-c"])

        mock_cookies.assert_called_once_with("chrome")
        self.assertEqual(captured.get("cookies_from_browser"), "chrome")
        self.assertEqual(captured.get("cookiejar"), fake_jar)

    def test_main_accepts_cookies_flag_with_browser_name(self):
        captured = {}

        def fake_download(video_ref, **kwargs):
            captured["video_ref"] = video_ref
            captured.update(kwargs)

        fake_jar = mock.MagicMock()
        with mock.patch.object(y, "get_shared_cookiejar", return_value=fake_jar) as mock_cookies:
            with mock.patch.object(y, "download_youtube_audio", fake_download):
                y.main(["-v", "lzjuW73W644", "--cookies-from-browser", "firefox"])

        mock_cookies.assert_called_once_with("firefox")
        self.assertEqual(captured.get("cookies_from_browser"), "firefox")
        self.assertEqual(captured.get("cookiejar"), fake_jar)


class InvertTitleTests(unittest.TestCase):
    def test_invert_title_parts_swaps_around_spaced_dash(self):
        self.assertEqual(
            y.invert_title_parts("ODNOGO ULTRAFUNK - VaporVice, SVBE"),
            "VaporVice, SVBE - ODNOGO ULTRAFUNK",
        )

    def test_invert_title_parts_preserves_hyphenated_words_when_spaced_dash_present(self):
        self.assertEqual(
            y.invert_title_parts("Lo-Fi Beats - Some Artist"),
            "Some Artist - Lo-Fi Beats",
        )

    def test_build_output_path_with_invert_true(self):
        info = {"title": "ODNOGO ULTRAFUNK - VaporVice, SVBE"}
        self.assertEqual(
            y.build_output_path(info, invert=True),
            "VaporVice, SVBE - ODNOGO ULTRAFUNK.mp3",
        )

    def test_build_output_path_with_invert_false(self):
        info = {"title": "ODNOGO ULTRAFUNK - VaporVice, SVBE"}
        self.assertEqual(
            y.build_output_path(info, invert=False),
            "ODNOGO ULTRAFUNK - VaporVice, SVBE.mp3",
        )


class ExtractTargetsTests(unittest.TestCase):
    def test_splits_comma_and_semicolon(self):
        targets = y.extract_targets("id1,id2,id3;id4")
        self.assertEqual(targets, ["id1", "id2", "id3", "id4"])

    def test_handles_whitespace_and_quotes(self):
        targets = y.extract_targets('"id1", "id2" ; \'id3\'')
        self.assertEqual(targets, ["id1", "id2", "id3"])

    def test_deduplicates_and_preserves_order(self):
        targets = y.extract_targets("id1,id2,id1;id3")
        self.assertEqual(targets, ["id1", "id2", "id3"])

    def test_handles_list_of_strings(self):
        targets = y.extract_targets(["id1,id2", "id3;id4"])
        self.assertEqual(targets, ["id1", "id2", "id3", "id4"])


if __name__ == "__main__":
    unittest.main()
