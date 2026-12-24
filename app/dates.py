"""Vague dates and slots -> a real, bookable IST date. Pure code, no LLM."""
from __future__ import annotations
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from .textnorm import CH, rx

SLOTS = ["morning", "afternoon", "evening"]
# The TMS names three slots but not their hours. We only use these cut-offs to avoid offering a slot
# that has already started today. Assumption, listed in docs/decisions.md.
SLOT_START_HOUR = {"morning": 9, "afternoon": 12, "evening": 16}
MAX_AHEAD = 3


def open_slots(d: date, now: datetime):
    if d.weekday() == 6 or d < now.date() or d > now.date() + timedelta(days=MAX_AHEAD):
        return []
    return [s for s in SLOTS if d > now.date() or now.hour < SLOT_START_HOUR[s]]


def open_days(now: datetime):
    return [d for i in range(MAX_AHEAD + 1) if open_slots(d := now.date() + timedelta(days=i), now)]


NEG = r"(?:nahi+n?|nai|nahin|mat|नहीं|मत|not|वेंडा|வேண்டாம்|முடியாது|இல்லை|no)"
OFFSETS = [
    (rx("the day after tomorrow", "day after tomorrow", "day after tmrw", "day after tmr", "overmorrow", "dayafter tomorrow",
        "parso+n?", "parsu", "परसों", "परसो", tamil=("நாளை மறுநாள்", "நாளை மறுதினம்", "நாளைக்கு அடுத்த நாள்", "நாளன்னைக்கு", "நாளன்று", "நாளைக்கு மறுநாள்", "நாளை மறு நாள்", "மறுநாள்", "naalai marunaal", "nalai marunal", "nalaiku marunal", "naalanaiku")), 2),
    (rx("day after(?= (?:between|in the|at|around|morning|afternoon|evening|please|pls|works|is))"), 2),
    (rx("narso+n?", "tarso+n?", "नरसों", "तरसों"), 3),
    (rx("tomorrow", "tomorow", "tommorow", "tommorrow", "tmrw", "tmr", "tmw", "2moro", "2morrow", "kal", "कल",
        tamil=("நாளை", "நாளைக்கு", "naalai", "nalaiku", "naalaiku", "nalai")), 1),
    (rx("today", "tdy", "aaj", "aj", "आज", "abhi", "अभी", "right now", tamil=("இன்று", "இன்னைக்கு", "இன்றைக்கு", "இப்போது", "innaiku", "indru", "inniku")), 0),
]
YESTERDAY = rx("yesterday", "day before", tamil=("நேற்று", "நேத்து"))
WEEKDAYS = [
    rx("monday", "mon", "somwar", "somvar", "सोमवार", tamil=("திங்கள்", "திங்கட்", "thingal")),
    rx("tuesday", "tues", "tue", "mangalwar", "mangalvar", "mangal(?= ko)", "मंगलवार", tamil=("செவ்வாய்", "sevvai")),
    rx("wednesday", "wed", "budhwar", "budhvar", "budh(?= (?:ko|ke din|shaam|subah|dopahar))", "बुधवार", tamil=("புதன்", "budhan")),
    rx("thursday", "thurs", "thu", "guruwar", "guruvar", "guru(?= ko)", "brihaspativar", "गुरुवार", "बृहस्पतिवार", tamil=("வியாழ", "viyazhan")),
    rx("friday", "fri", "shukrawar", "shukravar", "शुक्रवार", tamil=("வெள்ளி", "velli")),
    rx("saturday", "sat", "shaniwar", "shanivar", "shani(?= ko)", "शनिवार", tamil=("சனி", "sani kizhamai")),
    rx("sunday", "raviwar", "ravivar", "itwar", "itvaar", "रविवार", "इतवार", tamil=("ஞாயிறு", "ஞாயிற்று", "nyayiru")),
]
MONTHS = [("jan", "january", "जनवरी", "ஜனவரி"), ("feb", "february", "फरवरी", "பிப்ரவரி"), ("mar", "march", "मार्च", "மார்ச்"),
          ("apr", "april", "अप्रैल", "ஏப்ரல்"), ("may", "मई", "மே"), ("jun", "june", "जून", "ஜூன்"),
          ("jul", "july", "जुलाई", "ஜூலை"), ("aug", "august", "अगस्त", "ஆகஸ்ட்"), ("sep", "sept", "september", "सितंबर", "செப்டம்பர்"),
          ("oct", "october", "अक्टूबर", "அக்டோபர்"), ("nov", "november", "नवंबर", "நவம்பர்"), ("dec", "december", "दिसंबर", "டிசம்பர்")]
