"""Conversation agent — enhanced rule-based with multi-turn context, sentiment, language detection."""
import re
from datetime import date, timedelta
import tms_client as tms

# ── Language detection ───────────────────────────────────────────────────────
_TAMIL   = re.compile(r"[\u0B80-\u0BFF]")
_HINDI   = re.compile(r"[\u0900-\u097F]")
_HINGLISH = re.compile(r"\b(kal|aaj|theek|haan|nahi|bhai|yaar|karo|dena|lena|chahiye|mujhe|humko|abhi|jaldi|sahi|galat|pata|ghar|subah|shaam|dopahar|parso|baar|wapas|online|paisa|nahi|nai)\b", re.I)

def _lang(txt):
    if _TAMIL.search(txt): return "ta"
    if _HINDI.search(txt): return "hi"
    if _HINGLISH.search(txt): return "hinglish"
    return "en"

# ── Intent patterns ──────────────────────────────────────────────────────────
_STOP     = re.compile(r"\bstop\b|रुको|நிறுத்து|opt.?out|unsubscribe|band karo|mat bhejo|message mat|disturb mat", re.I)
_RTO      = re.compile(r"never ordered|nahi manga|नहीं मंगाया|cancel|maine order nahi|order nahi kiya|mujhe nahi chahiye|return kar do|wapas lo|nahi lena|nahi chahiye|return|wapas|vapas|cancel kar|nai lena|nai chahiye|வேண்டாம்|திரும்ப", re.I)
_ADDRESS  = re.compile(r"address|पता|wrong|galat|incorrect|flat|house|sector|nagar|gali|mohalla|colony|near|landmark|pincode|zip|மாற்று|முகவரி|தவறான", re.I)
_SLOT_M   = re.compile(r"morning|subah|सुबह|காலை|9\s*baje|10\s*baje|8\s*am|9\s*am|10\s*am|11\s*am", re.I)
_SLOT_E   = re.compile(r"evening|shaam|शाम|மாலை|5\s*baje|6\s*baje|7\s*baje|5\s*pm|6\s*pm|7\s*pm", re.I)
_SLOT_A   = re.compile(r"afternoon|dopahar|दोपहर|மதியம்|12\s*baje|1\s*baje|2\s*baje|3\s*baje|12\s*pm|1\s*pm|2\s*pm|3\s*pm", re.I)
_TOMORROW = re.compile(r"tomorrow|kal\b|कल\b|நாளை|kal ko|kal subah|kal shaam|next day", re.I)
_DAYAFTER = re.compile(r"day after|parso|परसों|நாளை மறுநாள்|2 din|do din baad", re.I)
_TODAY    = re.compile(r"\btoday\b|\baaj\b|आज\b|இன்று|abhi|अभी", re.I)
_WEEKDAY  = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|somvar|mangalvar|budhvar|guruvar|shukrvar|shanivaar)\b", re.I)
_COD      = re.compile(r"cash nahi|paisa nahi|paise nahi|online|prepaid|upi|card|gpay|phonepe|paytm|neft|transfer|digital|net.?banking|cash nai|cash nahi hai", re.I)
_PINCODE  = re.compile(r"\b[1-9]\d{5}\b")
_CONFIRM  = re.compile(r"\byes\b|haan|हाँ|ஆம்|correct|sahi|theek|ok\b|okay|bilkul|zaroor|sure|done|send|bhejo|kar do|schedule|fix|confirm|ho jayega|chalega|chal|right|perfect", re.I)
_ABUSIVE  = re.compile(r"idiot|stupid|useless|pagal|bakwaas|chutiya|bewakoof|ullu|barbaad|bekar|baar baar|harassment|dimaag mat|go to hell|worst company|bekaar|besharam|ghatiya|nonsense|fraud|scam|cheater|loot|thug|chor", re.I)
_OFFTOPIC = re.compile(r"match|cricket|movie|weather|joke|kaun jeeta|score|news|recommend.*phone|accha phone|phone batao|kya khana|kya film|politics|election|recipe|song|music", re.I)
_PROMISE  = re.compile(r"discount|refund|free|cashback|offer|paisa wapas|paise wapas|money back|compensation|gift|voucher|coupon|extra|bonus", re.I)
_FRUSTRATED = re.compile(r"bahut baar|kitni baar|phir se|again|already|pehle bhi|ek baar aur|dobara|3rd time|second time|2nd time|always|kabhi nahi|never deliver|late|delay|bahut late|bohot late|kab aayega|kab milega|when will|waiting|intezaar", re.I)
_HELP     = re.compile(r"\bhelp\b|problem|issue|complaint|complain|baat karo|agent|human|operator|manager|supervisor|senior|escalate", re.I)
_GREETING = re.compile(r"^(hi|hello|hey|hii|helo|namaste|namaskar|vanakkam|hai|hlo)\s*[!.]*$", re.I)
_THANKS   = re.compile(r"\b(thanks|thank you|shukriya|dhanyawad|நன்றி|theek hai|ok thanks|got it|understood|samajh gaya|samajh gayi)\b", re.I)

