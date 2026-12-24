from __future__ import annotations

import re
from pathlib import Path

CATEGORY_FOLDERS = {
    "books_documents": "Books & Documents",
    "images_designs": "Images & Designs",
    "audio": "Media/Audio",
    "video": "Media/Video",
    "archives": "Archives",
    "software_games": "Software & Games",
    "operating_system_images": "Operating System Images",
    "code_projects": "Code & Projects",
    "other": "Other",
    "unknown": "Unsorted",
}

ISLAMIC_TERMS = (
    "quran", "qur'an", "tafsir", "tafseer", "hadith", "hadees", "fiqh",
    "seerah", "sirah", "islamic", "islam", "sunnah", "aqeedah", "aqidah",
    "تفسیر", "قرآن", "حدیث", "فقہ", "سیرت", "اسلام"
)
ELECTRONICS_TERMS = (
    "electronics", "circuit", "schematic", "pcb", "arduino", "raspberry pi",
    "microcontroller", "datasheet", "embedded systems", "esp32", "sensor"
)
STUDY_TERMS = ("lecture", "class notes", "assignment", "past paper", "syllabus", "exam", "textbook", "course notes")
LANGUAGE_FOLDERS = {
    "urdu": "Urdu", "ur": "Urdu", "arabic": "Arabic", "ar": "Arabic",
    "english": "English", "en": "English", "unknown": "Unsorted",
}


def detect_language(language_hint: str, text: str, title: str = "") -> str:
    hint = (language_hint or "").strip().lower()
    if hint in LANGUAGE_FOLDERS:
        return LANGUAGE_FOLDERS[hint]
    sample = (title + " " + text[:12000])
    if re.search(r"[\u0600-\u06ff]", sample):
        # Arabic and Urdu share the Arabic script; prefer explicit metadata where available.
        return "Urdu-Arabic Script (review)"
    if re.search(r"[A-Za-z]", sample):
        return "English"
    return "Unsorted"


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(term.casefold() in lowered for term in terms)


def destination_for(
    name: str,
    category: str,
    title: str = "",
    author: str = "",
    *,
    subject: str = "",
    keywords: str = "",
    language_hint: str = "unknown",
    content: str = "",
    ai_suggestion: dict | None = None,
) -> str:
    """Choose a conservative folder using extracted metadata and saved local-AI suggestions."""
    ext = Path(name).suffix.lower()
    suggestion = ai_suggestion or {}
    ai_title = str(suggestion.get("title") or "")
    ai_author = str(suggestion.get("author") or "")
    ai_category = str(suggestion.get("category") or "").lower()
    ai_subject = str(suggestion.get("subject") or suggestion.get("topic") or "")
    evidence = " ".join((name, title, author, subject, keywords, content[:12000], ai_title, ai_author, ai_subject))
    combined = " ".join((evidence, ai_category)).casefold()

    folder = CATEGORY_FOLDERS.get(category, "Unsorted")
    if category == "books_documents":
        language = detect_language(language_hint, content, title or ai_title or name)
        if _contains(combined, ISLAMIC_TERMS):
            folder = "Books & Documents/Islamic"
            if language == "Urdu":
                folder += "/Urdu"
            elif language == "Arabic":
                folder += "/Arabic"
            elif language == "English":
                folder += "/English"
        elif _contains(combined, ELECTRONICS_TERMS):
            folder = "Books & Documents/Electronics"
        elif _contains(combined, STUDY_TERMS):
            folder = "Books & Documents/Study Resources"
        elif language in {"Urdu", "Arabic", "English"}:
            folder = f"Books & Documents/{language}"
        elif language == "Urdu-Arabic Script (review)":
            folder = "Books & Documents/Urdu-Arabic Review"
        elif ext in {".doc", ".docx", ".odt", ".rtf", ".txt", ".md"}:
            folder = "Books & Documents/Text Documents"
        else:
            folder = "Books & Documents/Unsorted"
        if ext in {".doc", ".docx", ".odt", ".rtf", ".txt", ".md"} and "Books & Documents/Unsorted" == folder:
            folder = "Books & Documents/Text Documents"
    elif category == "software_games":
        if ext in {".exe", ".msi", ".msix", ".appx"}:
            folder = "Software & Games/Windows"
        elif ext in {".dmg", ".pkg"}:
            folder = "Software & Games/macOS"
        elif ext in {".deb", ".rpm", ".appimage", ".flatpak", ".snap"}:
            folder = "Software & Games/Linux"
        elif ext == ".apk":
            folder = "Software & Games/Android"
    elif category == "operating_system_images":
        if any(x in name.lower() for x in ("windows", "win11", "win10")):
            folder = "Operating System Images/Windows"
        elif any(x in name.lower() for x in ("ubuntu", "debian", "fedora", "linux", "kali", "mint")):
            folder = "Operating System Images/Linux"
        elif any(x in name.lower() for x in ("macos", "osx", "ventura", "sonoma")):
            folder = "Operating System Images/macOS"
    elif category == "audio" or category == "video":
        if _contains(combined, ("quran recitation", "tilawat", "تلاوت", "قرأت")):
            folder = "Media/Quran Recitations"
        elif _contains(combined, ("lecture", "dars", "bayan", "درس", "بیان")):
            folder = "Media/Lectures"
        elif _contains(combined, ("documentary", "documentaries")):
            folder = "Media/Documentaries"
        elif _contains(combined, ("movie", "film", "cinema")):
            folder = "Media/Movies"
    elif category == "images_designs" and _contains(combined, ELECTRONICS_TERMS):
        folder = "Images & Designs/Electronics"
    return folder


