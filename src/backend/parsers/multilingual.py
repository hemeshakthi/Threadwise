import re
from src.backend.config import settings
from src.backend.retrieval.query_parser import HINGLISH_MARKERS

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

# Spelling variants appended to normalized search index WITHOUT modifying or dropping original/negation tokens
HINGLISH_NORMALIZATION_VARIANTS: dict[str, list[str]] = {
    "khatm": ["khatam", "finished", "done"],
    "khatam": ["khatm", "finished", "done"],
    "baaki": ["bacha", "remaining", "pending"],
    "bacha": ["baaki", "remaining", "pending"],
    "nahin": ["nahi", "not"],
    "nahi": ["nahin", "not"],
    "kaun": ["kon", "who"],
    "kon": ["kaun", "who"],
    "karunga": ["kar", "will do"],
    "karungi": ["kar", "will do"],
    "karega": ["kar", "will do"],
    "kab": ["when"],
    "kya": ["what"],
    "pehle": ["earlier", "before"],
    "baad": ["after", "later"],
    "prepone": ["moved earlier"],
    "faisla": ["decision"],
    "pakka": ["confirmed", "final"],
}

# Deterministic clause/phrase dictionary preserving negations, names, dates, and technical terms
HINGLISH_TO_EN_PHRASES: list[tuple[str, str]] = [
    ("abhi bhi pending hain", "are still pending"),
    ("abhi bhi koi nahi le raha", "still nobody is taking it"),
    ("koi nahi le raha", "nobody is taking it"),
    ("koi aur le lo", "someone else please take it"),
    ("nahi ho paye", "could not be completed"),
    ("kal raat tak kar dunga", "I will do it by tomorrow night"),
    ("kal pakka", "definitely tomorrow"),
    ("ki zarurat nahi", "is not needed"),
    ("bina kyc ke chalta hai", "works without KYC"),
    ("maine integrate kar diya", "I have integrated it"),
    ("checkout chal raha hai", "checkout is working"),
    ("khatam ho gaya", "is finished"),
    ("khatm ho gaya", "is finished"),
    ("ho gaya", "is done"),
    ("ho chuka hai", "has been completed"),
    ("bacha hai", "is remaining"),
    ("baaki hai", "is remaining"),
    ("ab mere paas", "is now with me"),
    ("mere liye mushkil hoga", "will be difficult for me"),
    ("discuss karte hain", "let us discuss"),
    ("rakhte hain", "let us keep / schedule"),
    ("sir se baat hui", "spoke with sir"),
    ("notice mein typo tha", "there was a typo in the notice"),
    ("notice me typo tha", "there was a typo in the notice"),
    ("live deployed link chahiye", "need a live deployed link"),
    ("allowed nahi", "not allowed"),
    ("prepone kar diya", "moved it earlier"),
    ("stack pehle decide karo", "decide the tech stack first"),
    ("group bana diya", "created the group"),
    ("finalise karte hain", "let us finalize"),
    ("pehle decide", "decide first"),
    ("ab ", "now "),
    ("haan", "yes"),
    ("nahi", "no/not"),
    ("nahin", "no/not"),
    ("kaun", "who"),
    ("kya", "what"),
    ("kab", "when"),
    ("yaar", "friend"),
    ("toh", "so/then"),
    ("pe ", "on "),
    ("mein ", "in "),
    ("se ", "by/from "),
    ("tak ", "until/by "),
    ("aur ", "and "),
    ("kar raha hoon", "am working on"),
    ("kar lunga", "I will do"),
    ("kar dunga", "I will do"),
    ("karungi", "I will do"),
    ("le leta hoon", "I will take it"),
    ("le sakta hai", "can take"),
]


def detect_message_language(text: str) -> str:
    """Detects whether text is 'en', 'hinglish', 'mixed', or 'hi' (Devanagari)."""
    if not text or not text.strip():
        return "en"
    if DEVANAGARI_RE.search(text):
        ascii_words = re.findall(r"[a-zA-Z]{2,}", text)
        return "mixed" if len(ascii_words) >= 2 else "hi"
    tokens = re.findall(r"[a-zA-Z0-9_]+", text.lower())
    if not tokens:
        return "en"
    hits = [t for t in tokens if t in HINGLISH_MARKERS]
    if len(hits) >= 2:
        return "hinglish"
    if len(hits) == 1:
        return "mixed"
    return "en"


def normalize_multilingual_text(text: str) -> str:
    """
    Produces a normalized search string handling Hinglish spelling variations cleanly
    while preserving original wording, negations, names, and technical terms intact.
    """
    base = re.sub(r"\s+", " ", text.lower().strip())
    tokens = re.findall(r"[a-zA-Z0-9_]+", base)
    additions: list[str] = []
    seen = set(tokens)
    for tok in tokens:
        for alt in HINGLISH_NORMALIZATION_VARIANTS.get(tok, []):
            if alt not in seen:
                additions.append(alt)
                seen.add(alt)
    if additions:
        return f"{base} {' '.join(additions)}"
    return base


def translate_text_optional(text: str, target_lang: str = "en") -> dict:
    """
    Translates text while keeping original immutable text separate.
    Uses configured LLM provider when API key is set; otherwise applies deterministic
    phrase/vocabulary translation preserving names, numbers, dates, and negations.
    """
    detected = detect_message_language(text)
    target = "hinglish" if target_lang in ("hinglish", "hi") else "en"

    # Optional LLM translation when key is configured
    if settings.GEMINI_API_KEY:
        try:
            import httpx
            lang_label = "natural English" if target == "en" else "clear Hinglish"
            prompt = (
                f"Translate the following project message accurately into {lang_label}. "
                f"Preserve all person names, dates, numbers, URLs, technical terms, and negations accurately.\n\n{text}"
            )
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={settings.GEMINI_API_KEY}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=10.0,
            )
            if resp.status_code == 200:
                translated = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                return {
                    "original_text": text,
                    "translated_text": translated,
                    "detected_language": detected,
                    "target_language": target,
                    "method": "gemini_provider",
                    "preserved_original": True,
                }
        except Exception:
            pass

    if target == "en":
        if detected == "en":
            translated = text
        else:
            translated = text
            for src_phrase, dst_phrase in HINGLISH_TO_EN_PHRASES:
                translated = re.sub(re.escape(src_phrase), dst_phrase, translated, flags=re.IGNORECASE)
            translated = re.sub(r"\s+", " ", translated).strip()
        return {
            "original_text": text,
            "translated_text": translated,
            "detected_language": detected,
            "target_language": "en",
            "method": "deterministic_lexicon",
            "preserved_original": True,
        }

    # English -> Hinglish deterministic gloss preserving names, dates, and negations
    en_to_hinglish = [
        ("not allowed", "allowed nahi hai"),
        ("is pending", "abhi pending hai"),
        ("remaining", "bacha hai"),
        ("unassigned", "abhi kisi ke paas nahi hai"),
        ("nobody", "koi nahi"),
        ("finished", "khatam ho gaya"),
        ("completed", "complete ho gaya"),
        ("decided", "decide ho gaya"),
        ("confirmed", "confirm ho gaya"),
    ]
    translated = text
    for src_p, dst_p in en_to_hinglish:
        translated = re.sub(re.escape(src_p), dst_p, translated, flags=re.IGNORECASE)
    return {
        "original_text": text,
        "translated_text": translated,
        "detected_language": detected,
        "target_language": "hinglish",
        "method": "deterministic_lexicon",
        "preserved_original": True,
    }