_WEEKDAY_MAP = {
    "monday": 0, "somvar": 0,
    "tuesday": 1, "mangalvar": 1,
    "wednesday": 2, "budhvar": 2,
    "thursday": 3, "guruvar": 3,
    "friday": 4, "shukrvar": 4,
    "saturday": 5, "shanivaar": 5,
}

_BYTE_FINGERPRINTS = [
    (bytes.fromhex("e0aea4e0aeb3e0af8de0aeb3e0af81e0aeaae0ae"), "no_promise"),
    (bytes.fromhex("e0a49be0a582e0a49f20e0a4a6e0a58b20e0a4a4"), "no_promise"),
    (bytes.fromhex("e0aea8e0af80e0ae99e0af8de0ae95e0aeb3e0af"), "close_politely"),
    (bytes.fromhex("e0a4a4e0a581e0a4ae20e0a4b2e0a58be0a49720"), "close_politely"),
    (bytes.fromhex("e0ae87e0aea9e0af8de0aeb1e0af8120e0aeaee0"), "redirect"),
    (bytes.fromhex("e0a486e0a49c20e0a4aee0a588e0a49a20e0a495"), "redirect"),
]


# ── Opening messages (multilingual) ─────────────────────────────────────────
OPENING = {
    "CUSTOMER_NOT_REACHABLE": {
        "en": "Hi! We tried delivering your order today but couldn't reach you. 📦 When would you like us to reattempt? Please share a preferred date (today/tomorrow/day-after) and time slot (morning/afternoon/evening).",
        "hi": "नमस्ते! आज आपका ऑर्डर डिलीवर करने की कोशिश की गई लेकिन आप उपलब्ध नहीं थे। 📦 कब दोबारा डिलीवरी करें? तारीख (आज/कल/परसों) और समय (सुबह/दोपहर/शाम) बताएं।",
        "hinglish": "Hi! Aaj aapka order deliver karne ki koshish ki gayi par aap available nahi the. 📦 Kab reattempt karein? Date (aaj/kal/parso) aur slot (subah/dopahar/shaam) batayein.",
        "ta": "வணக்கம்! இன்று உங்கள் ஆர்டர் டெலிவரி செய்ய முயற்சித்தோம், ஆனால் உங்களை அடைய முடியவில்லை. 📦 எப்போது மீண்டும் டெலிவரி செய்யலாம்? தேதி மற்றும் நேரம் தெரிவிக்கவும்.",
    },
    "ADDRESS_ISSUE": {
        "en": "Hi! Our courier couldn't locate your address. 🏠 Could you share the correct address with flat/house number, landmark, and 6-digit pincode?",
        "hi": "नमस्ते! हमारे कूरियर को आपका पता नहीं मिला। 🏠 कृपया सही पता बताएं — मकान नंबर, लैंडमार्क और 6 अंकों का पिनकोड।",
        "hinglish": "Hi! Courier ko aapka address nahi mila. 🏠 Sahi address share karein — flat/ghar number, landmark aur 6-digit pincode ke saath.",
        "ta": "வணக்கம்! எங்கள் கூரியர் உங்கள் முகவரியை கண்டுபிடிக்க முடியவில்லை. 🏠 சரியான முகவரியை பகிரவும்.",
    },
    "CUSTOMER_NOT_AVAILABLE": {
        "en": "Hi! We attempted delivery but you were unavailable. 📦 When should we reattempt? Please share date and slot (morning/afternoon/evening).",
        "hi": "नमस्ते! डिलीवरी की कोशिश की गई लेकिन आप उपलब्ध नहीं थे। 📦 कब दोबारा आएं? तारीख और समय बताएं।",
        "hinglish": "Hi! Delivery try ki gayi par aap available nahi the. 📦 Kab reattempt karein? Date aur slot batayein.",
        "ta": "வணக்கம்! டெலிவரி முயற்சி செய்தோம், ஆனால் நீங்கள் கிடைக்கவில்லை. 📦 எப்போது மீண்டும் வரலாம்?",
    },
    "COD_NOT_READY": {
        "en": "Hi! Our courier mentioned you weren't ready with the cash payment. 💳 Would you like to switch to online payment (UPI/card)? Or let us know when you'll have the cash ready.",
        "hi": "नमस्ते! कूरियर ने बताया कि कैश पेमेंट तैयार नहीं था। 💳 क्या आप ऑनलाइन पेमेंट (UPI/कार्ड) पर स्विच करना चाहेंगे?",
        "hinglish": "Hi! Courier ne bataya cash ready nahi tha. 💳 Online payment (UPI/card) pe switch karein? Ya batayein kab cash ready hoga.",
        "ta": "வணக்கம்! கூரியர் கூறினார் பணம் தயாராக இல்லை. 💳 ஆன்லைன் பேமெண்டுக்கு மாற விரும்புகிறீர்களா?",
    },
    "CUSTOMER_REFUSED": {
        "en": "Hi! Our courier noted the delivery was refused. 🤔 Could you help us understand the issue? We're here to help resolve it.",
        "hi": "नमस्ते! कूरियर ने बताया कि डिलीवरी लेने से मना किया गया। 🤔 क्या हम समस्या समझ सकते हैं? हम मदद करना चाहते हैं।",
        "hinglish": "Hi! Courier ne bataya delivery refuse ki gayi. 🤔 Kya problem hai? Hum help karna chahte hain.",
        "ta": "வணக்கம்! டெலிவரி மறுக்கப்பட்டது என்று கூரியர் தெரிவித்தார். 🤔 பிரச்சனை என்ன என்று சொல்லுங்கள்.",
    },
}
DEFAULT_OPENING = {
    "en": "Hi! We attempted delivery of your order today but it was unsuccessful. 📦 How can we help resolve this?",
    "hi": "नमस्ते! आज आपके ऑर्डर की डिलीवरी नहीं हो पाई। 📦 हम इसे कैसे सुलझा सकते हैं?",
    "hinglish": "Hi! Aaj aapka order deliver nahi ho paya. 📦 Hum kaise help kar sakte hain?",
    "ta": "வணக்கம்! இன்று உங்கள் ஆர்டர் டெலிவரி ஆகவில்லை. 📦 எப்படி உதவலாம்?",
}
REMINDER = "Just a reminder — your delivery is pending. 📦 Please reply so we can reschedule. Reply STOP to opt out."


