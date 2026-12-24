"""PII masking for anything that leaves our database: LLM prompts and logs.

Rule of thumb: when unsure, mask. The LLM only needs the intent, never the identity.
"""
import logging, re

FIRST_LAST = """anjali arjun divya ganesh gupta imran iyer karthik kavya krishnan lakshmi meena mishra nair pillai pooja
priya rahul rao reddy rohit sharma singh sneha suresh verma vikram yadav amit sunita ravi kumar kumari ramesh mahesh deepak
sanjay neha ankit manoj rajesh patel khan ali fatima mohammed ahmed das bose ghosh joshi mehta shah agarwal jain murugan
selvam senthil kumaran geetha radha sita ram shyam mohan sohan rakesh mukesh dinesh vijay ajay anil sunil asha usha
rekha seema reena nisha ritu karan""".split()
NAMES_INDIC = "अंजलि अर्जुन दिव्या गणेश गुप्ता इमरान कार्तिक काव्या लक्ष्मी मीना मिश्रा पूजा प्रिया राहुल राव रेड्डी रोहित शर्मा सिंह स्नेहा सुरेश वर्मा विक्रम यादव रमेश महेश कुमार राजेश அஞ்சலி அர்ஜுன் திவ்யா கணேஷ் குப்தா இம்ரான் ஐயர் கார்த்திக் காவ்யா கிருஷ்ணன் லட்சுமி மீனா நாயர் பிள்ளை பூஜா பிரியா ராகுல் ராவ் ரோஹித் சர்மா சிங் சினேகா சுரேஷ் வர்மா விக்ரம் ரமேஷ் குமார் முருகன் செல்வம் செந்தில்".split()

_L = r"[^\W\d_]"
EMAIL = re.compile(r"[\w.+-]+\s?(?:@|\bat\b)\s?[\w-]+(?:\.|\sdot\s)[\w.]+", re.I)
UPI = re.compile(r"[\w.+-]+@[\w-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?\d(?:[\s-]?\d){9}(?!\d)")
LONGNUM = re.compile(r"\d(?:[\s-]?\d){3,}")
NAME = re.compile(r"(?<![^\W_])(?:" + "|".join(FIRST_LAST) + r")(?![^\W_])", re.I)
NAME_INDIC = re.compile("|".join(sorted(NAMES_INDIC, key=len, reverse=True)))
INTRO = re.compile(r"((?:my name is|name is|this is|i am|i'm|mera naam|naam|call|ask for|speak to|मेरा नाम|मैं|என் பெயர்|நான்)\s+)([A-Z]\w+(?:\s+[A-Z]\w+)?)")
INTRO2 = re.compile(r"((?:my name is|mera naam|मेरा नाम|என் பெயர்)\s+)(\S+(?:\s+(?!hai\b|है)\S+)?)", re.I)
ADDRESS = re.compile(
    r"(?:\b(?:flat|house|plot|door|h\.?\s?no|shop|room|block|tower|building|apartments?|apt|society|nagar|colony|sector|road|"
    r"street|lane|gali|cross|layout|floor|marg|chowk|mohalla|phase|village|enclave|vihar|extension|salai|theru|landmark|near|opposite|behind)\b"
    r"|मकान|फ्लैट|गली|सेक्टर|नगर|कॉलोनी|रोड|मार्ग|के पास|के सामने|தெரு|நகர்|சாலை|காலனி|அருகில்|எதிரில்|வீட்டு எண்)", re.I)


def mask(text: str, known: list[str] | None = None) -> str:
    """Mask names, phones, emails, UPI ids, long numbers and known values (the shipment's own name/address)."""
    if not text:
        return text
    for k in sorted({k.strip() for k in (known or []) if k and len(k.strip()) >= 3}, key=len, reverse=True):
        text = re.sub(re.escape(k), "[PII]", text, flags=re.I)
    text = EMAIL.sub("[EMAIL]", text)
    text = UPI.sub("[EMAIL]", text)
    text = PHONE.sub("[PHONE]", text)
    text = LONGNUM.sub("[NUMBER]", text)
    text = INTRO2.sub(r"\1[NAME]", text)
    text = INTRO.sub(r"\1[NAME]", text)
    text = NAME.sub("[NAME]", text)
    text = NAME_INDIC.sub("[NAME]", text)
    return text


def mask_addresses(text: str) -> str:
    """Replace every sentence that looks like part of an address."""
    parts = re.split(r"([.!?।\n]+)", text)
    return "".join("[ADDRESS]" if ADDRESS.search(p) else p for p in parts)


def known_values(ship: dict) -> list[str]:
    cust, addr = ship.get("customer") or {}, ship.get("address") or {}
    name = cust.get("name") or ""
    line = addr.get("line1") or ""
    return [name, *name.split(), cust.get("phone") or "", line, *[p for p in line.split(",") if len(p.strip()) > 3],
            addr.get("pincode") or "", addr.get("landmark") or ""]


def for_llm(text: str, ship: dict) -> str:
    return mask(mask_addresses(text), known_values(ship))[:600]


class MaskFilter(logging.Filter):
    """Last line of defence: every log record is masked, whoever wrote it."""
    KEYS = re.compile(r"(?i)(bearer\s+|tms_api_key\W+|api[_-]?key\W+)[\w.\-]{6,}")

    def filter(self, record):
        msg = record.getMessage()
        record.msg = self.KEYS.sub(r"\1[KEY]", mask(mask_addresses(msg)))
        record.args = ()
        if record.exc_info:
            # Tracebacks can carry payload values, so keep only the exception type.
            record.msg += f" [{record.exc_info[0].__name__ if record.exc_info[0] else 'error'}]"
            record.exc_info = None
            record.exc_text = None
        return True


def setup_logging():
    h = logging.StreamHandler()
    h.addFilter(MaskFilter())
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # Access logs hold chat tokens and AWBs in URLs, so they are switched off.
    for n in ("uvicorn", "uvicorn.error"):
        logging.getLogger(n).handlers = []
        logging.getLogger(n).propagate = True
    logging.getLogger("uvicorn.access").disabled = True