_mon = {w: i + 1 for i, ws in enumerate(MONTHS) for w in ws}
_monrx = "|".join(sorted(_mon, key=len, reverse=True))
DAY_MONTH = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?({_monrx})(?!{CH})")
MONTH_DAY = re.compile(rf"(?<!{CH})({_monrx})\s*(\d{{1,2}})(?:st|nd|rd|th)?(?!\d)")
ISO = re.compile(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)")
SLASH = re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?(?!\d)")
NTH = re.compile(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th|\s*(?:tarikh|tareekh|taarikh|tarik|तारीख|ஆம் தேதி|தேதி|ம் தேதி))")
NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ek": 1, "do": 2, "teen": 3, "char": 4, "एक": 1, "दो": 2, "तीन": 3, "चार": 4,
        "ஒரு": 1, "இரண்டு": 2, "ரெண்டு": 2, "மூன்று": 3, "நான்கு": 4}
IN_DAYS = re.compile(rf"(?:in|after|for)\s+(\d+|{'|'.join(NUMW)})\s+days?|(\d+|{'|'.join(NUMW)})\s*(?:days?|din|दिन|நாள்|நாட்கள்|நாட்களில்)\s*(?:later|baad|ke baad|mein|me|बाद|के बाद|में|கழித்து|பிறகு|களில்)")
FAR = rx("next week", "next month", "agle? hafte", "agle? week", "agle? mahine", "next to next", "अगले हफ्ते", "अगले सप्ताह", "अगले महीने", "after a week", "after one week",
         "ek hafte baad", "one week", tamil=("அடுத்த வாரம்", "அடுத்த மாதம்", "ஒரு வாரம்", "adutha vaaram", "adutha varam"))
VAGUE = rx("later", "some other day", "another day", "baad me+i?n?", "kisi aur din", "phir kabhi", "बाद में", "किसी और दिन", "फिर कभी", "sometime", "few days", "kuch din", "कुछ दिन",
           tamil=("பிறகு", "அப்புறம்", "வேறு நாள்", "சில நாள்", "appuram"))
WEEKEND = rx("weekend", "वीकेंड", tamil=("வார இறுதி",))
ANYDAY = rx("any ?day", "kabhi bhi", "koi bhi din", "whenever", "any ?time", "कभी भी", "किसी भी दिन", "asap", "as soon as possible", "jaldi se jaldi", "jaldi", "जल्दी", "earliest",
            tamil=("எப்போது வேண்டுமானாலும்", "எந்த நாளும்", "சீக்கிரம்", "seekiram"))
PAST = rx("tha", "thi", "the", "gaya", "gayi", "aaya", "aaye", "था", "थी", "थे", "गया", "आया", "आए", "gaye")
FUTURE = rx("bhej\\w*", "aa", "aana", "aao", "aaiye", "aa ?jao", "karo", "kar", "dena", "do", "de", "chahiye", "भेज\\S*", "आ", "आना", "आइए", "करो", "दीजिए", "दो", "subah", "dopahar", "shaam", "sham", "सुबह", "दोपहर", "शाम")
FIX = re.compile(r"\b(?:no wait|wait|actually|instead|rather|sorry|i mean|balki|nahi nahi|make it)\b|बल्कि|माफ|மாற்றி|மன்னிக்கவும்")

LIMIT = re.compile(r"(?:\btill|\buntil|\bupto|\bup to)\s+(?:the\s+)?(\S)")
SLOT_RX = {
    "morning": rx("morning", "mrng", "mrning", "subah", "suba", "subha", "subeh", "savere", "breakfast(?: time)?", "nashte", "नाश्ते", "first half", "early", "सुबह", "सवेरे", "forenoon", "before noon", tamil=("காலை", "kaalai", "kalai")),
    "afternoon": rx("after ?noon", "(?:post|after) lunch", "second half", "lunch ke baad", "लंच के बाद", "noon", "dopa?ha?r", "dopeher", "dupahar", "dophar", "dopehar", "lunch time", "दोपहर", "दुपहर", tamil=("மதியம்", "மதிய", "பிற்பகல்", "மத்தியானம்", "madhiyam", "mathiyam")),
    "evening": rx("late after ?noon(?:-?ish)?", "evening", "evng", "eve", "sha+m", "sh?aam", "शाम", "after office", "after work", "office ke baad", "ऑफिस के बाद", tamil=("மாலை", "சாயந்திரம்", "சாயங்காலம்", "maalai", "malai", "saayangalam", "sayangalam")),
}
NIGHT = rx("night", "tonight", "raat", "रात", "midnight", tamil=("இரவு", "ராத்திரி", "iravu", "raathiri"))
ANYSLOT = rx("any ?time", "kabhi bhi", "kisi bhi time", "whole day", "all day", "din bhar", "pura din", "कभी भी", "पूरे दिन", "any slot", "anytime",
             tamil=("எப்போது வேண்டுமானாலும்", "எந்த நேரமும்", "நாள் முழுவதும்"))
