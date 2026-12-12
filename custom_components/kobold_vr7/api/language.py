"""Normalización del idioma para la cabecera Accept-Language."""

from typing import Optional


def format_language(language: Optional[str]) -> str:
    """Normaliza el idioma al formato ``xx-YY`` que esperan las APIs."""

    if not language:
        return "es-ES"

    language = language.replace("_", "-")
    if "-" in language:
        parts = language.split("-")
        return f"{parts[0].lower()}-{parts[-1].upper()}"

    if len(language) == 2:
        return f"{language.lower()}-{language.upper()}"

    return language
