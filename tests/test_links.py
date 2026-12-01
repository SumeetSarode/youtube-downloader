import pytest

from ytd.core.links import LinkHint, link_hint


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        # plain videos: never a playlist, so no prompt and no extra lookup
        ("https://www.youtube.com/watch?v=abc123", LinkHint(False, True)),
        ("https://youtu.be/abc123", LinkHint(False, True)),
        ("https://www.youtube.com/shorts/abc123", LinkHint(False, True)),
        # a video that is inside a playlist: all three choices make sense
        ("https://www.youtube.com/watch?v=abc123&list=PL1", LinkHint(True, True)),
        ("https://youtu.be/abc123?list=PL1", LinkHint(True, True)),
        ("https://music.youtube.com/watch?v=abc&list=PL1", LinkHint(True, True)),
        # a bare playlist: there is no "just this video"
        ("https://www.youtube.com/playlist?list=PL1", LinkHint(True, False)),
        ("https://www.youtube.com/playlist/?list=PL1", LinkHint(True, False)),
        ("https://m.youtube.com/playlist?list=PL1", LinkHint(True, False)),
        # empty list= is not a playlist
        ("https://www.youtube.com/watch?v=abc&list=", LinkHint(False, True)),
        # other sites and junk are left alone
        ("https://vimeo.com/123?list=1", LinkHint(False, False)),
        ("https://notyoutube.com/watch?v=1&list=2", LinkHint(False, False)),
        ("https://evil.com/?u=youtube.com&list=1", LinkHint(False, False)),
        ("not a url", LinkHint(False, False)),
        ("", LinkHint(False, False)),
    ],
)
def test_link_hint(url, expected):
    assert link_hint(url) == expected


def test_surrounding_whitespace_is_ignored():
    assert link_hint("  https://www.youtube.com/playlist?list=PL1\n").is_playlist