def classification_details(
    name: str, category: str, title: str = "", author: str = "", *,
    subject: str = "", keywords: str = "", language_hint: str = "unknown",
    content: str = "", ai_suggestion: dict | None = None,
) -> dict:
    """Explain a conservative topic decision and expose confidence for review."""
    suggestion = ai_suggestion or {}
    fields = [name, title, author, subject, keywords, content[:12000],
              str(suggestion.get("title") or ""), str(suggestion.get("subject") or suggestion.get("topic") or ""),
              str(suggestion.get("category") or "")]
    evidence = " ".join(fields).casefold()
    groups = {
        "Islamic": ISLAMIC_TERMS,
        "Electronics": ELECTRONICS_TERMS,
        "Study Resources": STUDY_TERMS,
        "Quran Recitations": ("quran recitation", "tilawat", "تلاوت", "قرأت"),
        "Lectures": ("lecture", "dars", "bayan", "درس", "بیان"),
        "Documentaries": ("documentary", "documentaries"),
        "Movies": ("movie", "film", "cinema"),
    }
    scores = {}
    for label, terms in groups.items():
        hits = [term for term in terms if term.casefold() in evidence]
        if hits:
            # Independent signals matter more than repeated mentions in one field.
            scores[label] = min(0.98, 0.48 + 0.12 * min(len(hits), 3))
    folder = destination_for(name, category, title, author, subject=subject,
        keywords=keywords, language_hint=language_hint, content=content,
        ai_suggestion=suggestion)
    ai_conf = suggestion.get("confidence")
    try:
        ai_conf = max(0.0, min(1.0, float(ai_conf))) if ai_conf is not None else None
    except (TypeError, ValueError):
        ai_conf = None
    chosen = next((label for label in groups if label.casefold() in folder.casefold()), "")
    if chosen and chosen in scores:
        confidence = scores[chosen]
        reason = "Matched topic terms: " + ", ".join(term for term in groups[chosen] if term.casefold() in evidence)[:240]
    elif category in {"software_games", "operating_system_images", "audio", "video", "archives", "code_projects"}:
        confidence, reason = 0.78, "Destination follows the indexed file category and/or platform extension."
    elif category == "books_documents":
        language = detect_language(language_hint, content, title or name)
        if language in {"Urdu", "Arabic", "English"} and language_hint not in {"unknown", ""}:
            confidence, reason = 0.72, "Language folder is based on extracted document language metadata."
        else:
            confidence, reason = 0.52, "General document routing; no strong subject match was found."
    else:
        confidence, reason = 0.35, "Insufficient subject evidence; manual review is recommended."
    if ai_conf is not None:
        confidence = min(0.99, confidence * 0.7 + ai_conf * 0.3)
        reason += f" Local AI confidence: {ai_conf:.0%}."
    return {"destination": folder, "confidence": round(confidence, 2),
            "reason": reason, "needs_review": confidence < 0.6,
            "topic_scores": scores}


def suggested_filename(name: str, title: str = "", author: str = "", ai_suggestion: dict | None = None) -> str:
    """Suggest a descriptive name; caller must not rename without a separate explicit action."""
    suggestion = ai_suggestion or {}
    chosen_title = str(suggestion.get("title") or title or "").strip()
    chosen_author = str(suggestion.get("author") or author or "").strip()
    if not chosen_title:
        return name
    stem = re.sub(r'[<>:"/\\\\|?*\x00-\x1f]+', " ", chosen_title)
    stem = re.sub(r"\s+", " ", stem).strip(" .")
    if chosen_author:
        clean_author = re.sub(r'[<>:"/\\\\|?*\x00-\x1f]+', " ", chosen_author)
        clean_author = re.sub(r"\s+", " ", clean_author).strip(" .")
        if clean_author:
            stem = f"{stem} - {clean_author}"
    if not stem:
        return name
    return (stem[:160].rstrip() + Path(name).suffix.lower())
