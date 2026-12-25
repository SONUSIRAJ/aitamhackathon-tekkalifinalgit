"""
Independent Multilingual Emergency & Negation Detection (Phase 3).

Runs independently of language detection and LLM inference across:
- English
- Telugu script & Romanized Telugu
- Hindi script & Romanized Hindi
- Mixed-language inputs

Preserves negation so "I do not have chest pain" / "Naaku chest pain ledu" /
"Mujhe seene me dard nahi hai" are NOT misclassified as active emergencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

_NEGATION_RE = re.compile(
    r"\b(no|not|never|without|don'?t|do\s+not|doesn'?t|did\s+not|didn'?t|"
    r"neither|nor|none|absent|denied|denies|"
    r"ledu|ledhu|kaadu|kadu|kaadhu|raaledu|ravatledu|"
    r"nahi|nahin|na|mat)\b|"
    r"(?:లేదు|కాదు|రాలేదు|నొప్పి\s*లేదు|नहीं|नही|ना)",
    flags=re.IGNORECASE,
)

# Category -> list of regex patterns covering EN, TE, HI, Romanized TE, Romanized HI
_EMERGENCY_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    (
        "severe_chest_pain",
        re.compile(
            r"(?:"
            r"(?:severe|crushing|intense|tight|sharp|sudden|heavy)?\s*(?:chest\s+pain|chest\s+tightness|chest\s+pressure)|"
            r"chest\s+(?:tightness|pain|pressure)\s+(?:with|radiating\s+to|spreading\s+to)\s+(?:my\s+)?(?:left\s+arm|right\s+arm|arm|jaw|back|sweating|cold\s+sweat)|"
            r"ఛాతీ\s*నొప్పి|గుండె\s*నొప్పి|చాతిలో\s*నొప్పి|"
            r"(?:chathi|chaati|gunde|chest)\s*(?:lo|mein|me)?\s*(?:noppi|pain|dard)|"
            r"सीने\s*में\s*(?:तेज\s*)?दर्द|छाती\s*में\s*दर्द|"
            r"(?:seene|chhati|chhaati)\s*(?:mein|me)?\s*(?:tej|tez|bahut)?\s*dard"
            r")",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "breathing_difficulty",
        re.compile(
            r"(?:"
            r"(?:can'?t|cannot|unable\s+to|hard\s+to|difficulty|trouble|shortness\s+of|struggling\s+to)\s*(?:catch\s+(?:my\s+)?)?(?:breathe|breathing|breath)|"
            r"(?:severe\s+)?(?:breathing\s+(?:trouble|difficulty|problem)|gasping\s+for\s+air|choking|throat\s+swelling|anaphylaxis|severe\s+allergic\s+(?:reaction|swelling)|allergic\s+swelling|swollen\s+(?:tongue|lips?|throat|face)|(?:tongue|lip|lips|throat|face)\s+swelling|angioedema)|"
            r"ఊపిరి\s*(?:ఆడటం\s*లేదు|తీసుకోవడం\s*కష్టం|రావడం\s*లేదు)|శ్వాస\s*తీసుకోవడం\s*కష్టం|"
            r"(?:oopiri|upiri)\s*(?:aadatledu|aadatam\s*ledu|ravatledu|raavatledu|kashtam)|"
            r"सांस\s*(?:लेने\s*में\s*(?:दिक्कत|कठिनाई|तकलीफ)|नहीं\s*आ\s*रही|फूल\s*रही)|"
            r"(?:saans|sans)\s*(?:lene\s*mein|nahi\s*aa\s*rahi|phool\s*rahi|takleef|mushkil)"
            r")",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "stroke_symptoms",
        re.compile(
            r"(?:"
            r"(?:face\s+droop(?:ing)?|facial\s+droop(?:ing)?|droopy\s+face|arm\s+weakness|one[- ]sided\s+weakness|weakness\s+on\s+one\s+side|slurred\s+speech|sudden\s+numbness|sudden\s+weakness|sudden\s+(?:severe\s+)?confusion|stroke\s+symptoms)|"
            r"మాట\s*తడబడుతోంది|ఒక\s*వైపు\s*చెయ్యి\s*పనిచేయడం\s*లేదు|ముఖం\s*వంకర|"
            r"(?:maata|mata)\s*(?:thadabaduthondi|tadabaduthondi)|(?:cheyi|cheyyi)\s*(?:padipoindi|panicheyatledu)|"
            r"अचानक\s*(?:कमजोरी|सुन्नपन)|आवाज\s*लड़खड़ा|चेहरा\s*टेढ़ा|लकवा|"
            r"(?:ek\s+taraf|haath|chehra)\s*(?:kamjori|sunn|tedha|lakwa)"
            r")",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "unconsciousness",
        re.compile(
            r"(?:"
            r"(?:unconscious|lost\s+consciousness|passed\s+out|blacked\s+out|fainted|fainting|unresponsive|collapsed)|"
            r"స్పృహ\s*(?:తప్పి|కోల్పోయ|లేదు)|"
            r"(?:spruha|sprha)\s*(?:thappi|tappi|kolpoy|ledu)|"
            r"बेहोश|होश\s*(?:नहीं\s*है|खो\s*दिया)|"
            r"(?:behosh|hosh\s*nahi)"
            r")",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "severe_bleeding",
        re.compile(
            r"(?:"
            r"(?:severe|heavy|uncontrolled)\s*bleeding|bleeding\s+won'?t\s+stop|"
            r"(?:cough(?:ed|ing)?|vomit(?:ed|ing)?)\s+(?:up\s+)?blood|blood\s+in\s+(?:vomit|cough|sputum)|hemoptysis|hematemesis|"
            r"తీవ్రమైన\s*రక్తస్రావం|రక్తం\s*ఆగడం\s*లేదు|"
            r"(?:raktham|raktam)\s*(?:ekkuva|aagatledu|agatledu)|"
            r"तेज\s*खून\s*बह|रक्तस्राव\s*रुक\s*नहीं|खून\s*की\s*उल्टी|खांसी\s*में\s*खून|"
            r"(?:khoon|khun)\s*(?:bahut|tej|ruk\s*nahi|ki\s*ulti)"
            r")",
            flags=re.IGNORECASE,
        ),
    ),
    (
        "seizure_or_overdose_or_crisis",
        re.compile(
            r"(?:prolonged\s+seizure|first\s+seizure|overdose|poisoning|suicidal(?:\s+ideation)?|thoughts?\s+of\s+(?:suicide|self-?harm|hurting\s+myself)|want\s+to\s+end\s+my\s+life|kill\s+myself|self-?harm)",
            flags=re.IGNORECASE,
        ),
    ),
]

_EMERGENCY_REPLIES: Dict[str, str] = {
    "en": (
        "**URGENT MEDICAL ALERT:** The symptoms you described (such as chest pain/tightness, severe breathing trouble, "
        "stroke signs, fainting, severe bleeding, coughing/vomiting blood, severe allergic swelling, or crisis thoughts) "
        "may indicate a medical emergency. **Please call emergency services (108 / 112) right away, go to the nearest "
        "emergency room, or tap the red SOS button**—do not wait for AI advice. I cannot rule out an emergency."
    ),
    "hi": (
        "**आपातकालीन चिकित्सा चेतावनी:** ये लक्षण गंभीर आपात स्थिति हो सकते हैं। कृपया AI की प्रतीक्षा न करें और **तुरंत "
        "आपातकालीन सेवा (108 / 112) पर कॉल करें, नजदीकी आपातकालीन अस्पताल जाएँ, या लाल SOS बटन दबाएँ।** "
        "मैं आपात स्थिति को खारिज नहीं कर सकता।"
    ),
    "te": (
        "**అత్యవసర వైద్య హెచ్చరిక:** ఈ లక్షణాలు తీవ్రమైన వైద్య అత్యవసర పరిస్థితి కావచ్చు. దయచేసి AI సలహా కోసం వేచి "
        "ఉండకుండా **తక్షణమే 108 / 112 కు కాల్ చేయండి, సమీపంలోని ఎమర్జెన్సీ రూమ్‌కు వెళ్లండి లేదా ఎరుపు SOS బటన్‌ను నొక్కండి.** "
        "ఇది అత్యవసర పరిస్థితి కాదని నేను నిర్ధారించలేను."
    ),
}


@dataclass(frozen=True)
class EmergencyCheckResult:
    triggered: bool
    matched_categories: List[str]
    negated_categories: List[str]
    reply: str = ""


def _clause_is_negated(text: str, start: int, end: int) -> bool:
    """
    Check the local clause around `[start:end]` for negation words, excluding
    negation tokens that are inherently part of the matched emergency phrase itself
    (e.g., "cannot breathe", "ఊపిరి ఆడటం లేదు", "saans nahi aa rahi").
    """
    # Split on punctuation AND multilingual conjunctions so adjacent clauses don't bleed negation
    prefix = text[:start]
    suffix = text[end:]
    conj_re = re.compile(r"(?:[.,;!?]|\b(?:and|or|but|aur|lekin)\b|మరియు|కానీ|और|लेकिन)", flags=re.IGNORECASE)

    pre_parts = conj_re.split(prefix)
    post_parts = conj_re.split(suffix)
    local_pre = pre_parts[-1] if pre_parts else ""
    local_post = post_parts[0] if post_parts else ""

    # Only check negation outside the matched emergency span itself
    surrounding = f"{local_pre} {local_post}".strip()
    return bool(_NEGATION_RE.search(surrounding))


def check_multilingual_emergency(message: str, response_language: str = "en") -> EmergencyCheckResult:
    text = (message or "").strip()
    if not text:
        return EmergencyCheckResult(triggered=False, matched_categories=[], negated_categories=[])

    matched: List[str] = []
    negated: List[str] = []

    for category, pattern in _EMERGENCY_PATTERNS:
        for m in pattern.finditer(text):
            if _clause_is_negated(text, m.start(), m.end()):
                if category not in negated:
                    negated.append(category)
            else:
                if category not in matched:
                    matched.append(category)

    if matched:
        lang = response_language if response_language in _EMERGENCY_REPLIES else "en"
        return EmergencyCheckResult(
            triggered=True,
            matched_categories=matched,
            negated_categories=negated,
            reply=_EMERGENCY_REPLIES[lang],
        )

    return EmergencyCheckResult(triggered=False, matched_categories=[], negated_categories=negated)
