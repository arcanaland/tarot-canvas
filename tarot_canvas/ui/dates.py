import re

from PyQt6.QtCore import QDate, QDateTime, QLocale, Qt

from tarot_canvas.ui.strings import DATES

RELATIVE_DATE_DAYS = 30
SECONDS_PER_DAY = 24 * 60 * 60

WEEKDAY_PATTERNS = ("dddd, ", ", dddd", "dddd ", " dddd", "dddd")

# A pattern's quoted literals, which hold text rather than fields
QUOTED = re.compile(r"('[^']*')")
# Seconds set off by a space with a quoted unit after them, as ss 's' in Canadian French
SECONDS_WITH_QUOTED_UNIT = re.compile(r"\s+s{1,2}\s?'[^']*'")
# Seconds written with a unit after them, as 秒, 초 or วินาที, go with it and the space before
SECONDS_WITH_UNIT = re.compile(r"\s*s{1,2}\s?[^\x00-\x7f\s']+")
# Otherwise with the separator before them, as the : in h:mm:ss
SECONDS = re.compile(r"[^A-Za-z\s']?s{1,2}(?![A-Za-z])")
# With what sets it off: the space, a comma or brackets
TIME_ZONE = re.compile(r"[\s,(\[]*t+[)\]]?")
SPACES = re.compile(r"(\s)\s+")


def _without_weekday(pattern: str) -> str:
    for weekday in WEEKDAY_PATTERNS:
        pattern = pattern.replace(weekday, "")
    return pattern


def _without_seconds_or_zone(pattern: str) -> str:
    """pattern with no seconds and no time zone, its quoted literals untouched"""
    parts = QUOTED.split(SECONDS_WITH_QUOTED_UNIT.sub("", pattern))
    for number in range(0, len(parts), 2):
        part = SECONDS.sub("", SECONDS_WITH_UNIT.sub("", parts[number]))
        parts[number] = SPACES.sub(r"\1", TIME_ZONE.sub("", part))
    return "".join(parts).strip()


def format_qdate(date):
    """`date` in the system locale's long form, without the weekday."""
    locale = QLocale.system()
    pattern = _without_weekday(locale.dateFormat(QLocale.FormatType.LongFormat))

    return locale.toString(date, pattern.strip())


def format_qdatetime(datetime: QDateTime, locale: QLocale | None = None) -> str:
    """`datetime` in the locale's long form, without the weekday, the seconds or the time zone

    The locale is the system's unless one is given.
    """
    locale = QLocale.system() if locale is None else locale
    pattern = locale.dateTimeFormat(QLocale.FormatType.LongFormat)
    return locale.toString(datetime, _without_seconds_or_zone(_without_weekday(pattern)))


def format_recent(datetime, now=None):
    """`datetime`'s time in the locale's short form within a day of now, else its date."""
    now = QDateTime.currentDateTime() if now is None else now
    if 0 <= datetime.secsTo(now) < SECONDS_PER_DAY:
        return QLocale.system().toString(datetime.time(), QLocale.FormatType.ShortFormat)
    return format_qdate(datetime.date())


def format_month(date):
    """`date`'s month and year in the system locale"""
    return QLocale.system().toString(date, "MMMM yyyy")


def format_date(text):
    """An ISO date in the system locale's long form, or `text` if it isn't one."""
    date = QDate.fromString(text, Qt.DateFormat.ISODate)

    if not date.isValid():
        return text

    return format_qdate(date) or text


def relative_date(date, today=None):
    """How long ago `date` was, or the date itself once that stops being useful."""
    days = date.daysTo(QDate.currentDate() if today is None else today)

    if days < 0 or days >= RELATIVE_DATE_DAYS:
        return format_qdate(date)
    if days == 0:
        return DATES["today"]
    if days == 1:
        return DATES["yesterday"]
    if days < 7:
        return DATES["days_ago"].format(days=days)

    weeks = days // 7
    return DATES["week_ago"] if weeks == 1 else DATES["weeks_ago"].format(weeks=weeks)


def relative_date_from_iso(iso, today=None):
    """`relative_date` for an ISO string, which is returned unchanged if it isn't one."""
    date = QDate.fromString(iso, Qt.DateFormat.ISODate)

    if not date.isValid():
        return iso

    return relative_date(date, today)


def relative_date_from_timestamp(seconds, today=None):
    """`relative_date` for a file's modification time."""
    return relative_date(QDateTime.fromSecsSinceEpoch(int(seconds)).date(), today)
