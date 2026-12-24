import re, unicodedata

_DIG = {ord(c): str(i) for base in ("०१२३४५६७८९", "௦௧௨௩௪௫௬௭௮௯") for i, c in enumerate(base)}
CH = r"[\w\u0900-\u0963\u0966-\u097F\u0B80-\u0BFF]"   # letters incl. Indic vowel signs, excl. danda


def clean(s: str) -> str:
    """Keep case (addresses need it) but normalise digits, width and invisible characters."""
    s = unicodedata.normalize("NFKC", s or "").translate(_DIG)
    return re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", s).replace("’", "'").strip()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", clean(s).lower())
    s = s.replace("\u093c", "").replace("\u0901", "\u0902")   # nukta off, chandrabindu -> anusvara
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"([a-z])\1{2,}", r"\1\1", s)
    return re.sub(r"\s+", " ", s)


def rx(*alts, tamil=(), flags=0):
    """Whole-word match for Latin/Devanagari; prefix match for Tamil, where suffixes are glued on."""
    parts = []
    if alts:
        parts.append(rf"(?<!{CH})(?:{'|'.join(norm_pat(a) for a in alts)})(?!{CH})")
    if tamil:
        parts.append(rf"(?<!{CH})(?:{'|'.join(_stem(norm_pat(a)) for a in tamil)})")
    return re.compile("|".join(parts), flags)


def _stem(p):
    # A final virama disappears when a suffix is added (ஆன்லைன் -> ஆன்லைனில்), so match without it.
    return p[:-1] if p.endswith("\u0bcd") and len(p) >= 5 else p


def norm_pat(p):
    p = unicodedata.normalize("NFD", p).replace("\u093c", "").replace("\u0901", "\u0902")
    return unicodedata.normalize("NFC", p)


def edit1(a, b):
    """True if a and b differ by at most one insert, delete, replace or adjacent swap."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    i = 0
    while i < min(la, lb) and a[i] == b[i]:
        i += 1
    return a[i + 1:] == b[i + 1:] or a[i:] == b[i + 1:] or a[i + 1:] == b[i:] or \
        (la == lb and a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


FUZZY = ["tomorrow", "morning", "afternoon", "evening", "address", "pincode", "deliver", "cancel", "return", "dopahar",
         "online", "discount", "refund", "landmark", "monday", "tuesday", "wednesday", "thursday", "saturday"]
_SAFE = {"mourning", "delivery", "delivered", "returns", "refunds", "discounts", "addresses", "monthly", "canceled", "offline"}


def despell(s: str) -> str:
    def fix(m):
        w = m.group()
        if w in _SAFE or w in FUZZY:
            return w
        return next((f for f in FUZZY if w[0] == f[0] and edit1(w, f)), w)
    return re.sub(r"(?<![\w])[a-z]{5,}(?![\w])", fix, s)
