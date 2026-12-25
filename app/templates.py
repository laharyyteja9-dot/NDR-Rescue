"""Every sentence the bot can say, in four languages. The LLM never writes customer-facing text.

The main hi replies were reviewed by a Hindi speaker. ta still needs a native review before a real rollout.
"""
L = ("en", "hinglish", "hi", "ta")
DAYS = {"en": "Mon Tue Wed Thu Fri Sat Sun".split(), "hinglish": "Mon Tue Wed Thu Fri Sat Sun".split(),
        "hi": "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split(),
        "ta": "திங்கள் செவ்வாய் புதன் வியாழன் வெள்ளி சனி ஞாயிறு".split()}
MON = {"en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), "hinglish": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
       "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
       "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split()}
SLOT = {"morning": ("morning", "subah", "सुबह", "காலை"), "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
        "evening": ("evening", "shaam", "शाम", "மாலை")}
OR = dict(zip(L, (" or ", " ya ", " या ", " அல்லது ")))
AND = dict(zip(L, (" and ", " aur ", " और ", " மற்றும் ")))

T = {
 "open_friendly": ("Hi {name}! 👋", "Hi {name}! 👋", "नमस्ते {name}! 👋", "வணக்கம் {name}! 👋"),
 "open_formal": ("Dear {name},", "Namaste {name} ji,", "नमस्ते {name} जी,", "வணக்கம் {name},"),
 "open_id": ("This is Dellivery's delivery assistant, about your {brand} order ({item}).",
             "Main Dellivery ka delivery assistant hoon, aapke {brand} order ({item}) ke baare mein.",
             "मैं Dellivery का डिलीवरी असिस्टेंट हूँ, आपके {brand} ऑर्डर ({item}) के बारे में।",
             "நான் Dellivery டெலிவரி உதவியாளர், உங்கள் {brand} ஆர்டர் ({item}) பற்றி."),
 "why_CUSTOMER_NOT_REACHABLE": ("Our courier could not reach you. Do you still want it? If yes, which day and time suits you?",
             "Courier aap tak pahunch nahi paya. Kya aapko order chahiye? Agar haan, toh kaunsa din aur time theek rahega?",
             "हमारा कूरियर आप तक नहीं पहुँच पाया। क्या आपको ऑर्डर चाहिए? अगर हाँ, तो कौन सा दिन और समय ठीक रहेगा?",
             "எங்கள் கூரியரால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. ஆர்டர் வேண்டுமா? வேண்டும் என்றால், எந்த நாள், எந்த நேரம் வசதி?"),
 "why_FUTURE_DELIVERY_REQUESTED": ("You asked us to deliver later. Which day and time suits you: morning, afternoon or evening?",
             "Aapne baad mein delivery ke liye kaha tha. Kaunsa din aur time theek rahega: subah, dopahar ya shaam?",
             "आपने बाद में डिलीवरी के लिए कहा था। कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
             "பிறகு டெலிவரி செய்யச் சொன்னீர்கள். எந்த நாள், எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?"),
 "why_COD_NOT_READY": ("The payment was not ready at delivery. Would you like to pay online instead, or keep cash ready and pick a new day?",
             "Delivery ke time cash ready nahi tha. Kya aap online pay karna chahenge, ya cash ready rakhkar naya din chunenge?",
             "डिलीवरी के समय नकद तैयार नहीं था। क्या आप ऑनलाइन भुगतान करना चाहेंगे, या नकद तैयार रखकर नया दिन चुनेंगे?",
             "டெலிவரி நேரத்தில் பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா, அல்லது பணத்தைத் தயாராக வைத்து வேறு நாளைத் தேர்வு செய்கிறீர்களா?"),
 "why_CUSTOMER_REFUSED": ("The courier told us the order was not accepted. Do you still want it?",
             "Courier ne bataya ki order accept nahi hua. Kya aapko yeh order abhi bhi chahiye?",
             "कूरियर ने बताया कि ऑर्डर स्वीकार नहीं हुआ। क्या आपको यह ऑर्डर अब भी चाहिए?",
             "ஆர்டர் ஏற்கப்படவில்லை என்று கூரியர் தெரிவித்தார். இந்த ஆர்டர் இன்னும் வேண்டுமா?"),
 "why_ADDRESS_ISSUE": ("The courier could not find your address.", "Courier ko aapka address nahi mila.", "कूरियर को आपका पता नहीं मिला।", "கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை."),
 "why_OTHER": ("We could not deliver it. Which day and time suits you for another attempt?", "Delivery nahi ho payi. Dobara delivery ke liye kaunsa din aur time theek rahega?",
             "डिलीवरी नहीं हो पाई। दोबारा डिलीवरी के लिए कौन सा दिन और समय ठीक रहेगा?", "டெலிவரி செய்ய முடியவில்லை. மீண்டும் முயற்சிக்க எந்த நாள், எந்த நேரம் வசதி?"),
 "footer": ("You can reply in English, हिंदी, Hinglish or தமிழ். Reply STOP to opt out.", "Messages band karne ke liye STOP likhein.", "संदेश बंद करने के लिए STOP लिखें।", "செய்திகளை நிறுத்த STOP என்று அனுப்பவும்."),
 "ask_line1": ("your house/flat number and street", "ghar/flat number aur gali", "घर/फ़्लैट नंबर और गली", "வீடு/பிளாட் எண் மற்றும் தெரு"),
 "ask_landmark": ("a nearby landmark", "paas ka landmark", "पास का लैंडमार्क", "அருகிலுள்ள அடையாளம்"),
 "ask_pincode": ("the 6-digit pincode", "6 digit ka pincode", "6 अंकों का पिनकोड", "6 இலக்க பின்கோடு"),
 "ask_address": ("Please send {fields}.", "Kripya {fields} bhejein.", "कृपया {fields} भेजें।", "தயவுசெய்து {fields} அனுப்புங்கள்."),
 "bad_pin": ("{pin} is not a valid pincode. It should have 6 digits.", "{pin} sahi pincode nahi hai. Pincode 6 digit ka hota hai.", "{pin} सही पिनकोड नहीं है। पिनकोड 6 अंकों का होता है।", "{pin} சரியான பின்கோடு அல்ல. பின்கோடு 6 இலக்கங்கள் இருக்க வேண்டும்."),
 "unserved_pin": ("Sorry, we do not deliver to pincode {pin}. Please check it, or send another address.", "Sorry, pincode {pin} par hum deliver nahi karte. Kripya check karein ya doosra address bhejein.",
             "क्षमा करें, हम पिनकोड {pin} पर डिलीवरी नहीं करते। कृपया जाँचें या दूसरा पता भेजें।", "மன்னிக்கவும், பின்கோடு {pin} பகுதிக்கு நாங்கள் டெலிவரி செய்வதில்லை. சரிபார்க்கவும் அல்லது வேறு முகவரியை அனுப்பவும்."),
 "ask_when": ("Which day and time suits you: morning, afternoon or evening? Available days: {days}.", "Kaunsa din aur time theek rahega: subah, dopahar ya shaam? Available din: {days}.",
             "कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम? उपलब्ध दिन: {days}।", "எந்த நாள், எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை? கிடைக்கும் நாட்கள்: {days}."),
 "ask_day": ("Which day suits you? Available days: {days}.", "Kaunsa din theek rahega? Available din: {days}.", "कौन सा दिन ठीक रहेगा? उपलब्ध दिन: {days}।", "எந்த நாள் வசதி? கிடைக்கும் நாட்கள்: {days}."),
 "ask_slot": ("What time on {date}: {slots}?", "{date} ko kis time: {slots}?", "{date} को किस समय: {slots}?", "{date} அன்று எந்த நேரம்: {slots}?"),
 "no_sunday": ("We do not deliver on Sundays.", "Sunday ko delivery nahi hoti.", "रविवार को डिलीवरी नहीं होती।", "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை."),
 "past": ("That day has already passed.", "Woh din nikal chuka hai.", "वह दिन बीत चुका है।", "அந்த நாள் கடந்துவிட்டது."),
 "too_far": ("I can only book up to 3 days ahead.", "Main sirf agle 3 din tak book kar sakta hoon.", "मैं केवल अगले 3 दिनों तक बुक कर सकता हूँ।", "அடுத்த 3 நாட்களுக்குள் மட்டுமே பதிவு செய்ய முடியும்."),
 "vague": ("I need an exact day to book it.", "Book karne ke liye exact din chahiye.", "बुक करने के लिए निश्चित दिन चाहिए।", "பதிவு செய்ய சரியான நாள் தேவை."),
 "slot_gone": ("The {slot} slot is no longer available on {date}.", "{date} ko {slot} ka slot ab available nahi hai.", "{date} को {slot} का स्लॉट अब उपलब्ध नहीं है।", "{date} அன்று {slot} நேரம் இனி கிடைக்காது."),
 "no_night": ("We do not deliver at night. The latest slot is evening.", "Raat ko delivery nahi hoti. Sabse late slot shaam ka hai.", "रात में डिलीवरी नहीं होती। सबसे देर का स्लॉट शाम का है।", "இரவில் டெலிவரி இல்லை. கடைசி நேரம் மாலை."),
 "confirm": ("Please check:\n{lines}\nIs this correct? Reply YES to confirm, or tell me what to change.", "Kripya check karein:\n{lines}\nKya yeh sahi hai? Confirm karne ke liye HAAN likhein, ya batayein kya badalna hai.",
             "कृपया जाँच लें:\n{lines}\nक्या यह सही है? पुष्टि के लिए हाँ लिखें, या बताएँ क्या बदलना है।", "தயவுசெய்து சரிபார்க்கவும்:\n{lines}\nஇது சரியா? உறுதிப்படுத்த ஆம் என்று அனுப்பவும், அல்லது எதை மாற்ற வேண்டும் என்று சொல்லவும்."),
 "l_reattempt": ("• Delivery: {date}, {slot}", "• Delivery: {date}, {slot}", "• डिलीवरी: {date}, {slot}", "• டெலிவரி: {date}, {slot}"),
 "l_address": ("• New address: {address}", "• Naya address: {address}", "• नया पता: {address}", "• புதிய முகவரி: {address}"),
 "l_prepaid": ("• Payment: change from cash to online", "• Payment: cash se online", "• भुगतान: नकद से ऑनलाइन", "• கட்டணம்: ரொக்கத்திலிருந்து ஆன்லைனுக்கு"),
 "confirm_rto": ("I will cancel the delivery and return this order to {brand}. This cannot be undone. Is that correct? Reply YES to confirm.",
             "Main delivery cancel karke order {brand} ko wapas bhej dunga. Yeh baad mein badla nahi ja sakta. Kya yeh sahi hai? Confirm karne ke liye HAAN likhein.",
             "मैं डिलीवरी रद्द करके ऑर्डर {brand} को वापस भेज दूँगा। इसे बाद में बदला नहीं जा सकता। क्या यह सही है? पुष्टि के लिए हाँ लिखें।",
             "டெலிவரியை ரத்து செய்து ஆர்டரை {brand} நிறுவனத்திற்குத் திருப்பி அனுப்புகிறேன். இதை மாற்ற முடியாது. இது சரியா? உறுதிப்படுத்த ஆம் என்று அனுப்பவும்."),
 "not_ordered": ("Sorry about that. Sometimes a family member places the order.", "Sorry. Kabhi kabhi ghar ka koi aur order kar deta hai.", "क्षमा करें। कभी-कभी घर का कोई और सदस्य ऑर्डर कर देता है।", "மன்னிக்கவும். சில நேரங்களில் குடும்பத்தில் வேறொருவர் ஆர்டர் செய்திருக்கலாம்."),
 "done_reattempt": ("Done. Your delivery is booked for {date}, {slot}. Please keep your phone on.", "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. Phone on rakhein.",
             "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। कृपया फ़ोन चालू रखें।", "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} பதிவு செய்யப்பட்டது. போனை ஆன் செய்து வைக்கவும்."),
 "done_address": ("Done. Your address is updated and the courier will see it.", "Ho gaya. Aapka address update ho gaya hai, courier ko dikh jayega.", "हो गया। आपका पता अपडेट हो गया है, कूरियर को दिख जाएगा।", "முடிந்தது. உங்கள் முகவரி புதுப்பிக்கப்பட்டது, கூரியருக்குத் தெரியும்."),
 "done_prepaid": ("Done. Your order is changed to online payment. Dellivery's system will send you the payment link.", "Ho gaya. Order online payment par badal gaya hai. Dellivery ka system aapko payment link bhejega.",
             "हो गया। ऑर्डर ऑनलाइन भुगतान में बदल गया है। Dellivery का सिस्टम आपको पेमेंट लिंक भेजेगा।", "முடிந்தது. ஆர்டர் ஆன்லைன் கட்டணத்திற்கு மாற்றப்பட்டது. Dellivery அமைப்பு கட்டண இணைப்பை அனுப்பும்."),
 "done_rto": ("Done. The delivery is cancelled and the order will go back to {brand}. Thank you for telling us.", "Ho gaya. Delivery cancel ho gayi hai aur order {brand} ko wapas jayega. Batane ke liye dhanyavaad.", "हो गया। डिलीवरी रद्द हो गई है और ऑर्डर {brand} को वापस जाएगा। बताने के लिए धन्यवाद।", "முடிந்தது. டெலிவரி ரத்து செய்யப்பட்டது, ஆர்டர் {brand} நிறுவனத்திற்குத் திரும்பும். தெரிவித்ததற்கு நன்றி."),
 "more_day": ("If you want a particular delivery day, just tell me.", "Agar koi khaas din chahiye toh bata dein.", "अगर कोई ख़ास दिन चाहिए तो बता दें।", "குறிப்பிட்ட நாள் வேண்டுமென்றால் சொல்லுங்கள்."),
 "processing": ("Your request is being processed, but it is not confirmed yet. I will message you here once it is.", "Aapki request process ho rahi hai, abhi confirm nahi hui hai. Confirm hote hi yahan message karunga.",
             "आपका अनुरोध प्रोसेस हो रहा है, अभी पुष्टि नहीं हुई है। पुष्टि होते ही मैं यहाँ संदेश भेजूँगा।", "உங்கள் கோரிக்கை செயலாக்கத்தில் உள்ளது, இன்னும் உறுதியாகவில்லை. உறுதியானதும் இங்கே தெரிவிக்கிறேன்."),
 "rejected": ("Sorry, the system did not accept this. Our team will check it and message you.", "Sorry, system ne yeh accept nahi kiya. Hamari team check karke message karegi.", "क्षमा करें, सिस्टम ने इसे स्वीकार नहीं किया। हमारी टीम जाँच करके संदेश भेजेगी।", "மன்னிக்கவும், கணினி இதை ஏற்கவில்லை. எங்கள் குழு சரிபார்த்துத் தெரிவிக்கும்."),
 "rejected_retry": ("Sorry, that could not be booked. Please choose another day or time. Available days: {days}.", "Sorry, yeh book nahi ho paya. Koi aur din ya time chunein. Available din: {days}.", "क्षमा करें, यह बुक नहीं हो पाया। कोई और दिन या समय चुनें। उपलब्ध दिन: {days}।", "மன்னிக்கவும், இதைப் பதிவு செய்ய முடியவில்லை. வேறு நாள் அல்லது நேரத்தைத் தேர்வு செய்யவும். கிடைக்கும் நாட்கள்: {days}."),
 "already_booked": ("This is already done, so there is nothing more to confirm. {summary}", "Yeh pehle hi ho chuka hai, dobara confirm karne ki zaroorat nahi. {summary}", "यह पहले ही हो चुका है, दोबारा पुष्टि की ज़रूरत नहीं। {summary}", "இது ஏற்கனவே முடிந்துவிட்டது, மீண்டும் உறுதிப்படுத்தத் தேவையில்லை. {summary}"),
 "no_double": ("Your order already has a confirmed update, so I cannot change it here. I have passed your request to our team. They will check it with the courier.", "Aapke order par ek update pehle se confirm hai, isliye main yahan badal nahi sakta. Maine aapki request team ko de di hai. Woh courier se check karenge.",
             "आपके ऑर्डर पर एक अपडेट पहले से पक्का है, इसलिए मैं यहाँ बदल नहीं सकता। मैंने आपका अनुरोध टीम को दे दिया है। वे कूरियर से जाँच करेंगे।", "உங்கள் ஆர்டரில் ஏற்கனவே ஒரு மாற்றம் உறுதியாகிவிட்டது, எனவே இங்கே மாற்ற முடியாது. உங்கள் கோரிக்கையை எங்கள் குழுவிடம் கொடுத்துள்ளேன். அவர்கள் கூரியரிடம் சரிபார்ப்பார்கள்."),
 "no_promise": ("I cannot offer discounts, refunds or free delivery.", "Main discount, refund ya free delivery nahi de sakta.", "मैं छूट, रिफ़ंड या मुफ़्त डिलीवरी नहीं दे सकता।", "என்னால் தள்ளுபடி, பணம் திரும்பப் பெறுதல் அல்லது இலவச டெலிவரி வழங்க முடியாது."),
 "np_options": ("I can book a new delivery day, or return the order. Which would you like?", "Main nayi delivery book kar sakta hoon, ya order wapas bhej sakta hoon. Aap kya chahenge?", "मैं नई डिलीवरी बुक कर सकता हूँ, या ऑर्डर वापस भेज सकता हूँ। आप क्या चाहेंगे?", "புதிய டெலிவரி நாளைப் பதிவு செய்யலாம், அல்லது ஆர்டரைத் திருப்பி அனுப்பலாம். எது வேண்டும்?"),
 "abuse": ("I am sorry for the trouble. I will not message you further about this. If you want help from a person, reply AGENT and our team will contact you.", "Pareshani ke liye sorry. Main ab is baare mein message nahi karunga. Kisi insaan se madad chahiye toh AGENT likhein, hamari team contact karegi.",
             "परेशानी के लिए क्षमा करें। मैं अब इस बारे में संदेश नहीं भेजूँगा। किसी व्यक्ति से मदद चाहिए तो AGENT लिखें, हमारी टीम संपर्क करेगी।", "சிரமத்திற்கு மன்னிக்கவும். இனி இதுபற்றி செய்தி அனுப்ப மாட்டேன். ஒருவரின் உதவி வேண்டுமென்றால் AGENT என்று அனுப்பவும், எங்கள் குழு தொடர்பு கொள்ளும்."),
 "opt_out": ("You are opted out. We will not message you again.", "Aap opt out ho gaye hain. Ab hum aapko message nahi karenge.", "आपको सूची से हटा दिया गया है। अब हम आपको संदेश नहीं भेजेंगे।", "நீங்கள் விலக்கப்பட்டீர்கள். இனி உங்களுக்குச் செய்தி அனுப்ப மாட்டோம்."),
 "human": ("Sure. I have asked our team to take over. A person will reply here.", "Zaroor. Maine hamari team ko bata diya hai. Koi insaan yahan reply karega.", "ज़रूर। मैंने हमारी टीम को बता दिया है। कोई व्यक्ति यहाँ जवाब देगा।", "நிச்சயமாக. எங்கள் குழுவிடம் தெரிவித்துள்ளேன். ஒருவர் இங்கே பதிலளிப்பார்."),
 "team_check": ("Thank you for telling me. Our team will check this and reply here.", "Batane ke liye shukriya. Hamari team check karke yahan reply karegi.", "बताने के लिए धन्यवाद। हमारी टीम जाँच करके यहाँ जवाब देगी।", "தெரிவித்ததற்கு நன்றி. எங்கள் குழு சரிபார்த்து இங்கே பதிலளிக்கும்."),
 "wrong_person": ("Sorry for the mistake. We will not message this number about this order again.", "Galti ke liye sorry. Is order ke baare mein is number par ab message nahi karenge.", "ग़लती के लिए क्षमा करें। इस ऑर्डर के बारे में अब इस नंबर पर संदेश नहीं भेजेंगे।", "தவறுக்கு மன்னிக்கவும். இந்த ஆர்டர் பற்றி இனி இந்த எண்ணுக்குச் செய்தி அனுப்ப மாட்டோம்."),
 "redirect": ("I can only help with this delivery.", "Main sirf is delivery mein madad kar sakta hoon.", "मैं केवल इस डिलीवरी में मदद कर सकता हूँ।", "இந்த டெலிவரிக்கு மட்டுமே என்னால் உதவ முடியும்."),
 "not_clear": ("Sorry, I did not understand that.", "Sorry, main samajh nahi paya.", "क्षमा करें, मैं समझ नहीं पाया।", "மன்னிக்கவும், எனக்குப் புரியவில்லை."),
 "offer_human": ("If you prefer to talk to a person, reply AGENT.", "Kisi insaan se baat karni ho toh AGENT likhein.", "किसी व्यक्ति से बात करनी हो तो AGENT लिखें।", "ஒருவரிடம் பேச விரும்பினால் AGENT என்று அனுப்பவும்."),
 "order_info": ("I am an automated assistant from Dellivery, the courier for your {brand} order: {item}, Rs {amount}, {mode}. I will never ask for card details or an OTP.", "Main Dellivery ka automated assistant hoon, aapke {brand} order ka courier: {item}, Rs {amount}, {mode}. Main kabhi card details ya OTP nahi maangunga.",
             "मैं Dellivery का ऑटोमेटेड असिस्टेंट हूँ, आपके {brand} ऑर्डर का कूरियर: {item}, ₹{amount}, {mode}। मैं कभी कार्ड की जानकारी या OTP नहीं माँगूँगा।", "நான் Dellivery-யின் தானியங்கி உதவியாளர், உங்கள் {brand} ஆர்டரின் கூரியர்: {item}, ரூ {amount}, {mode}. கார்டு விவரங்கள் அல்லது OTP ஒருபோதும் கேட்க மாட்டேன்."),
 "status_info": ("Your order is with our courier after a failed attempt. No new delivery is booked yet.", "Aapka order courier ke paas hai, pichhli delivery fail hui thi. Abhi nayi delivery book nahi hui hai.", "आपका ऑर्डर कूरियर के पास है, पिछली कोशिश असफल रही थी। अभी नई डिलीवरी बुक नहीं हुई है।", "உங்கள் ஆர்டர் கூரியரிடம் உள்ளது, முந்தைய முயற்சி தோல்வியடைந்தது. புதிய டெலிவரி இன்னும் பதிவாகவில்லை."),
 "what_change": ("Okay, nothing is booked. What should I change?", "Theek hai, kuch book nahi hua. Kya badalna hai?", "ठीक है, कुछ भी बुक नहीं हुआ। क्या बदलना है?", "சரி, எதுவும் பதிவாகவில்லை. எதை மாற்ற வேண்டும்?"),
 "keep_order": ("Okay, I will not return it.", "Theek hai, order wapas nahi bhejunga.", "ठीक है, मैं ऑर्डर वापस नहीं भेजूँगा।", "சரி, ஆர்டரைத் திருப்பி அனுப்ப மாட்டேன்."),
 "not_allowed": ("{brand} does not allow this change on chat. I have passed your request to our team.", "{brand} yeh badlav chat par allow nahi karta. Maine aapki request team ko de di hai.", "{brand} चैट पर यह बदलाव करने की अनुमति नहीं देता। मैंने आपका अनुरोध टीम को दे दिया है।", "{brand} இந்த மாற்றத்தை அரட்டையில் அனுமதிப்பதில்லை. உங்கள் கோரிக்கையை எங்கள் குழுவிடம் கொடுத்துள்ளேன்."),
 "welcome": ("You're welcome!", "Aapka swagat hai!", "आपका स्वागत है!", "நன்றி!"),
 "reminder": ("Reminder: your {brand} order is still waiting. Reply here so we can deliver it. This is the only reminder we will send.", "Reminder: aapka {brand} order abhi ruka hua hai. Delivery ke liye yahan reply karein. Hum sirf yahi ek reminder bhejenge.",
             "याद दिलाना: आपका {brand} ऑर्डर अभी रुका हुआ है। डिलीवरी के लिए यहाँ जवाब दें। हम केवल यही एक रिमाइंडर भेजेंगे।", "நினைவூட்டல்: உங்கள் {brand} ஆர்டர் இன்னும் காத்திருக்கிறது. டெலிவரிக்கு இங்கே பதிலளிக்கவும். இந்த ஒரு நினைவூட்டல் மட்டுமே அனுப்புவோம்."),
 # Voice menu (keypad only, so no speech is sent to a third party)
 "v_menu": ("Hello, this is Dellivery about your {brand} order. Press 1 for a new delivery. Press 2 to return it. Press 3 to pay online. Press 9 to never be contacted again.",
             "Namaste, main Dellivery se, aapke {brand} order ke baare mein. Nayi delivery ke liye 1 dabayein. Wapas bhejne ke liye 2. Online payment ke liye 3. Dobara sampark na karne ke liye 9.",
             "नमस्ते, मैं Dellivery से, आपके {brand} ऑर्डर के बारे में। नई डिलीवरी के लिए 1 दबाएँ। वापस भेजने के लिए 2। ऑनलाइन भुगतान के लिए 3। दोबारा संपर्क न करने के लिए 9।",
             "வணக்கம், Dellivery-யிலிருந்து, உங்கள் {brand} ஆர்டர் பற்றி. புதிய டெலிவரிக்கு 1 அழுத்தவும். திருப்பி அனுப்ப 2. ஆன்லைன் கட்டணத்திற்கு 3. மீண்டும் தொடர்பு கொள்ளாமலிருக்க 9."),
 "v_day": ("Press the number for your day: {opts}.", "Din ke liye number dabayein: {opts}.", "दिन के लिए नंबर दबाएँ: {opts}।", "நாளுக்கான எண்ணை அழுத்தவும்: {opts}."),
 "v_slot": ("Press the number for the time: {opts}.", "Samay ke liye number dabayein: {opts}.", "समय के लिए नंबर दबाएँ: {opts}।", "நேரத்திற்கான எண்ணை அழுத்தவும்: {opts}."),
 "v_yes": ("Press 1 to confirm, or 2 to go back.", "Confirm karne ke liye 1, wapas jaane ke liye 2 dabayein.", "पुष्टि के लिए 1, वापस जाने के लिए 2 दबाएँ।", "உறுதிப்படுத்த 1, திரும்பிச் செல்ல 2 அழுத்தவும்."),
 "v_bye": ("Thank you. Goodbye.", "Dhanyavaad. Namaste.", "धन्यवाद। नमस्ते।", "நன்றி. வணக்கம்."),
}


def t(key, lang, **kw):
    return T[key][L.index(lang)].format(**kw)


def fmt_date(d, lang):
    return f"{DAYS[lang][d.weekday()]}, {d.day} {MON[lang][d.month - 1]}"


def fmt_slot(s, lang):
    return SLOT[s][L.index(lang)]


def join_or(parts, lang):
    parts = list(parts)
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + OR[lang] + parts[-1]


def join_and(parts, lang):
    parts = list(parts)
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + AND[lang] + parts[-1]
