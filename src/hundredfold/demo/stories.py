"""Reads the city, the person and the hour out of the stories. Ported from the original experiment.

The gazetteer was written after reading these stories, so it fits them and nothing else.
"""

from __future__ import annotations

import re
import sys
import unicodedata

_CITIES = """Rotterdam Lagos Recife Lisbon Valparaíso Halifax Gdańsk Kisumu Kampala Caruaru Mombasa Duluth
Bergen Porto_Alegre Nairobi Mumbai Milwaukee Tucson Columbus Sacramento Belo_Horizonte Albuquerque Providence
Minneapolis Durban Johannesburg Belém Ulaanbaatar Bloemfontein Maseru Eldoret Winnipeg Dunedin Moncton Oruro
Whitehorse Kimberley Thunder_Bay Karaganda Leeds Vancouver Seattle Bogotá Mexico_City Chicago Singapore Toronto
Kyoto Quito Guadalajara São_Paulo New_Cascadia New_York_City Phoenix Portland Manila New_Orleans Cleveland Miami
Buenos_Aires Seville Barcelona Philadelphia Madrid Denver Wellington Bristol Curitiba Bishkek Dushanbe Osh
Tashkent Paramaribo Iqaluit Addis_Ababa Kyzylorda Tbilisi Banjarmasin Ouagadougou N’Djamena Nouakchott Accra
Chengdu Chennai Istanbul Osaka Honolulu Tehran Munich Kyiv London Amman Kathmandu Dublin Sapporo Malmö Baltimore
Hilo Turin Ullapool Cusco Murmansk Sylhet Tainan Dhaka Taipei Almaty Kingston Manaus Marseille Busan Shiraz
Ahmedabad Galway Bucharest Cardiff Houston Tromsø Reykjavík Anchorage Seoul Beirut Paris Dakar Melbourne Cairo
Stockholm Casablanca Auckland Helsinki Bengaluru Sofia Atlanta Jaipur Montréal Rio_de_Janeiro Belgrade Santiago
Oslo Tunis Warsaw Alexandria Prague Sydney Kano Oulu Regina Glasgow Darkhan Nukuʻalofa Dire_Dawa Bujumbura
Asunción Porto New_York""".split()
# Used only for the second set of lists, as in the original, so that earlier counts could not move.
_LATER = """La_Paz Kumasi Kabul San_Antonio Ho_Chi_Minh_City Budapest Kinshasa Canberra Colombo Hamburg Tampere
Ankara Isfahan Kraków Naples Cebu Lima Antofagasta Umeå Apia Detroit Algiers Rome Jakarta Hanoi Kochi Hong_Kong
Edinburgh Delhi Shanghai Muscat Tokyo""".split()


def _any_of(names: list[str]) -> re.Pattern[str]:
    longest_first = sorted((re.escape(n.replace("_", " ")) for n in names), key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(longest_first) + r")\b")


_CITY, _LATER_CITY = _any_of(_CITIES), _any_of(_LATER)
# Cities that are also names of people count only after a preposition or before a word for a home.
_ALSO_PEOPLE = set(
    "Albuquerque Sofia Regina Santiago London Sydney Phoenix Kingston Paris Florence Alexandria Kimberley".split()
)
_BEFORE = re.compile(r"\b(?:in|em|of|over|across|outside|to|from|the) $", re.IGNORECASE)
_AFTER = re.compile(r" (?:flat|apartment|kitchen|tower|home)")
_SPELLINGS = {
    "Montreal": "Montréal",
    "Roterdã": "Rotterdam",
    "Lisboa": "Lisbon",
    "N'Djamena": "N’Djamena",
    "Reykjavik": "Reykjavík",
}


def city(text: str, later: bool = False) -> str | None:
    """The first known city in the story."""
    for old, new in _SPELLINGS.items():
        text = text.replace(old, new)
    if "Lagos-Rotterdam" in text:
        return "Lagos-Rotterdam"
    for m in _CITY.finditer(text):
        if m[1] in _ALSO_PEOPLE and not _BEFORE.search(text[: m.start()]) and not _AFTER.match(text[m.end() :]):
            continue
        return "New York" if m[1] == "New York City" else m[1]
    found = _LATER_CITY.search(text) if later else None
    return found[1] if found else None


_UPPER = "".join(c for c in map(chr, range(sys.maxunicode + 1)) if unicodedata.category(c) == "Lu")
_WORD = rf"[{_UPPER}](?:[^\W\d_]|[’'ʻ])+"
_NAME = re.compile(rf"{_WORD}(?:[- ]{_WORD})+")
_NOT_A_NAME = re.compile(r"(On|At|Every|By|In|March|April|May|June|July|Tuesday|Monday|The|When|Before|Na|Às|Em|No)\b")


def person(text: str) -> str | None:
    """The first full name, as written."""
    for name in _NAME.findall(text):
        name = re.sub(r"^(At|On|Every|By|When|As)\s", "", name)
        if not _NOT_A_NAME.match(name):
            return re.sub(r"[’']s$", "", name) or None
    return None


def first_name(text: str) -> str | None:
    name = person(text)
    return name.split(" ")[0] if name else None


_HOURS = "one two three four five six seven eight nine ten eleven twelve".split()
_MINUTES = {"fifteen": "15", "twenty": "20", "thirty": "30", "forty": "40", "forty-five": "45"}
_ANY_HOUR = "|".join(_HOURS)
_TIME = re.compile(
    rf"\b(\d{{1,2}}:\d{{2}})\b|\b(half|quarter) (past|to) ({_ANY_HOUR})\b"
    rf"|\b(?:at|by|until|before|after) (?!one\b)({_ANY_HOUR})(?:[- ](forty-five|fifteen|twenty|thirty|forty))?\b"
    r"(?! (?:years|minutes|hours|days|people|floors|times))",
    re.IGNORECASE,
)


def hour(text: str) -> str | None:
    """The first time of day, in figures ("5:40") or in words ("half past five")."""
    m = _TIME.search(text)
    if not m:
        return None
    figures, part, side, near, whole, minutes = m.groups()
    if figures:
        return str(figures)
    if near:
        n = _HOURS.index(near.lower()) + 1
        if part.lower() == "half":
            return f"{n}:30"
        return f"{n - 1}:45" if side.lower() == "to" else f"{n}:15"
    return f"{_HOURS.index(whole.lower()) + 1}:{_MINUTES[minutes.lower()] if minutes else '00'}"


def list_items(text: str) -> list[str]:
    """The numbered lines of a response that wrote many stories at once."""
    return [line for line in text.split("\n") if re.match(r"\W*\d+[.)]", line)]
