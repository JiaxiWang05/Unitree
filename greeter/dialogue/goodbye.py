"""When is a visitor saying goodbye? Kept apart so that the day's page needs no camera library."""

import re

_END = r"(?=\W*$|\s*[.,!;])"   # nothing follows in this sentence
# "I can see you", "nice to see you" and "you have to go up the stairs" are not goodbyes
GOODBYE = re.compile(
    r"\b(?:good ?bye|bye|i'?m off)\b"
    r"|(?<!\bcan )(?<!\bcould )(?<!\bcan't )(?<!n't )(?<!\bto )(?<!\bi )(?<!\bi do )\bsee (?:you|ya)(?:" + _END + r"|\s+(?:all\s+)?(?:later|soon|there|around|then|again|next|tomorrow)\b)"
    r"|\b(?:got to|gotta|have to) go(?:" + _END + r"|\s+(?:now|home|soon)\b)", re.I)


def is_goodbye(text: str) -> bool:
    """"We have to go to the maths talk, where is it?" is a question, not a goodbye."""
    return "?" not in text and GOODBYE.search(text) is not None
