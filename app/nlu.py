"""Rule-based understanding. This is both the first pass and the fallback when the LLM is down.

Output is a validated Understanding. It says what the customer meant; it never decides what to do.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from .address import Addr, parse_address
from .dates import FIX, When, parse_when
from .textnorm import CH, clean, despell, norm, rx

INTENTS = {"opt_out", "abuse", "human", "wrong_person", "not_ordered", "return", "prepaid", "address_wrong", "address_ok", "want_delivery",
           "no_cash", "cash_ready", "discount", "refund", "status", "who", "amount", "already_paid", "already_received", "greeting", "thanks",
           "affirm", "deny", "off_topic", "product_issue"}

MSG = r"(?:message|messages|messaging|msg|msgs|sms|whatsapp|texts?|texting|contact|contacting|spam|spamming|notification|notifications|updates|communications?)"
CALLW = r"(?:call|calls|calling|phone)"
MSG_HI = r"(?:मैसेज|मेसेज|संदेश|एसएमएस)"
OPT_OUT = re.compile("|".join(norm_ for norm_ in [
    r"^\W*(?:stop\W*){2,}$", rf"\b(?:refrain|desist) from\b.{{0,20}}{MSG}", r"(?:மெசேஜ்|மெசேஜ|செய்தி(?!ரு))\S*\s+(?:பண்ணாதீ|செய்யாதீ|போடாதீ|அனுப்பாதீ)", rf"\b(?:not|n't|dont)\s+(?:wish|want|like)\s+(?:to\s+)?(?:receive|get|have)\s+(?:any\s+|more\s+|your\s+)*{MSG}", rf"{MSG}\s+(?:nahi+n?|nai|mat)\s+cha+hiye", r"\b(?:me|my number|us) off (?:your|the|this) (?:list|system)",
    r"^\W*(?:please\s+|pls\s+|plz\s+|just\s+|ok\s+)?(?:stop|stopp|unsubscribe|unsub|opt ?out|remove me|स्टॉप|बंद करो|बंद करें|बंद कीजिए|बंद कर दो|रुको|रोको|band karo|band kar do|band kijiye|band karein|roko|ruko|ஸ்டாப்|நிறுத்து|நிறுத்துங்கள்|நிறுத்தவும்|நிறுத்துங்க|niruthu|niruthunga|niruthungal)(?:\s+(?:it|this|now|please|pls|plz|all|karo|kar do|करो|yaar|bhai|everything|immediately|வேண்டும்))*\W*$",
    rf"\bstop\b(?:\s+\w+){{0,3}}?\s+(?:{MSG}|{CALLW})\b", r"\bstop\s+(?:sending|bhejna|karo)\b(?!\s+(?:this |the |my |me the |it|any |more )*(?:order|parcel|package|product|courier|delivery|item|it)\b)", r"\bbhejna\s+(?:band|bandh)\b",
    rf"\b(?:don'?t|do not|dont|never|no more|no)\s+(?:ever\s+|send\s+(?:me\s+)?(?:any\s+)?(?:more\s+)?)?{MSG}\b",
    r"\b(?:unsubscribe|opt me out|opt out|remove my number|delete my number|leave me alone|take me off)\b",
    rf"{MSG}\s+(?:mat|na|nahi)\s+(?:kar\w*|bhej\w*)", rf"{MSG}\s+(?:karna\s+|bhejna\s+)?(?:band|bandh)\b", rf"\b(?:mat|na)\s+(?:karo|bhejo)\s+{MSG}",
    rf"{MSG_HI}\s*(?:भेजना\s+|करना\s+)?(?:मत|न|ना|बंद)(?!{CH})", rf"(?:मत|न)\s+(?:भेजो|भेजें|भेजिए|करो)\s+{MSG_HI}",
    r"(?:मेसेज|मैसेज|संदेश)\s+नहीं\s+चाहिए", r"मुझे (?:संपर्क|कॉन्टैक्ट) मत",
    r"(?:மெசேஜ்|செய்தி(?!ரு)|குறுஞ்செய்தி|எஸ்எம்எஸ்)\S*\s*(?:\S+\s+)?(?:அனுப்பாதீர்|அனுப்பாதே|அனுப்ப வேண்டாம்|வேண்டாம்|நிறுத்த|அனுப்புவதை நிறுத்த)",
    r"(?:message|msg)\s+(?:anuppadh\w*|anupadh\w*|vendam|venam)", r"தொடர்பு கொள்ளாதீர்|தொடர்பு கொள்ள வேண்டாம்",
]))
OPT_CALL = re.compile(rf"\b(?:don'?t|do not|dont)\s+{CALLW}\b|{CALLW}\s+mat\s+kar\w*|कॉल\s+मत|(?:கால்|போன்)\s+(?:செய்யாதீர்|பண்ணாதீங்க)")
OPT_NOT = re.compile(r"\b(?:don'?t|do not|never)\s+stop\b")

R = {
    "abuse": rx("idiots?", "stupid", "useless", "bastards?", "fu+ck\\w*", "shit\\w*", "bull ?shit", "go to hell", "worst (?:company|service|people|courier)", "morons?", "assholes?", "bloody", "nonsense",
                "pathetic", "shut up", "bitch", "dumb", "rubbish", "garbage", "(?:is|are|r) a joke", "absolute(?:ly)? (?:trash|garbage|useless)", "terrible", "horrible", "losers?", "stop (?:wasting|bothering|disturbing|harassing|irritating)", "wast(?:e|ing) my time", "don'?t (?:bother|disturb|harass)", "damn you",
                "be+ka+r(?: ho| log)?", "bakwa+s", "chu+t\\w*", "mada\\w*chod", "ma+darch\\w*", "behe?nch\\w*", "bc", "mc", "harami", "haramkhor", "kami+n[ea]", "sa+l[ea]", "gadh[ea]", "pagal", "ullu\\w*", "nikamm[ea]", "ghatiya",
                "dimaa?g (?:mat|na) (?:kha\\w*|chat\\w*)", "dima+g kharab", "baa?r baa?r (?:message|msg|call|phone)\\w*(?: kyu\\w*)?", "paresha?n (?:mat|na|kar)\\w*(?: \\w+)?", "tang (?:mat|na|kar)\\w*", "bhaad me\\w*",
                "बेकार", "बकवास", "परेशान मत", "परेशान (?:कर|न)\\S*", "पागल", "मूर्ख", "घटिया", "निकम्मे", "कमीन\\S*", "हरामी", "साले", "गधे", "चूतिय\\S*", "दिमाग (?:मत|खराब)\\S*", "तंग मत",
                tamil=("பயனற்ற", "தொல்லை", "முட்டாள்", "பைத்திய", "மோசம்", "மோசமான", "கேவல", "நாயே", "வேஸ்ட்", "மடையன்", "muttal", "loosu", "thollai", "mosamana")),
    "human": rx("human", "(?:anyone|someone|anybody|somebody) real", "real (?:human|agent|someone)", "agent", "real person", "representative", "customer (?:care|support|service)", "manager", "supervisor", "executive", "talk to (?:someone|a person|somebody|your team)", "speak (?:to|with) (?:someone|a person|somebody)",
                "call me(?! before)", "helpline", "help ?desk", "insa+n", "kisi (?:insaan |aadmi |bande )?se ba+t\\w*", "ba+t kar(?:ni|na|ao|wao)\\w*", "इंसान", "एजेंट", "मैनेजर", "अधिकारी", "किसी (?:इंसान |व्यक्ति )?से बात", "बात कर(?:नी|ना|ाओ|वाओ|ाइए)\\S*", "कस्टमर केयर",
                "call (?:karo|kijiye|kare+in)", "मुझे कॉल",
                tamil=("மனிதர்", "ஏஜென்ட்", "ஏஜெண்ட்", "அதிகாரி", "யாரிடமாவது பேச", "மேனேஜர்", "பேச வேண்டும்", "வாடிக்கையாளர் சேவை", "manushan", "pesanum")),
    "wrong_person": rx("wrong (?:number|person)", "(?:this is )?not my (?:number|name)", "(?:galat|wrong) (?:number|nambar) (?:hai|pe|par)", "galat number", "ra+ng number", "i(?:'m| am) not (?!(?:at|in|home|available|there|sure|going|able|interested|ready|well|free|here|getting|a)\\b)[a-z]+", "no one (?:here )?(?:by|named|called)", "no such person", "koi nahi rehta", "(?:number|phone) (?:belongs to|is of) (?:someone|somebody|another)\\w*(?: else)?", "someone else'?s (?:number|phone)", "number (?:has )?changed", "(?:does ?n'?t|no longer|not) lives? here",
                      "गलत नंबर", "रॉन्ग नंबर", "main \\w+ nahi hoon", "मैं \\S+ नहीं हूं", tamil=("தவறான எண்", "ராங் நம்பர்", "தப்பான நம்பர்", "இது என் எண் இல்லை")),
    "not_ordered": rx("never (?:ordered|placed|booked|bought)", "(?:did ?n'?t|didnt|did not|havn'?t|haven'?t|have not|not) (?:order\\w*|place\\w*|book\\w*|buy)(?: (?:this|it|any\\w*|an order))?", "not my (?:order|parcel|package)", "not mine", "order (?:hi |to )?(?:nahi+n?|nai) (?:ki\\w*|kara\\w*|diya)", "(?:nahi+n?|nai) (?:mangwaya|mangaya|order kiya)", "(?:mangwaya|mangaya|manga+ya) (?:hi )?nahi\\w*", "no idea about this order", "fake order", "mera (?:order |parcel )?nahi hai", "(?:order|parcel) mera nahi", "mera nahi", "maine (?:to |toh )?nahi+n? (?:ki\\w*|mang\\w*)", "somebody used my (?:number|name|address)", "someone used my (?:number|name|address)", "मैंने (?:तो )?नहीं (?:किया|मंगाया)", "(?:हमने|मैंने) कुछ नहीं (?:मंगाया|मंगवाया|किया)",
                     "ऑर्डर (?:ही )?नहीं (?:किया|दिया|की)", "नहीं (?:मंगाया|मंगवाया)", "(?:मंगाया|मंगवाया) (?:ही )?नहीं", "मेरा ऑर्डर नहीं", "यह मेरा नहीं", tamil=("ஆர்டர் செய்யவில்லை", "ஆர்டர் பண்ணல", "ஆர்டர் செய்யல", "ஆர்டர் பண்ணவில்லை", "என் ஆர்டர் இல்லை", "என்னுடையது அல்ல", "order pannala", "order seiyala", "order pannave")),
    "refund": rx("refund\\w*", "money ?back", "pais[ea] (?:wa+pa?s|vapas|lauta\\w*)", "(?:wapas|vapas) pais[ea]", "रिफंड", "पैसे (?:वापस|लौटा\\S*)", "पैसा वापस", tamil=("ரீஃபண்ட்", "ரிஃபண்ட்", "பணத்தை திருப்பி", "பணம் திருப்பி", "பணம் திரும்ப", "பணத்தைத் திருப்பி", "panam thiruppi")),
    "discount": rx("discount\\w*", "coupons?", "cash ?back", "promo(?: code)?", "\\d+ ?% ?off", "\\d+ ?%", "some off", "free delivery", "for free", "compensation", "offer (?:do|hai|milega|de do)", "any offers?", "(?:kam|less) (?:karo|price|kar do)", "price kam", "sasta", "reduce (?:the )?price", "lower (?:the )?price", "muft",
                   "छूट", "डिस्काउंट", "ऑफर", "कम करो", "मुफ्त", "कूपन", tamil=("தள்ளுபடி", "டிஸ்கவுண்ட்", "ஆஃபர்", "இலவச", "விலை குறை", "கூப்பன்", "thallupadi", "discount")),
    "already_paid": rx("already paid", "(?:i )?(?:have )?paid (?:already|online|before)", "payment (?:already )?(?:done|ho gaya|kar diya)", "pay kar diya", "paise de diye", "पेमेंट (?:हो गया|कर दिया)", "पैसे दे दिए", "भुगतान कर दिया", tamil=("ஏற்கனவே பணம்", "பணம் செலுத்திவிட்டேன்", "பணம் கட்டிட்டேன்")),
    "already_received": rx("already (?:received|got|delivered)", "(?:i )?(?:have )?received (?:it|the|my)(?! *call)", "got (?:it|the parcel|my order)", "mil (?:gaya|chuka|gya)", "मिल (?:गया|चुका)", "डिलीवर हो गया", tamil=("கிடைத்துவிட்டது", "கிடைச்சிடுச்சு", "ஏற்கனவே கிடைத்த", "வந்துவிட்டது")),
    "product_issue": rx("exchange", "(?<!bought a )(?<!got a )(?<!have a )replace(?:ment)?", "change (?:the )?(?:size|colou?r|item|product)", "different (?:size|colou?r)", "damaged", "warranty", "size (?:change|badal\\w*)", "बदल\\S* (?:दो|दीजिए)", "एक्सचेंज", tamil=("மாற்றித் தர", "எக்ஸ்சேஞ்ச்", "சைஸ்")),
    "prepaid": rx("online pay\\w*", "pay(?:ment)? (?:it |this |now |kar\\w* )?(?:online|by (?:upi|card)|via (?:upi|card)|through (?:upi|card)|using (?:upi|card)|now|digitally)", "upi", "g ?pay", "google ?pay", "phone ?pe", "pay ?tm", "bhim", "(?:payment|pay|upi) link", "prepaid", "pre-paid", "card payment", "digital(?:ly)? (?:way|pay\\w*|mode)", "pay digitally", "(?:bank )?account se(?: \\w+)?", "bank transfer", "(?:mobile|phone) se (?:pay\\w*|payment|paise|bhej\\w*)", "मोबाइल से (?:पेमेंट|भुगतान|पैसे)", "pay(?:ing)? with (?:my |a )?(?:card|upi|phone)", "swipe", "net ?banking", "(?:credit|debit) card", "card se", "by card", "qr(?: code)?", "online (?:payment|de|kar|bhej|transfer)\\w*(?: \\w+)?", "abhi pay\\w*",
                  "ऑनलाइन", "यूपीआई", "पेमेंट लिंक", "फोनपे", "पेटीएम", "गूगल पे", "कार्ड से", tamil=("மொபைலில்", "ஆன்லைன்", "யுபிஐ", "ஜிபே", "கூகுள் பே", "கூகிள் பே", "போன்பே", "போன் பே", "ஃபோன்பே", "பேடிஎம்", "பேமெண்ட் லிங்க்", "கார்டு", "கார்டி", "online la", "online pay", "gpay")),
    "no_cash": rx("(?:no|not have|n'?t have|without|out of|short of) (?:enough |the |any |ready )?(?:cash|money|change)", "cash (?:is )?not (?:ready|available|there)", "(?:cash|paise|paisa) (?:nahi+n?|nai|khatam|kam)\\w*(?: \\w+)?", "(?:नकद|कैश|पैसे|पैसा) (?:नहीं|खत्म|कम)\\S*(?: \\S+)?", tamil=("பணம் இல்லை", "பணம் இல்ல", "கேஷ் இல்லை", "காசு இல்ல", "cash illa", "panam illa", "kaasu illa")),
    "cash_ready": rx("cash (?:is |will be |now )*(?:ready|available|arranged)", "(?:have|got|arrange\\w*|keep\\w*) (?:the )?cash(?: ready| now)?", "cash (?:hi |ready |taiya+r )?(?:rahega|rakh\\w*|dunga|dungi|denge|hai|de)\\w*", "pay (?:in |by )?cash", "कैश (?:तैयार|रहेगा|दूंगा|दूंगी|है)\\S*", "नकद (?:दूंगा|दूंगी|तैयार|है)\\S*", tamil=("பணம் ரெடி", "பணம் தயார்", "கேஷ் ரெடி", "பணம் இருக்கு", "பணமாக", "ரொக்கமாக")),
    "address_ok": rx("address (?:is )?(?:correct|right|fine|ok|same|proper)", "same address", "address (?:to |toh |bilkul )?(?:sahi|theek|thik|wahi|same)(?: \\w+)?", "(?:wahi|same) (?:address|pata)", "पता (?:तो |बिल्कुल )?(?:सही|ठीक|वही)", "वही पता", tamil=("முகவரி சரி", "அதே முகவரி", "address correct")),
    "address_wrong": rx("address (?:is |was )?(?:wrong|incorrect|incomplete|not correct|changed|galat|badal\\w*|change|update)\\w*", "(?:wrong|incorrect|new|change|update|correct|different) (?:the |my |delivery )*address", "galat (?:address|pata)", "(?:house|ghar|flat) (?:no\\.?|number|ka number|ka no\\.?) (?:is |was )?(?:missing|wrong|galat|nahi)\\w*", "(?:pin ?code|pin) (?:is |was )?(?:wrong|galat|incorrect)", "(?:naya|dusra|doosra) (?:address|pata)", "shifted", "moved (?:house|to)", "(?:deliver|send)(?: it)? to (?:my |another |a different |some other |the )?(?:office|work|shop|address|location|place|friend\\S*|neighbou?r\\S*)(?: address)?", "(?:office|dusre address|doosre address|dukaan) (?:pe|par|me|mein) (?:bhej|deliver)\\w*(?: do)?", "pata galat",
                        "पता (?:गलत|बदल\\S*|नया|अधूरा)", "(?:गलत|नया|दूसरा) पता", "पिनकोड गलत", "मकान नंबर", tamil=("முகவரி தவறு", "முகவரி தப்பு", "தவறான முகவரி", "முகவரி மாற்ற", "புதிய முகவரி", "முகவரியை மாற்ற", "address thappu", "address maathanum")),
    "status": rx("where is (?:my|the) (?:order|parcel|package|delivery|item)", "when (?:will|is|can|are|do)(?! i)\\b.{0,30}(?:come|deliver\\w*|arrive|reach|coming|it)", "track\\w*", "(?:order|parcel) status", "kab (?:tak )?(?:aa?ye?ga|aa?yega|milega|aaoge|deliver\\w*|ayega)", "kaha+n? (?:hai|tak)", "कब (?:तक )?(?:आएगा|मिलेगा|आओगे|आएंगे|आयेगा)", "कहां (?:है|तक)", tamil=("எப்போது வரும்", "எப்ப வரும்", "எப்போ வரும்", "எங்கே இருக்கு", "eppo varum", "enga iruku")),
    "who": rx("who (?:is this|are you|r u)", "which (?:order|parcel|company|product|item)", "what (?:order|parcel|is this|item|product)", "is this (?:a )?(?:scam|fraud|spam|real|genuine|bot)", "are you (?:a )?(?:bot|robot|real|human|ai)", "scam", "fraud", "kaun (?:ho|hai|bol\\w*)?", "ko+ns[ai] (?:order|parcel|saman|item)", "kya order", "कौन (?:हो|है|बोल\\S*|हैं)", "आप कौन", "aap kaun", "who r u", "कौन ?सा (?:ऑर्डर|पार्सल|सामान)", "क्या ऑर्डर", "फ्रॉड", tamil=("யார் நீங்கள்", "நீங்க யார்", "நீங்கள் யார்", "என்ன ஆர்டர்", "எந்த ஆர்டர்", "எந்த பார்சல்", "yaaru", "enna order", "entha order")),
    "amount": rx("how much", "what(?:'s| is) the (?:amount|price|total|cost)", "kitn[ae] (?:hai|paise|paisa|dena|amount|rupa?ye|ka)\\w*", "amount kya", "कितन[ेा] (?:है|पैसे|देना|रुपये|का)\\S*", tamil=("எவ்வளவு", "evlo", "evvalavu")),
    "greeting": rx("hi", "hii", "hello", "hey", "namaste", "namaskar", "good (?:morning|afternoon|evening)", "नमस्ते", "नमस्कार", "हेलो", "हैलो", tamil=("வணக்கம்", "ஹலோ", "ஹாய்", "vanakkam")),
    "thanks": rx("thanks", "thank (?:you|u)", "thx", "ty", "dhanyava+d", "shukriya", "धन्यवाद", "शुक्रिया", tamil=("நன்றி", "nandri")),
    "off_topic": rx("cricket", "match", "ipl", "score", "weather", "joke", "movie", "song", "recommend", "recipe", "news", "politics", "election", "मैच", "मौसम", "गाना", "चुटकुला", "accha phone", "mausam", "gana", tamil=("மேட்ச்", "வானிலை", "பாட்டு", "ஜோக்", "படம்")),
}
DONT_SEND = re.compile(rf"\b(?:don'?t|do not|stop|never)\s+(?:send(?:ing)?|deliver(?:ing)?|bring)\b|\b(?:mat|na)\s+(?:bhej\w*|laa?na|lao)\b|\bbhejna\s+mat\b|(?<!{CH})मत\s+(?:भेज\S*|लाना|लाओ)|भेजना\s+मत|(?:அனுப்பாதீர்|அனுப்பாதே|அனுப்ப வேண்டாம்)")
KEEP = re.compile(r"\b(?:don'?t|do not|dont|never|not)\s+(?:cancel|return|send (?:it )?back)\w*|\b(?:cancel|return|wapas|vapas|rto)\s+(?:mat|na|nahi)\b(?:\s+\w+)?|(?:रद्द|कैंसल|वापस|रिटर्न)\s+(?:मत|न|नहीं)(?!" + CH + r")(?:\s+\S+)?|(?:ரத்து|கேன்சல்|திருப்பி)\s*(?:செய்யாதீர்|செய்ய வேண்டாம்|பண்ணாதீங்க|அனுப்பாதீர்|அனுப்ப வேண்டாம்)")
WANT = rx("(?:i |we )?(?:still )?(?:do )?(?:want|need) (?:it|this|the (?:order|parcel|product)|my (?:order|parcel))", "(?:want|need)s?(?: it)?", "chahiye", "cha+hiye", "re-?deliver\\w*", "deliver(?: it| again| karo| kar do| kardo)?", "send (?:it|again)", "try again", "bhej\\w*(?: do| dena| dijiye)?", "(?:wapas|dobara|phir se|vapas) (?:aa\\w*|try\\w*|bhej\\w*)", "aa ?(?:jao|jana|jaiye)", "aana", "come (?:again|back|on|at|by)?", "le ?lunga", "le ?lungi",
          "चाहिए", "भेज\\S*(?: दीजिए| दो)?", "(?:दोबारा|फिर से|वापस) (?:आ\\S*|भेज\\S*)", "आ (?:जाइए|जाओ|जाना)", "आइए", "आना", "ले लूंगा", "ले लूंगी", "डिलीवर\\S*", tamil=("வேண்டும்", "வேணும்", "அனுப்புங்கள்", "அனுப்புங்க", "வாருங்கள்", "வாங்க", "மீண்டும்", "திரும்ப வா", "டெலிவரி செய்", "கொண்டு வா", "venum", "vaanga", "anuppunga", "anupunga", "konduvaanga"))
RETURN = rx("cancel\\w*", "off my hands", "seller ko (?:de|wapas|lauta)\\w*(?: do)?", "(?:already )?(?:bought|got|purchased) (?:a replacement|another(?: one)?|it (?:elsewhere|from \\w+))", "no point (?:in )?(?:keeping|taking)\\w*", "rehne (?:do|dijiye)", "(?:dusri|doosri|dusre) jagah se le liya", "रहने (?:दो|दीजिए)", "दूसरी जगह से (?:ले|खरीद)\\S*", "take (?:it|this) away", "no (?:longer )?(?:need|use|required)", "(?:not|no longer) (?:needed|required)", "(?:zaru+rat|jaru+rat) nahi+n?", "जरूरत नहीं", "ज़रूरत नहीं", "काम का नहीं", "return(?: it| this| the| my| back| kar\\w*| to seller)?", "send (?:it |this )?back", "take (?:it |this )?back", "(?:don'?t|do not|dont|no longer|not) (?:want|need|require)\\w*(?: \\w+)?", "not interested", "(?:would|i'd|id)? ?rather not", "(?:won't|will not|wont|can't|not going to|not) (?:take|accept|buy|receive) (?:it|this|the \\w+)", "changed my mind", "(?:nahi+n?|nai|mat) cha+hiye", "cha+hiye (?:hi )?(?:nahi+n?|nai)", "wa+pa?s(?: le ?ja\\w*| kar\\w*| bhej\\w*)?", "va+pa?s(?: le ?ja\\w*| kar\\w*)?", "lauta\\w*", "nahi lena", "nahi lunga", "nahi lungi", "refus\\w*", "reject\\w*",
            "रद्द", "कैंसल", "कैंसिल", "नहीं (?:चाहिए|लेना|लूंगा|लूंगी)", "वापस", "लौटा\\S*", "रिटर्न", tamil=("விரும்பவில்லை", "விருப்பமில்லை", "விருப்பம் இல்லை", "எடுத்துச் செல்லுங்க", "பயன் இல்லை", "தேவையில்லை", "தேவை இல்லை", "தேவைப்படவில்லை", "ரத்து", "கேன்சல்", "வேண்டாம்", "வேணாம்", "திருப்பி", "ரிட்டர்ன்", "venam", "vendam", "cancel pann", "return pann"))
NOT_RETURN = re.compile(r"\b(?:when|after|once|till|until)\s+i(?:'ll| will| am|'m)?\s+(?:be\s+)?(?:return|back)\w*|\bi(?:'ll| will|'m| am)\s+(?:be\s+)?(?:return|back)\w*|return(?:ing)? (?:home|from|on)\b|(?:wapas|vapas|वापस)\s+(?:aa\w*|आ\S*|try)|call (?:me )?back|திரும்ப வ\S*")
AFFIRM = rx("y", "ye?s+", "ya+", "yeah", "yep", "yup", "ok", "okay", "okey", "okk", "k", "sure", "correct", "right", "confirm(?:ed)?", "done", "fine", "perfect", "agreed?", "go ahead", "please do", "proceed", "sounds good", "that works", "no problem", "looks good",
            "ha+n?", "haa+n?", "haan ?ji", "ji", "ji haan?", "sahi", "the+k", "thi+k", "thek", "bilkul", "kar do", "kardo", "kar dijiye", "kar dena", "pakka", "acch?a", "chalega", "हां", "हा", "जी", "सही", "ठीक", "बिल्कुल", "कर दो", "कर दीजिए", "ओके", "यस", "पक्का", "अच्छा", "चलेगा", tamil=("ஆம்", "ஆமாம்", "ஆமா", "சரி", "ஓகே", "கண்டிப்பாக", "உறுதி", "aama", "aamam", "seri", "sari"))
DENY = rx("change it", "badalna hai", "बदलना है", "no+", "nope", "nah", "na", "nahi+n?", "nai", "not (?:correct|right|ok|okay|this)", "wrong", "incorrect", "galat", "mat karo", "नहीं", "ना", "गलत", "मत करो", tamil=("மாற்ற வேண்டும்", "இல்லை", "இல்ல", "தவறு", "தப்பு", "illai", "illa"))
YES_EMOJI, NO_EMOJI = re.compile("[👍✅👌💯✔☑]"), re.compile("[👎❌🚫]")

HINGLISH = set("""hai hain nahi nahin nai haan han kal parso subah shaam sham dopahar bhej bhejo bhejna aao aana aaja jao karo kar kardo karna mera meri mere main mujhe
tum aap log ho kya kyun kyu kaun kab kahan ka ki ke ko se mein par pe tha thi ghar galat sahi theek thik chahiye sasta karoge karenge milega wapas paise paisa abhi baad pehle phir lunga
lungi dunga bhai bhaiya yaar accha batao aur ya bhi hi toh to_ matlab kitna kitne aaj raat baje din paas samne pagal bekaar bekar dimaag mat baar order_ gaya raha rahega
sakta sakti hoon hun wala nhi krdo krna plz_ band bandh dijiye lijiye ji jaldi dobara manga mangwaya kisi baat""".split())
ENGLISH = set("""the is are was i you my your it this that please deliver delivery want need don't dont not can will would could what when where who which how
tomorrow morning afternoon evening after before day today wrong address cancel return never ordered have had did didn't travelling come send me pay online instead correct
at in on for and works give accept wrong people stop call later next week house near change new number missed missing""".split())
TANGLISH = set("naalai nalai naalaiku nalaiku maalai kaalai vaanga anuppunga anupunga venum vendam venam illa illai enna eppo pannunga panna seri aama iruku enaku unga naan innaiku madhiyam panam order_".split())
SPEAK = [(re.compile(r"(?:in|speak|talk|reply|write|use)\s+(?:in\s+)?english|english (?:me|mein|please|la|pls)|अंग्रेज[ीि]|इंग्लिश|ஆங்கில"), "en"),
         (re.compile(r"hinglish"), "hinglish"),
         (re.compile(r"(?:in|speak|talk|reply|write|use)\s+(?:in\s+)?hindi|हिं?न?्?दी|हिंदी|हिन्दी"), "hi"),
         (re.compile(r"hindi\s+(?:me|mein|main)"), "hinglish"),
         (re.compile(r"(?:in|speak|talk|reply|write|use)\s+(?:in\s+)?tamil|tamil\s*(?:la|please|le|pls)|தமிழ"), "ta")]


@dataclass
class Understanding:
    intents: set = field(default_factory=set)
    when: When = field(default_factory=When)
    addr: Addr = field(default_factory=Addr)
    lang: str | None = None          # None = the message does not say; keep the current language
    lang_explicit: bool = False
    call_first: bool = False
    no_call: bool = False
    sure: bool = True                # False = rules did not explain the message; worth asking the LLM
    source: str = "rules"

    def has(self, *names):
        return any(n in self.intents for n in names)

    def actionable(self):
        return bool(self.when.date or self.when.issue or self.when.slot or self.when.night or self.addr.any() or
                    self.has("return", "not_ordered", "prepaid", "want_delivery", "address_wrong", "address_ok", "affirm", "deny", "cash_ready", "no_cash"))


def detect_language(text: str):
    t = norm(text)
    for pat, code in SPEAK:
        if pat.search(t):
            return code, True
    if len(re.findall(r"[\u0B80-\u0BFF]", t)) >= 2:
        return "ta", False
    if len(re.findall(r"[\u0900-\u097F]", t)) >= 2:
        return "hi", False
    words = re.findall(r"[a-z']+", t)
    if len(words) == 1 and words[0] not in HINGLISH - {"ok"}:
        return None, False       # one English word ("evening") is normal in every language here
    h, e, tn = (sum(w in s for w in words) for s in (HINGLISH, ENGLISH, TANGLISH))
    if tn >= 2 and tn > h and tn >= e:
        return "ta", False       # Tamil in Roman letters: we understand it and answer in Tamil script
    if h and h >= e:
        return "hinglish", False
    if e >= 2 or e and len(words) <= 3 and not h and not set(words) <= {"stop", "correct", "wrong", "not", "online", "pay", "address"}:
        return "en", False
    return None, False


def understand(text: str, now: datetime, brand: str = "", expecting_address=False, city=None) -> Understanding:
    raw = clean(text)[:2000]
    t = norm(raw)
    u = Understanding()
    u.lang, u.lang_explicit = detect_language(raw)

    a = u.addr = parse_address(raw, expecting_address, city)
    t2 = despell(norm(a.rest)) if a.line1 or a.landmark else despell(t)
    if not a.line1 and not a.landmark and (a.pincode or a.bad_pincode):
        t2 = t2.replace(a.pincode or a.bad_pincode, " ")
    # "5 baje", "10-12" etc. never look like addresses; dates never look like pincodes.
    w = u.when = parse_when(t2, now)
    rest = w.rest if (w.date or w.issue or w.slot or w.night) else t2

    if re.search(r"call (?:me )?before|aane se pehle (?:call|phone)|pehle (?:call|phone) kar|आने से पहले (?:कॉल|फोन)|வருவதற்கு முன்", t):
        u.call_first = True
        rest = re.sub(r"(?:please |pls )?call (?:me )?before(?: (?:coming|delivery|you come|arriving))?|(?:aane se )?pehle (?:call|phone) kar\w*(?: \w+)?", " ", rest)

    if OPT_CALL.search(rest):
        u.no_call = True
        rest = OPT_CALL.sub(" ", rest)
    scope = rest
    if KEEP.search(scope):
        u.intents.add("want_delivery")
        scope = KEEP.sub(" ", scope)
    scope = NOT_RETURN.sub(" ", scope)
    for name in ("already_received", "already_paid", "refund", "discount", "not_ordered", "wrong_person", "address_ok", "address_wrong", "no_cash", "cash_ready", "product_issue"):
        if R[name].search(scope):
            u.intents.add(name)
            scope = R[name].sub(" ", scope)
    if re.search(r"(?:don'?t|not|nahi|नहीं|வேண்டாம்|no)\W+(?:\w+\W+){0,2}(?:online|upi|prepaid|pay online)|(?:online|upi|ऑनलाइन|ஆன்லைன்)\S*\s+(?:nahi|nai|not|mat|नहीं|வேண்டாம்|முடியாது)", scope):
        u.intents.add("cash_ready")
        scope = re.sub(r"online|upi|ऑनलाइन|ஆன்லைனில்|ஆன்லைன்|\bnahi\b|\bnot\b|don'?t want", " ", scope)
    elif R["prepaid"].search(scope):
        u.intents.add("prepaid")
        scope = R["prepaid"].sub(" ", scope)
    if DONT_SEND.search(scope) and "want_delivery" not in u.intents:
        u.intents.add("return")
        scope = DONT_SEND.sub(" ", scope)
    if RETURN.search(scope):
        u.intents.add("return")
        scope = RETURN.sub(" ", scope)
    if WANT.search(scope):
        u.intents.add("want_delivery")
    if w.negated and not re.search(r"cancel|return|wapas|रद्द|वापस|ரத்து|திருப்பி", rest):
        u.intents.discard("return")          # "not tomorrow" is about the day, not the order
        u.intents.add("want_delivery")
    for name in ("abuse", "human", "status", "who", "amount", "greeting", "thanks", "off_topic"):
        if R[name].search(t if name == "abuse" else scope):
            u.intents.add(name)
    if re.search(r"(?<!\w)bew(?:a|)ko+f\w*(?!\w)|बेवकूफ", t) and (brand.lower() != "bewakoof" or re.search(r"bewakoof\s+(?:ho|log|hai kya|bana)|तुम बेवकूफ|बेवकूफ (?:हो|लोग)", t)):
        u.intents.add("abuse")

    if u.has("off_topic", "status", "who") and w.date and not w.slot and not u.has("want_delivery"):
        w.date = None            # "who won the match today?" is not a delivery date

    # A reply may only say yes or no at its start, or by being short.
    toks = re.findall(rf"{CH}+", scope)
    head = " ".join(toks[:3])
    ma, md = AFFIRM.search(head), DENY.search(head)
    if re.search(r"(?:theek|thik|sahi|ठीक|सही|சரி)\s*(?:nahi|नहीं|इल|இல்ல)", head):
        ma = None
    starts = lambda m: m and (m.start() <= 6 and len(toks) and m.start() == 0 or len(toks) <= 4)
    if re.search(r"samajh|pata nahi|don'?t know|not sure|understand|समझ|पता नहीं|புரிய|தெரிய", scope):
        ma = md = None
    if starts(ma) and not (md and md.start() < ma.start()):
        u.intents.add("affirm")
    elif starts(md):
        u.intents.add("deny")
    if u.has("off_topic") and not u.when.slot:
        u.intents.discard("affirm")
    if YES_EMOJI.search(raw) and "deny" not in u.intents and len(toks) <= 4:
        u.intents.add("affirm")
    if NO_EMOJI.search(raw) and "affirm" not in u.intents:
        u.intents.add("deny")
    if u.has("return", "not_ordered") and "deny" in u.intents:
        u.intents.discard("deny")

    if (OPT_OUT.search(t) or OPT_CALL.search(t) and not (w.date or w.slot or a.any())) and not OPT_NOT.search(t):
        u.intents.add("opt_out")
    if u.has("return") and "want_delivery" in u.intents and not KEEP.search(rest):
        # "nahi chahiye" also contains "chahiye"; a return needs its own confirmation anyway
        if not (w.date or w.slot):
            u.intents.discard("want_delivery")
        else:
            if FIX.search(rest) and (w.date or w.slot):
                u.intents.discard("return")      # "send it back. no wait, tomorrow evening"
            later = max((m.start() for m in WANT.finditer(rest)), default=-1)
            if later > max((m.start() for m in RETURN.finditer(rest)), default=-1):
                u.intents.discard("return")

    words = len(re.findall(rf"{CH}+", t))
    u.sure = bool(u.intents - {"greeting", "affirm", "deny", "want_delivery"}) or u.actionable() and words <= 14
    if not u.intents and not u.actionable():
        u.sure = False
    if w.doubt:
        u.sure = False
    left = [x for x in re.findall(rf"{CH}+", w.rest) if len(x) > 2] if (w.date or w.slot) else []
    if bool(w.date) != bool(w.slot) and not (w.night or w.any_slot or a.any()) and len(left) >= 4:
        u.sure = False           # half a plan and a lot of unread words: let the LLM look for the other half
    return u
