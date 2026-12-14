import pytest
from PyQt6.QtCore import QDate, QDateTime, QLocale, QTime

from tarot_canvas.ui.dates import (
    RELATIVE_DATE_DAYS,
    format_date,
    format_qdate,
    format_qdatetime,
    format_recent,
    relative_date,
    relative_date_from_iso,
    relative_date_from_timestamp,
)

TODAY = QDate(2026, 9, 21)


@pytest.mark.parametrize(
    ("days_ago", "expected"),
    [
        (0, "Today"),
        (1, "Yesterday"),
        (2, "2 days ago"),
        (6, "6 days ago"),
        (7, "1 week ago"),
        (13, "1 week ago"),
        (14, "2 weeks ago"),
        (29, "4 weeks ago"),
    ],
)
def test_the_ladder_reads_the_way_the_about_dialog_always_did(qtbot, days_ago, expected):
    assert relative_date(TODAY.addDays(-days_ago), TODAY) == expected


def test_an_old_date_stops_saying_ago_and_shows_itself(qtbot):
    old = TODAY.addDays(-RELATIVE_DATE_DAYS)

    assert relative_date(old, TODAY) == format_qdate(old)


def test_a_date_in_the_future_shows_itself_rather_than_a_negative_age(qtbot):
    ahead = TODAY.addDays(3)

    assert relative_date(ahead, TODAY) == format_qdate(ahead)


def test_a_string_that_is_not_a_date_comes_back_unchanged(qtbot):
    assert relative_date_from_iso("sometime", TODAY) == "sometime"
    assert format_date("sometime") == "sometime"


def test_an_iso_date_goes_through_the_same_ladder(qtbot):
    assert relative_date_from_iso("2026-09-20", TODAY) == "Yesterday"


def test_a_file_time_goes_through_the_same_ladder(qtbot):
    yesterday = QDateTime(TODAY.addDays(-1).startOfDay()).toSecsSinceEpoch()

    assert relative_date_from_timestamp(yesterday, TODAY) == "Yesterday"


def test_an_iso_string_and_its_qdate_render_identically(qtbot):
    assert format_date("2020-01-15") == format_qdate(QDate(2020, 1, 15))


def test_the_weekday_is_stripped_from_whatever_the_locale_offers(qtbot):
    from PyQt6.QtCore import QLocale

    locale = QLocale.system()
    full = locale.toString(QDate(2020, 1, 15), QLocale.FormatType.LongFormat)
    weekday = locale.dayName(QDate(2020, 1, 15).dayOfWeek())

    rendered = format_qdate(QDate(2020, 1, 15))

    assert weekday not in rendered
    assert len(rendered) <= len(full)


MOMENT = QDateTime(TODAY, QTime(15, 42, 37))


@pytest.mark.parametrize("name", ["en_US", "de_DE", "ja_JP"])
def test_a_moment_reads_without_its_weekday_seconds_zone_or_a_dot(qtbot, name):
    locale = QLocale(name)
    text = format_qdatetime(MOMENT, locale)

    assert locale.monthName(TODAY.month()) in text or str(TODAY.month()) in text
    assert "42" in text
    assert "37" not in text
    assert locale.dayName(TODAY.dayOfWeek()) not in text
    zone = locale.toString(MOMENT, "tttt")
    assert zone
    assert zone not in text
    assert "·" not in text


def test_a_moment_keeps_the_locales_own_order_and_words(qtbot):
    assert format_qdatetime(MOMENT, QLocale("de_DE")) == "21. September 2026 15:42"
    assert format_qdatetime(MOMENT, QLocale("ja_JP")) == "2026年9月21日15時42分"


def test_seconds_go_with_their_unit_and_a_shared_one_stays(qtbot):
    # 's' marks the seconds alone; 'ч'. the whole time
    assert format_qdatetime(MOMENT, QLocale("fr_CA")).endswith("15 h 42 min")
    assert format_qdatetime(MOMENT, QLocale("bg_BG")).endswith("15:42 ч.")


def test_a_moment_is_written_in_the_system_locale_by_default(qtbot):
    assert format_qdatetime(MOMENT) == format_qdatetime(MOMENT, QLocale.system())


def test_within_a_day_a_moment_reads_as_its_time_alone(qtbot):
    now = QDateTime(QDate(2026, 11, 11), QTime(12, 0))
    moment = QDateTime(QDate(2026, 11, 10), QTime(12, 30))
    time = QLocale.system().toString(moment.time(), QLocale.FormatType.ShortFormat)
    assert format_recent(moment, now) == time


def test_a_day_or_more_ago_a_moment_reads_as_its_date_alone(qtbot):
    now = QDateTime(QDate(2026, 11, 11), QTime(12, 0))
    moment = QDateTime(QDate(2026, 11, 10), QTime(11, 59))
    assert format_recent(moment, now) == format_qdate(moment.date())


def test_a_moment_in_the_future_reads_as_its_date(qtbot):
    now = QDateTime(QDate(2026, 11, 11), QTime(12, 0))
    moment = QDateTime(QDate(2026, 11, 11), QTime(13, 0))
    assert format_recent(moment, now) == format_qdate(moment.date())