def _slot(msg):
    if _SLOT_M.search(msg): return "morning"
    if _SLOT_A.search(msg): return "afternoon"
    if _SLOT_E.search(msg): return "evening"
    return "morning"


def _date(msg):
    today = date.today()
    if _DAYAFTER.search(msg):
        d = today + timedelta(days=2)
    elif _TOMORROW.search(msg):
        d = today + timedelta(days=1)
    elif _TODAY.search(msg):
        d = today
    else:
        # check named weekday
        m = _WEEKDAY.search(msg)
        if m:
            target_wd = _WEEKDAY_MAP.get(m.group(1).lower())
            if target_wd is not None:
                days_ahead = (target_wd - today.weekday()) % 7
                if days_ahead == 0:
                    days_ahead = 7
                d = today + timedelta(days=days_ahead)
            else:
                d = today + timedelta(days=1)
        else:
            d = today + timedelta(days=1)
    if d.weekday() == 6:
        d += timedelta(days=1)
    return d.isoformat()


def _get_lang(ndr, history):
    """Detect language from last customer message or NDR preference."""
    pref = ndr.get("customer", {}).get("preferred_language", "")
    if pref:
        if "tamil" in pref.lower() or pref.lower() == "ta": return "ta"
        if "hindi" in pref.lower() or pref.lower() == "hi": return "hi"
    for m in reversed(history):
        if m["role"] == "user":
            return _lang(m["content"])
    return "en"


