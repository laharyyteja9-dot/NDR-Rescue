"""Checks every outgoing message, from the bot or from a human agent, for money promises."""
import re
from .templates import T
from .textnorm import norm, rx

MONEY = rx("refund\\w*", "money ?back", "discount\\w*", "coupons?", "cash ?back", "\\d+ ?% ?(?:off|discount)?", "free", "compensat\\w*", "waive\\w*", "muft", "voucher", "guarantee\\w*",
           "pais[ea] (?:wapas|vapas)", "no charge", "bina charge", "रिफंड", "छूट", "मुफ्त", "डिस्काउंट", "कैशबैक", "पैसे (?:वापस|लौटा\\S*)", "कूपन", "गारंटी",
           tamil=("தள்ளுபடி", "இலவச", "ரீஃபண்ட்", "பணம் திரும்ப", "பணத்தை திருப்பி", "பணத்தைத் திருப்பி", "டிஸ்கவுண்ட்", "கேஷ்பேக்", "உத்தரவாத"))
_SAFE = [norm(s) for s in T["no_promise"]]


def promise_in(text: str, customer_words=()) -> str | None:
    """Returns the offending words, or None. The fixed refusal sentence is the only allowed mention."""
    n = norm(text)
    for s in customer_words:      # an address such as "Free School Street" is not a promise
        if s:
            n = n.replace(norm(s), " ")
    for s in _SAFE:
        n = n.replace(s, " ")
    m = MONEY.search(n)
    return m.group() if m else None
