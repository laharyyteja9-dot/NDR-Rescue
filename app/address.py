"""Local address and pincode extraction. Addresses never go to an LLM."""
import re
from dataclasses import dataclass
from .textnorm import CH, clean

I = re.I
PINWORD = r"(?:pin\s*-?\s*code|pincode|pin|zip\s*code|zip|postal\s*code|पिन\s*कोड|पिनकोड|पिन|பின்\s*கோடு|பின்கோடு|பின்|அஞ்சல்\s*குறியீடு)"
PIN_KW = re.compile(rf"(?:,\s*)?(?<!{CH}){PINWORD}\s*(?:number|no\.?|is|hai|है|:|-|=|to|should be|sahi|correct)*\s*(\d(?:[ -]?\d){{2,8}})(?!\d)", I)
PIN_ANY = re.compile(r"(?:[,-]\s*)?(?<![\d+])([1-9]\d{2}[ -]?\d{3})(?![\d%])")
NUM_ANY = re.compile(r"(?:[,-]\s*)?(?<![\d+/\w-])(\d{5}|\d{7}|0\d{5})(?![\d%])")
SAME_PIN = re.compile(rf"(?:same\s+{PINWORD}|{PINWORD}\s+(?:is\s+|to\s+)?(?:same|correct|right|sahi|theek|सही|वही|wahi|சரி|அதே)|(?:वही|wahi|அதே)\s+{PINWORD})", I)
NO_LANDMARK = re.compile(r"no\s+landmark|landmark\s+(?:nahi+n?|not|nothing|koi nahi)|(?:without|don'?t have (?:a|any)) landmark|koi landmark nahi|लैंडमार्क नहीं|कोई लैंडमार्क नहीं|லேண்ட்மார்க் இல்லை|அடையாளம் இல்லை", I)
CUE = re.compile(
    rf"(?<!{CH})(?:flat|house|plot|door|h\.?\s?no|d\.?\s?no|shop|office|unit|room|block|tower|wing|building|bldg|apartments?|apts?|society|soc|nagar|"
    r"colony|sector|road|rd|street|st|lane|gali|galli|cross|main|layout|floor|flr|marg|chowk|mohalla|phase|village|enclave|vihar|extension|extn|"
    r"park|puram|salai|theru|residency|heights|villa|ghar no|ghar number|घर नंबर|bazaar|bazar|circle|makaan|makan|मकान|फ्लैट|प्लॉट|गली|सेक्टर|नगर|कॉलोनी|रोड|मार्ग|"
    rf"मंजिल|मोहल्ला|चौक|அடுக்குமாடி|வீடு|வீட்டு|தெரு|நகர்|சாலை|காலனி|பிளாட்|கதவு|மாடி)(?!{CH})|(?:வீட்டு|தெரு|நகர்|சாலை)", I)