HOUR = re.compile(rf"(?<!\d)(\d{{1,2}})(?:[:.](\d\d))?\s*(a\.?m\.?|p\.?m\.?|baje|bje|o'?clock|बजे|மணி)(?!{CH}*\d)|(?:after|before|by|around|at)\s+(\d{{1,2}})(?!\s*(?:days?|din|%|\d|/))(?!{CH})")


@dataclass
class When:
    date: date | None = None
    issue: str | None = None      # past | sunday | too_far | vague
    slot: str | None = None
    night: bool = False
    any_slot: bool = False
    doubt: bool = False           # a "not" or two different times: worth a second opinion
    wanted: date | None = None    # the Sunday they asked for, so we can offer the next day
    negated: bool = False         # "not tomorrow"
    rest: str = ""                # text with date words removed


def _offset_hits(t):
    hits, taken = [], []
    for pat, off in OFFSETS:
        for m in pat.finditer(t):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append(m.span())
            hits.append((m.start(), m.end(), off))
    return hits


def _negated(t, a, b):
    b += len(re.match(rf"{CH}*", t[b:]).group())            # Tamil suffixes: காலை+யில்
    word = t[a:b]
    if t[b:].startswith(" " + word):                        # "subah subah mat aana"
        b += len(word) + 1
    before, after = t[max(0, a - 28):a], t[b:b + 26]
    if re.search(r"(?:\bnot|\bno|cannot|can't)\s+(?:possible\s+|available\s+|free\s+|(?:at )?home\s+|here\s+|working\s+)?(?:(?:on|for|in|during|at)\s+)?(?:the\s+)?$", before) or \
            re.search(r"\b(?:don'?t|do not|cannot|can't|not)\s+(?:want|need|come|deliver|send|bring|be)\b[^,.;]{0,24}$", t[max(0, a - 48):a]):
        return True
    m = re.match(rf"\s*(?:ko|को|ke liye|के लिए|is|will|ku|க்கு)?\s*{NEG}(?!{CH})\s*(\S*)", after)
    # "kal nahi" drops kal, but "kal nahi tha" is handled as past tense elsewhere
    return bool(m) and not re.match(r"(?:tha|thi|the|था|थी|थे)$", m.group(1) or "") or \
        bool(re.match(r"\s*(?:is\s+|are\s+|will\s+)?(?:im ?possible|difficult|no good|not possible|not available|won'?t work|doesn'?t work)", after))