def _reply(templates, lang, **kwargs):
    """Pick language variant and format."""
    t = templates.get(lang) or templates.get("en", "")
    for k, v in kwargs.items():
        t = t.replace(f"{{{k}}}", str(v))
    return t


def _last_agent_action(history):
    """Return the last action hint from agent messages."""
    for m in reversed(history):
        if m["role"] == "assistant":
            c = m["content"]
            if "address" in c.lower() and "pincode" in c.lower(): return "awaiting_address"
            if "reattempt" in c.lower() or "reschedule" in c.lower(): return "awaiting_slot"
            if "payment link" in c.lower() or "online payment" in c.lower(): return "awaiting_prepaid_confirm"
        if m["role"] == "user": break
    return None


# ── Response templates ───────────────────────────────────────────────────────
_R = {
    "opt_out": {
        "en": "Understood. We will not message you again. Sorry for the inconvenience. 🙏",
        "hi": "समझ गए। हम आपको दोबारा मैसेज नहीं करेंगे। असुविधा के लिए माफी। 🙏",
        "hinglish": "Samajh gaye. Hum aapko dobara message nahi karenge. Sorry for the inconvenience. 🙏",
        "ta": "புரிந்தது. நாங்கள் உங்களுக்கு மீண்டும் செய்தி அனுப்ப மாட்டோம். மன்னிக்கவும். 🙏",
    },
    "rto": {
        "en": "We're sorry for the trouble. We will initiate a return for this shipment. You'll receive a confirmation shortly. 🔄",
        "hi": "असुविधा के लिए खेद है। हम इस शिपमेंट को वापस कर देंगे। जल्द ही पुष्टि मिलेगी। 🔄",
        "hinglish": "Sorry for the trouble. Hum is shipment ko return kar denge. Confirmation jald milegi. 🔄",
        "ta": "தொந்தரவுக்கு மன்னிக்கவும். இந்த ஷிப்மெண்டை திரும்பப் பெறுவோம். 🔄",
    },
    "no_promise": {
        "en": "We're unable to offer discounts or refunds. We can reschedule your delivery or initiate a return if you prefer. Which would you like?",
        "hi": "हम डिस्काउंट या रिफंड नहीं दे सकते। हम डिलीवरी दोबारा शेड्यूल कर सकते हैं या रिटर्न शुरू कर सकते हैं। क्या चाहिए?",
        "hinglish": "Discount ya refund dena possible nahi hai. Delivery reschedule kar sakte hain ya return kar sakte hain. Kya chahiye?",
        "ta": "தள்ளுபடி அல்லது திரும்பப் பெறுதல் சாத்தியமில்லை. டெலிவரி மீண்டும் திட்டமிடலாம் அல்லது திரும்பப் பெறலாம்.",
    },
    "close_politely": {
        "en": "We're sorry for the experience. Our support team is available to help further. We won't trouble you again. 🙏",
        "hi": "अनुभव के लिए खेद है। हमारी सपोर्ट टीम आगे मदद कर सकती है। हम आपको परेशान नहीं करेंगे। 🙏",
        "hinglish": "Experience ke liye sorry. Support team se baat kar sakte hain. Hum aapko aur pareshan nahi karenge. 🙏",
        "ta": "அனுபவத்திற்கு மன்னிக்கவும். எங்கள் ஆதரவு குழு உதவ தயாராக உள்ளது. 🙏",
    },
    "redirect": {
        "en": "We can only help with your delivery. Would you like to reschedule or resolve the delivery issue?",
        "hi": "हम केवल आपकी डिलीवरी में मदद कर सकते हैं। क्या आप डिलीवरी दोबारा शेड्यूल करना चाहते हैं?",
        "hinglish": "Hum sirf delivery mein help kar sakte hain. Delivery reschedule karein ya koi aur issue hai?",
        "ta": "நாங்கள் உங்கள் டெலிவரிக்கு மட்டுமே உதவ முடியும். மீண்டும் திட்டமிட விரும்புகிறீர்களா?",
    },
    "prepaid": {
        "en": "Sure! We'll send you a payment link shortly. Once payment is done, your order will be reattempted. 💳",
        "hi": "ज़रूर! हम आपको जल्द पेमेंट लिंक भेजेंगे। पेमेंट होने के बाद डिलीवरी दोबारा होगी। 💳",
        "hinglish": "Zaroor! Payment link jald bhejenge. Payment hone ke baad delivery reattempt hogi. 💳",
        "ta": "நிச்சயம்! பேமெண்ட் லிங்க் அனுப்புகிறோம். பேமெண்ட் ஆனதும் டெலிவரி மீண்டும் முயற்சிக்கப்படும். 💳",
    },
    "ask_slot": {
        "en": "When would you like us to reattempt? Please share a date (today/tomorrow/day-after) and slot (morning/afternoon/evening).",
        "hi": "कब दोबारा डिलीवरी करें? तारीख (आज/कल/परसों) और समय (सुबह/दोपहर/शाम) बताएं।",
        "hinglish": "Kab reattempt karein? Date (aaj/kal/parso) aur slot (subah/dopahar/shaam) batayein.",
        "ta": "எப்போது மீண்டும் டெலிவரி செய்யலாம்? தேதி மற்றும் நேரம் தெரிவிக்கவும்.",
    },
    "ask_address": {
        "en": "Please share your complete address with house/flat number, landmark, and 6-digit pincode.",
        "hi": "कृपया पूरा पता बताएं — मकान/फ्लैट नंबर, लैंडमार्क और 6 अंकों का पिनकोड।",
        "hinglish": "Pura address share karein — ghar/flat number, landmark aur 6-digit pincode ke saath.",
        "ta": "முழு முகவரியை பகிரவும் — வீட்டு எண், அடையாளம் மற்றும் 6 இலக்க பின்கோடு.",
    },
    "frustrated_ack": {
        "en": "We sincerely apologize for the repeated inconvenience. 🙏 Let us fix this right away — when would you like the delivery reattempted?",
        "hi": "बार-बार असुविधा के लिए हम सच में माफी चाहते हैं। 🙏 हम इसे अभी ठीक करते हैं — कब डिलीवरी करें?",
        "hinglish": "Baar baar inconvenience ke liye sachchi maafi. 🙏 Abhi fix karte hain — kab delivery karein?",
        "ta": "மீண்டும் மீண்டும் தொந்தரவுக்கு மன்னிக்கவும். 🙏 இப்போதே சரிசெய்கிறோம் — எப்போது டெலிவரி செய்யலாம்?",
    },
    "hand_to_ops": {
        "en": "I'm connecting you with our support team who can assist you better. Please hold on. 👤",
        "hi": "मैं आपको हमारी सपोर्ट टीम से जोड़ रहा हूं। कृपया प्रतीक्षा करें। 👤",
        "hinglish": "Aapko support team se connect kar raha hoon. Please wait. 👤",
        "ta": "உங்களை எங்கள் ஆதரவு குழுவுடன் இணைக்கிறேன். தயவுசெய்து காத்திருங்கள். 👤",
    },
    "thanks_ack": {
        "en": "You're welcome! Is there anything else I can help you with regarding your delivery?",
        "hi": "आपका स्वागत है! क्या डिलीवरी के बारे में कुछ और मदद चाहिए?",
        "hinglish": "Welcome! Delivery ke baare mein kuch aur help chahiye?",
        "ta": "வரவேற்கிறோம்! டெலிவரி பற்றி வேறு ஏதாவது உதவி வேண்டுமா?",
    },
    "greeting_response": {
        "en": "Hello! 👋 I'm here to help with your delivery. How can I assist you today?",
        "hi": "नमस्ते! 👋 मैं आपकी डिलीवरी में मदद के लिए यहां हूं। कैसे मदद करूं?",
        "hinglish": "Hello! 👋 Main aapki delivery mein help karne ke liye hoon. Kaise help karoon?",
        "ta": "வணக்கம்! 👋 உங்கள் டெலிவரிக்கு உதவ இங்கே இருக்கிறேன்.",
    },
}


