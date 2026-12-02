from ytd.selftest import find_problems, missing_encoders, parse_encoders, try_convert, try_history
from ytd.core.binaries import ffmpeg_path

SAMPLE = """\
Encoders:
 V..... = Video
 A..... = Audio
 ------
 V....D libx264              libx264 H.264 / AVC (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
 A....D libmp3lame           libmp3lame MP3 (MPEG audio layer 3)
"""


def test_parse_encoders_reads_names_and_skips_the_legend():
    assert parse_encoders(SAMPLE) == {"libx264", "aac", "libmp3lame"}


def test_parse_encoders_survives_garbage():
    assert parse_encoders("") == set()
    assert parse_encoders("something odd\nhere") == set()


def test_the_bundled_ffmpeg_can_encode_every_format_we_offer():
    assert missing_encoders(ffmpeg_path()) == set()


def test_a_missing_ffmpeg_reports_everything_as_missing():
    assert "libx264" in missing_encoders("/definitely/not/ffmpeg")


def test_self_test_passes_in_the_dev_environment():
    assert find_problems() == []


def test_a_real_tiny_conversion_works():
    assert try_convert() is None


def test_history_can_record_and_follow_a_moved_file():
    assert try_history() is None