HOUSE = re.compile(rf"^(?:(?:flat|house|plot|door|h\.?\s?no|d\.?\s?no|no\.?|shop|office|unit|room|எண்|नंबर|makaan|makan|ghar|मकान|फ्लैट|प्लॉट|घर|வீட்டு|வீடு|கதவு|பிளாட்)\.?\s*(?:ka\s+|का\s+)?(?:number|no|num|नंबर|संख्या|எண்)?\.?\s*(?:is|hai|:|-|#)?\s*)?#?[A-Za-z]{{0,2}}\s?-?\s?\d{{1,5}}(?:\s?[-/]?\s?[A-Za-z0-9]{{1,3}})?$", I)
LM_PRE = re.compile(rf"(?:^|[,.;\s])(?:and\s+)?(landmark|nearby|near to|near|next to|beside|opposite to|opposite|opp\.?|behind|in front of|लैंडमार्क|லேண்ட்மார்க்|அடையாளம்)(?!{CH})\s*(?:is|hai|है|:|-)?\s*([^,.;।\n]+)", I)
LM_POST = re.compile(rf"([^,.;।\n]+?)\s*(ke paas|ke pass|ke pas|ke saamne|ke samne|ke bagal|ke peeche|ke piche|k paas|के पास|के सामने|के पीछे|के बगल में|அருகில்|அருகே|பக்கத்தில்|எதிரில்|எதிரே|பின்னால்)(?!{CH})", I)
LEAD = re.compile(
    r"^(?:(?:hi|hello|haan|han|ji|yes|ok|sorry|no|the|my|mera|meri|please|pls|correct|full|new|naya|sahi|ab|now|one is|right|complete|updated|delivery|actual|"
    r"address|addr|pata|deliver(?:y)?|send|update|change|note|we are at|we're at|i live (?:at|in)|i stay (?:at|in)|we (?:live|stay) (?:at|in)|bhaiya|bhai|sir|madam|it's|its|it is|it|is|hai|this|to|at|galat|wrong|incorrect|missing|tha|house no(?!\.?\s*#?\w?-?\d)|house number(?!\s*#?\w?-?\d)|ghar ka number(?!\s*\d)|"
    r"pura|poora|and|aur|use|ka|yeh|ye|मेरा|पता|है|सही|नया|पूरा|गलत|यह|हां|हाँ|முகவரி|சரியான|என்|புதிய|முழு|தவறு|landmark)\b[\s:,\-]*"
    r"|(?:मेरा|पता|है|सही|नया|पूरा|गलत|यह|हां|हाँ|முகவரி|சரியான|என்|புதிய|முழு|தவறு)[\s:,\-]+)+", I)
TRAIL = re.compile(r"(?:(?:^|[\s,.;:\-]+)(?:hai|h|है|please|pls|plz|thanks|thank you|ok|only|par|pe|mein|me|में|पर|ஆகும்|தான்|bhej do|bhejo|aana|deliver|and|aur|और|with|के|ke))+[\s,.;]*$", I)
NOT_ADDR = re.compile(
    r"\b(?:deliver|delivery|tomorrow|today|kal|parso|aaj|morning|evening|afternoon|subah|shaam|dopahar|discount|refund|cancel|wrong|galat|missing|"
    r"missed|please come|thanks|sorry|days?|baje|am|pm|rs|rupees|percent|call|phone|message|minutes?|hours?|times?)\b|%|कल|परसों|आज|सुबह|शाम|दोपहर|गलत|நாளை|இன்று|காலை|மாலை|மதியம்|தவறு", I)


@dataclass
class Addr:
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    bad_pincode: str | None = None
    same_pin: bool = False
    no_landmark: bool = False
    house_only: bool = False
    rest: str = ""

    def any(self):
        return bool(self.line1 or self.landmark or self.pincode or self.bad_pincode or self.same_pin or self.no_landmark)


def _tidy(s):
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-–")
    s = TRAIL.sub("", s).strip(" ,.;:-–")
    return s


def valid_pin(p):
    return bool(re.fullmatch(r"[1-9]\d{5}", p))