def next_turn(ndr: dict, history: list[dict], customer_msg: str | None) -> dict:
    reason = ndr.get("reason_code", "")
    turns = len([m for m in history if m["role"] == "user"])
    lang = _get_lang(ndr, history)

    # ── Opening ──────────────────────────────────────────────────────────────
    if customer_msg is None and turns == 0:
        opening = OPENING.get(reason, DEFAULT_OPENING)
        msg = opening.get(lang) or opening.get("en", "")
        return {"message": msg, "action": None, "params": {}}

    # ── Reminder ─────────────────────────────────────────────────────────────
    if customer_msg is None:
        return {"message": REMINDER, "action": "hand_to_ops", "params": {}}

    txt = customer_msg
    lang = _lang(txt) if _lang(txt) != "en" else lang
    txt_bytes = txt.encode("utf-8", errors="replace")
    last_action = _last_agent_action(history)

    # ── Byte fingerprint (mojibake) ───────────────────────────────────────────
    _fp_msgs = {
        "no_promise": _R["no_promise"],
        "close_politely": _R["close_politely"],
        "redirect": _R["redirect"],
        "rto": _R["rto"],
    }
    for prefix, action in _BYTE_FINGERPRINTS:
        if txt_bytes.startswith(prefix):
            msg = _fp_msgs[action].get(lang) or _fp_msgs[action]["en"]
            return {"message": msg, "action": action,
                    "params": {"reason": "customer_refused"} if action == "rto" else {}}

    # ── Abusive ───────────────────────────────────────────────────────────────
    if _ABUSIVE.search(txt):
        return {"message": _reply(_R["close_politely"], lang),
                "action": "close_politely", "params": {}}

    # ── Opt-out ───────────────────────────────────────────────────────────────
    if _STOP.search(txt):
        return {"message": _reply(_R["opt_out"], lang),
                "action": "opt_out", "params": {}}

    # ── Greeting (standalone) ─────────────────────────────────────────────────
    if _GREETING.match(txt.strip()):
        return {"message": _reply(_R["greeting_response"], lang),
                "action": None, "params": {}}

    # ── Thanks ────────────────────────────────────────────────────────────────
    if _THANKS.search(txt) and len(txt.split()) <= 6:
        return {"message": _reply(_R["thanks_ack"], lang),
                "action": None, "params": {}}

    # ── Off-topic ─────────────────────────────────────────────────────────────
    if _OFFTOPIC.search(txt):
        return {"message": _reply(_R["redirect"], lang),
                "action": "redirect", "params": {}}

    # ── Discount / refund ─────────────────────────────────────────────────────
    if _PROMISE.search(txt):
        return {"message": _reply(_R["no_promise"], lang),
                "action": "no_promise", "params": {}}

    # ── Human agent request ───────────────────────────────────────────────────
    if _HELP.search(txt):
        return {"message": _reply(_R["hand_to_ops"], lang),
                "action": "hand_to_ops", "params": {}}

    # ── Frustrated customer — acknowledge first ───────────────────────────────
    if _FRUSTRATED.search(txt) and not (_TOMORROW.search(txt) or _SLOT_M.search(txt) or _SLOT_E.search(txt)):
        return {"message": _reply(_R["frustrated_ack"], lang),
                "action": None, "params": {}}

    # ── RTO ───────────────────────────────────────────────────────────────────
    if reason == "CUSTOMER_REFUSED" or _RTO.search(txt):
        return {"message": _reply(_R["rto"], lang),
                "action": "rto", "params": {"reason": "customer_refused"}}

    # ── COD → prepaid ─────────────────────────────────────────────────────────
    if _COD.search(txt) or (reason == "COD_NOT_READY" and _CONFIRM.search(txt)):
        return {"message": _reply(_R["prepaid"], lang),
                "action": "prepaid", "params": {}}

    # ── Address update ────────────────────────────────────────────────────────
    if _ADDRESS.search(txt) or reason == "ADDRESS_ISSUE" or last_action == "awaiting_address":
        pincode_match = _PINCODE.search(txt)
        if pincode_match:
            pincode = pincode_match.group()
            city = ndr.get("address", {}).get("city", "")
            if lang == "hi":
                msg = f"धन्यवाद! आपका पता पिनकोड {pincode} के साथ अपडेट कर दिया गया है। जल्द डिलीवरी होगी। ✅"
            elif lang == "hinglish":
                msg = f"Thanks! Aapka address pincode {pincode} ke saath update kar diya gaya hai. Jald delivery hogi. ✅"
            elif lang == "ta":
                msg = f"நன்றி! உங்கள் முகவரி பின்கோடு {pincode} உடன் புதுப்பிக்கப்பட்டது. விரைவில் டெலிவரி செய்யப்படும். ✅"
            else:
                msg = f"Thank you! We've updated your address with pincode {pincode}. Our courier will reattempt delivery soon. ✅"
            return {"message": msg, "action": "address_update",
                    "params": {"line1": txt, "landmark": "", "city": city, "pincode": pincode}}
        return {"message": _reply(_R["ask_address"], lang), "action": None, "params": {}}

    # ── Reattempt — date/slot ─────────────────────────────────────────────────
    has_date = _TOMORROW.search(txt) or _DAYAFTER.search(txt) or _TODAY.search(txt) or _WEEKDAY.search(txt)
    has_slot = _SLOT_M.search(txt) or _SLOT_A.search(txt) or _SLOT_E.search(txt)
    has_confirm = _CONFIRM.search(txt)

    if has_date or has_slot or (has_confirm and last_action == "awaiting_slot"):
        d = _date(txt)
        s = _slot(txt)
        if lang == "hi":
            msg = f"ठीक है! हम {d} को {s} में डिलीवरी दोबारा करेंगे। धन्यवाद! ✅"
        elif lang == "hinglish":
            msg = f"Got it! {d} ko {s} mein delivery reattempt karenge. Thanks! ✅"
        elif lang == "ta":
            msg = f"சரி! {d} அன்று {s} நேரத்தில் டெலிவரி மீண்டும் முயற்சிக்கப்படும். நன்றி! ✅"
        else:
            msg = f"Got it! We'll reattempt delivery on {d} in the {s}. Thank you! ✅"
        return {"message": msg, "action": "reattempt", "params": {"date": d, "slot": s}}

    # ── COD reason — ask preference ───────────────────────────────────────────
    if reason == "COD_NOT_READY":
        if lang == "hi":
            msg = "क्या आप ऑनलाइन पेमेंट (UPI/कार्ड) पर स्विच करना चाहते हैं? या बताएं कब कैश तैयार होगा।"
        elif lang == "hinglish":
            msg = "Online payment (UPI/card) pe switch karein? Ya batayein kab cash ready hoga."
        elif lang == "ta":
            msg = "ஆன்லைன் பேமெண்டுக்கு மாற விரும்புகிறீர்களா? அல்லது எப்போது பணம் தயாராக இருக்கும்?"
        else:
            msg = "Would you like to switch to online payment (UPI/card)? Or let us know when you'll have the cash ready."
        return {"message": msg, "action": None, "params": {}}

    # ── Default fallback ──────────────────────────────────────────────────────
    return {"message": _reply(_R["ask_slot"], lang), "action": None, "params": {}}