def parse_when(t: str, now: datetime) -> When:
    """`t` must already be normalised (textnorm.norm)."""
    w, today, found, rest = When(rest=t), now.date(), [], t

    def add(a, b, d, issue=None):
        nonlocal rest
        rest = rest[:a] + " " * (b - a) + rest[b:]
        # "any day after the 27th", "monday ke baad": the next day we deliver on
        if d and (re.search(r"\bafter\s+(?:the\s+)?$", t[:a]) or re.match(r"\s*(?:ke baad|के बाद|க்கு பிறகு|க்குப் பிறகு)", t[b:])) and issue is None:
            d += timedelta(days=1)
            d += timedelta(days=d.weekday() == 6)
        if _negated(t, a, b):
            w.negated = w.doubt = True
        else:
            found.append((a, d, issue))

    for m in ISO.finditer(t):
        try:
            add(*m.span(), date(*map(int, m.groups())))
        except ValueError:
            add(*m.span(), None, "vague")
    for pat, di, mi in ((DAY_MONTH, 1, 2), (MONTH_DAY, 2, 1)):
        for m in pat.finditer(rest):
            try:
                mo = _mon[m.group(mi)]
                d = date(today.year, mo, int(m.group(di)))
                add(*m.span(), d.replace(year=d.year + 1) if (today - d).days > 180 else d)
            except ValueError:
                add(*m.span(), None, "vague")
    for m in SLASH.finditer(rest):
        dd, mm = int(m.group(1)), int(m.group(2))
        if 1 <= mm <= 12 and 1 <= dd <= 31 and (m.group(3) or "/" in m.group() or "-" in m.group()):
            try:
                d = date(today.year, mm, dd)
                add(*m.span(), d.replace(year=d.year + 1) if (today - d).days > 180 else d)
            except ValueError:
                add(*m.span(), None, "vague")
    for m in NTH.finditer(rest):
        for back in (0, 1):
            y, mo = today.year + (today.month - 1 + back) // 12, (today.month - 1 + back) % 12 + 1
            try:
                d = date(y, mo, int(m.group(1)))
            except ValueError:
                continue
            if d >= today or (today - d).days < 10:
                add(*m.span(), d)
                break
    for m in IN_DAYS.finditer(rest):
        g = m.group(1) or m.group(2)
        add(*m.span(), today + timedelta(days=min(60, NUMW.get(g) or int(g))))
    for m in FAR.finditer(rest):
        add(*m.span(), None, "too_far")
    for i, pat in enumerate(WEEKDAYS):
        for m in pat.finditer(rest):
            if m.group() in ("sat", "sun", "wed", "mon", "fri") and len(t) > 60:
                continue
            add(*m.span(), today + timedelta(days=(i - today.weekday()) % 7))
    for a, b, off in _offset_hits(rest):
        if t[a:b] in ("kal", "कल"):
            # "kal" is both yesterday and tomorrow; the verb that follows decides.
            tail = re.split(r"[.!?।,\n]", t[b:])[0]
            p, f = PAST.search(tail), FUTURE.search(tail)
            if p and (not f or p.start() < f.start()):
                rest = rest[:a] + " " * (b - a) + rest[b:]
                continue
        if t[a:b] in ("abhi", "अभी", "right now") and (rx("nahi", "nahin", "नहीं", "pay", "payment", "busy").search(t)):
            continue
        add(a, b, today + timedelta(days=off))
    if not found:
        for pat, issue in ((WEEKEND, None), (VAGUE, "vague")):
            for m in pat.finditer(rest):
                add(*m.span(), None if issue else today + timedelta(days=(5 - today.weekday()) % 7), issue)
    if not found and (m := ANYDAY.search(rest)):
        days = open_days(now)
        add(*m.span(), days[1] if len(days) > 1 and days[0] == today else days[0])

    if found:
        found.sort(key=lambda x: x[0])
        dated = [f for f in found if f[1]]
        if len({f[1] for f in dated}) > 1:       # "away till Wednesday, Thursday is good": Wednesday is a limit, not the day
            limits = {m.start(1) for m in LIMIT.finditer(t)}
            dated = [f for f in dated if f[0] not in limits and not re.match(rf"{CH}*\s*(?:tak|तक|வரை)(?!{CH})", t[f[0]:].split(" ", 1)[-1] if " " in t[f[0]:] else "")] or dated
        if dated:
            good = [f for f in dated if open_slots(f[1], now)]
            if FIX.search(t) or len(dated) == 1:
                pick = dated[-1]
            else:
                pick = min(good or dated, key=lambda f: f[1])   # "kal ya parso": take the earlier, customer confirms it
            d = pick[1]
            if d < today:
                w.issue = "past"
            elif d.weekday() == 6:
                w.issue, w.wanted = "sunday", d
            elif d > today + timedelta(days=MAX_AHEAD):
                w.issue = "too_far"
            else:
                w.date = d
        else:
            w.issue = found[-1][2]

    slots = []
    for s, pat in sorted(SLOT_RX.items(), key=lambda kv: kv[0] != "evening"):
        for m in pat.finditer(rest):
            if _negated(t, *m.span()):
                w.doubt = True
            else:
                slots.append((m.start(), s))
            rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    if re.search(r"\bgood\s+(?:morning|afternoon|evening)\b", t) and len(slots) >= 1:
        g = re.search(r"\bgood\s+(?=morning|afternoon|evening)", t)
        slots = [s for s in slots if s[0] != g.end()]
    if slots:
        slots.sort()
        w.doubt = w.doubt or len({s[1] for s in slots}) > 1
        near = [s for s in slots if any(0 < s[0] - f[0] <= 24 and not re.search(r"[.!?।,]", t[f[0]:s[0]]) for f in found)]
        # "I sleep in the afternoon, kal shaam is fine": the time next to the day is the one they want
        w.slot = near[0][1] if near and not FIX.search(t) else slots[-1][1] if FIX.search(t) else slots[0][1]
    else:
        for m in HOUR.finditer(rest):
            h = int(m.group(1) or m.group(4))
            ap = (m.group(3) or "")[:1] if (m.group(3) or "").replace(".", "") in ("am", "pm") else ""
            if not 1 <= h <= 23:
                continue
            before = bool(re.search(r"(?:before|by|se pehle)\s*$", t[:m.start()] + " ")) or m.group().startswith(("before", "by"))
            h24 = h + 12 if ap == "p" and h < 12 else (h if ap == "a" or h >= 12 or h >= 8 else h + 12)
            if before:
                h24 -= 1
            if NIGHT.search(rest) or h24 >= 21 or h24 < 6:
                w.night = True
            else:
                w.slot = "morning" if h24 < 12 else "afternoon" if h24 < 16 else "evening"
            rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
            break
    if not w.slot and not w.night:
        if NIGHT.search(rest):
            w.night = True
            if "tonight" in rest and not w.date and not w.issue:
                w.date = today
        elif ANYSLOT.search(t):
            w.any_slot = True
    w.rest = re.sub(r"\s+", " ", NIGHT.sub(" ", rest)).strip()
    return w
