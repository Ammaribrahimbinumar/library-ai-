from __future__ import annotations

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

def destination_for(name: str, category: str, title: str = "", author: str = "") -> str:
    """Return a conservative relative destination; never changes the source file."""
    ext = Path(name).suffix.lower()
    folder = CATEGORY_FOLDERS.get(category, "Unsorted")
    if category == "books_documents":
        if ext == ".pdf" and (title or author):
            folder = "Books & Documents/Identified PDFs"
        elif ext in {".doc", ".docx", ".odt", ".rtf", ".txt", ".md"}:
            folder = "Books & Documents/Text Documents"
        else:
            folder = "Books & Documents/Unsorted"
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
    return folder

