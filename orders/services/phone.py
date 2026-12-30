import re

COUNTRY_CODE = "55"
NATIONAL_LENGTH = 11
AREA_CODE = r"(?:1[1-9]|2[12478]|3[1-578]|4[1-9]|5[1345]|6[1-9]|7[134579]|8[1-9]|9[1-9])"
MOBILE_PATTERN = re.compile(rf"{AREA_CODE}9[0-9]{{8}}")


class InvalidPhone(ValueError):
    pass


def normalize_mobile(raw: str) -> str:
    national = _without_country_code(re.sub(r"[^0-9]", "", raw).lstrip("0"))

    if not MOBILE_PATTERN.fullmatch(national):
        raise InvalidPhone(raw)

    return COUNTRY_CODE + national


def _without_country_code(digits: str) -> str:
    if len(digits) > NATIONAL_LENGTH and digits.startswith(COUNTRY_CODE):
        return digits.removeprefix(COUNTRY_CODE).lstrip("0")

    return digits
