from PyQt6.QtCore import QDate, QDateTime, QLocale, Qt

from tarot_canvas.ui.strings import DATES

RELATIVE_DATE_DAYS = 30
SECONDS_PER_DAY = 24 * 60 * 60

WEEKDAY_PATTERNS = ("dddd, ", ", dddd", "dddd ", " dddd", "dddd")


def _without_weekday(pattern: str) -> str:
    for weekday in WEEKDAY_PATTERNS:
        pattern = pattern.replace(weekday, "")
    return pattern


def format_qdate(date):
    """`date` in the system locale's long form, without the weekday."""
    locale = QLocale.system()
    pattern = _without_weekday(locale.dateFormat(QLocale.FormatType.LongFormat))

    return locale.toString(date, pattern.strip())


def format_qdatetime(datetime: QDateTime, locale: QLocale | None = None) -> str:
    """`datetime` as the locale's long date, without the weekday, then its short time

    The locale is the system's unless one is given.
    """
    locale = QLocale.system() if locale is None else locale
    date_pattern = _without_weekday(locale.dateFormat(QLocale.FormatType.LongFormat)).strip()
    date = locale.toString(datetime.date(), date_pattern)
    time = locale.toString(datetime.time(), QLocale.FormatType.ShortFormat)
    return f"{date} {time}"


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