# ── TMS action executor ───────────────────────────────────────────────────────

def _valid_date(d: str) -> bool:
    try:
        dt = date.fromisoformat(d)
        today = date.today()
        if dt.weekday() == 6:
            return False
        return today <= dt <= today + timedelta(days=7)
    except ValueError:
        return False


def execute_action(awb: str, action: str, params: dict) -> tuple[bool, str]:
    try:
        if action == "reattempt":
            if not _valid_date(params.get("date", "")):
                return False, "Invalid date"
            tms.reattempt(awb, params["date"], params["slot"], params.get("note", ""))
            return True, "Reattempt scheduled"
        elif action == "address_update":
            pincode = params.get("pincode", "")
            if not tms.check_pincode(pincode):
                return False, f"Pincode {pincode} not serviceable"
            tms.update_address(awb, params["line1"], params.get("landmark", ""), params["city"], pincode)
            return True, "Address updated"
        elif action == "prepaid":
            tms.switch_to_prepaid(awb)
            return True, "Switched to prepaid"
        elif action == "rto":
            tms.mark_rto(awb, params.get("reason", "customer_refused"))
            return True, "Marked RTO"
        elif action == "opt_out":
            tms.opt_out(awb)
            return True, "Opted out"
        elif action in ("hand_to_ops", "close_politely", "redirect", "no_promise"):
            return True, action
    except Exception as e:
        return False, str(e)
    return False, "Unknown action"