def parse_address(text: str, expecting: bool = False, city: str | None = None) -> Addr:
    """`expecting` = we asked for an address, or the shipment failed for an address reason."""
    a, t = Addr(), clean(text)
    t = re.sub(r"\b(near)\s+by\b", "near", t, flags=I)
    # Phone numbers are not pincodes.
    t = re.sub(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)", " ", t)
    if NO_LANDMARK.search(t):
        a.no_landmark, t = True, NO_LANDMARK.sub(" ", t)
    if SAME_PIN.search(t) and not re.search(r"\d{5,}", t):
        a.same_pin, t = True, SAME_PIN.sub(" ", t)

    # A corrected pincode usually comes last: "not 411012, 411021".
    kws = [(m.start(), re.sub(r"\D", "", m.group(1)), m.span()) for m in PIN_KW.finditer(t)]
    anys = [(m.start(), re.sub(r"\D", "", m.group(1)), m.span()) for m in PIN_ANY.finditer(t)
            if not re.search(r"(?:rs\.?|₹|inr)\s*$", t[:m.start()], I)]
    loose = [(m.start(), m.group(1), m.span()) for m in NUM_ANY.finditer(t)] if (expecting or CUE.search(t)) else []
    pins = sorted({(s, p, sp) for s, p, sp in kws + anys + loose})
    good = [p for p in pins if valid_pin(p[1])]
    good = [p for p in good if not re.search(rf"(?:\bnot|नहीं|\bnahi)\s*(?:{PINWORD})?\s*[,\s]*$", t[:p[0]], I)
            and not re.match(r"\s*(?:nahi|नहीं|galat|गलत|is wrong|இல்லை|தவறு)", t[p[2][1]:], I)] or good
    if good:
        a.pincode = good[-1][1]
    elif pins:
        a.bad_pincode = pins[-1][1]
    for _, _, (s, e) in sorted(pins, key=lambda p: -p[2][0]):
        t = t[:s] + " , " + t[e:]
    t = re.sub(rf"(?<!{CH}){PINWORD}(?!{CH})\s*(?:is|hai|है|:|-)?\s*(?=[,.\n]|$)", " ", t, flags=I)

    # Landmark
    located = bool(pins)
    m = LM_PRE.search(t)
    if m and _tidy(m.group(2)) and not re.fullmatch(r"(?i)(?:me|here|my (?:house|home)|us|mein|kya|\?)+", _tidy(m.group(2))):
        word, val = m.group(1).lower().rstrip("."), _tidy(LM_POST.sub(r"\1", m.group(2)))
        val = re.sub(r"(?i)^(?:near(?: to)?|the)\s+", "", val)
        a.landmark = ("Opposite " if word.startswith("opp") else "Behind " if word == "behind" else "") + val
        t = t[:m.start()] + " , " + t[m.end():]
    elif m := LM_POST.search(t):
        val = _tidy(LEAD.sub("", m.group(1).strip() + " "))
        if val and not re.fullmatch(r"(?i)(?:mere|mera|ghar|aap|mere ghar|मेरे घर|cash|time)", val):
            rel = m.group(2).lower()
            pre = "Opposite " if rel in ("ke saamne", "ke samne", "के सामने", "எதிரில்", "எதிரே") else \
                "Behind " if rel in ("ke peeche", "ke piche", "के पीछे", "பின்னால்") else ""
            a.landmark = pre + val
            t = t[:m.start()] + " , " + t[m.end():]

    expecting = expecting or located or bool(a.landmark)
    # Line 1: consecutive address-looking comma segments inside one sentence
    kept_rest, best = [], []
    for sent in re.split(r"(?<!\bno)(?<!\bNo)(?<!\bst)(?<!\bSt)[.!?।]\s+|\n{2,}|।|;|(?<=:)\s", t.replace("\n", ", ")):
        run = []
        for seg in sent.split(","):
            raw = seg.strip()
            if not raw:
                continue
            core = _tidy(LEAD.sub("", raw + " "))
            m2 = re.search(rf"(?<!{CH})(?:flat|house|plot|door|h\.?\s?no|room|shop|block)\s*(?:no\.?|number|:|-)?\s*#?[A-Za-z]?-?\d", core, I)
            if m2 and m2.start() > 0 and not run and NOT_ADDR.search(core[:m2.start()]):
                kept_rest.append(core[:m2.start()])
                core = core[m2.start():]
            has_cue, has_digit = bool(CUE.search(core)), bool(re.search(r"\d", core))
            is_house = bool(HOUSE.match(core))
            blocked = bool(NOT_ADDR.search(core)) and not re.match(r"(?i)(?:flat|house|plot|door|h\.?\s?no)\b.*\d", core)
            strong = has_cue and has_digit
            if core and not blocked and (run and len(core) < 60 and not re.match(r"(?i)(?:yes|ok|thanks|haan|please|hai)\b", core)
                                         or strong or expecting and (has_cue or is_house)):
                run.append(core)
            else:
                kept_rest.append(raw)
        if len(run) > len(best):
            kept_rest += best
            best = run
        else:
            kept_rest += run
    if best and city and len(best) > 1 and best[-1].lower() == city.lower():
        best.pop()
    if best:
        a.line1 = ", ".join(best)
        a.house_only = len(best) == 1 and bool(HOUSE.match(best[0]))
    a.rest = ". ".join(kept_rest)
    return a


def has_house_number(line1):
    return bool(re.search(r"\d", line1 or ""))
