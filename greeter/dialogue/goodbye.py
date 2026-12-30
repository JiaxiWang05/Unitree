"""When is a visitor saying goodbye? Kept apart so that the day's page needs no camera library."""

import re

GOODBYE = re.compile(r"\b(good ?bye|bye|see (you|ya)|got(ta)? (to )?go(?! to)|have to go(?! to)|i'?m off|cheers,? bye)\b", re.I)


def is_goodbye(text: str) -> bool:
    """"We have to go to the maths talk, where is it?" is a question, not a goodbye."""
    return "?" not in text and GOODBYE.search(text) is not None
