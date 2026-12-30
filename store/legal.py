from datetime import date, timedelta

TERMS_VERSION = "1"
TERMS_UPDATED_ON = date(2026, 12, 30)

SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60


def describe_duration(duration: timedelta) -> str:
    total_minutes = int(duration.total_seconds()) // SECONDS_PER_MINUTE
    hours, minutes = divmod(total_minutes, MINUTES_PER_HOUR)
    parts = [_count(hours, "hora"), _count(minutes, "minuto")]

    return " e ".join(part for part in parts if part)


def _count(amount: int, unit: str) -> str:
    if amount == 0:
        return ""

    return f"{amount} {unit}" if amount == 1 else f"{amount} {unit}s"
