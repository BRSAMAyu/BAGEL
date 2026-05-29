"""Language auto-detection — identify project languages from config files."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class LanguageInfo:
    language: str
    config_file: str
    server: str
    confidence: float = 1.0


DETECTION_RULES: list[tuple[str, str, str]] = [
    ("python", "pyproject.toml", "pylsp"),
    ("python", "setup.py", "pylsp"),
    ("python", "requirements.txt", "pylsp"),
    ("typescript", "tsconfig.json", "tsserver"),
    ("javascript", "package.json", "tsserver"),
    ("rust", "Cargo.toml", "rust-analyzer"),
    ("go", "go.mod", "gopls"),
    ("java", "pom.xml", "jdtls"),
    ("java", "build.gradle", "jdtls"),
    ("ruby", "Gemfile", "solargraph"),
    ("cpp", "CMakeLists.txt", "clangd"),
]


def detect_languages(project_root: Path) -> list[LanguageInfo]:
    """Detect languages from project config files."""
    results: list[LanguageInfo] = []
    seen: set[str] = set()

    for lang, config_file, server in DETECTION_RULES:
        if lang in seen:
            continue
        if (project_root / config_file).exists():
            results.append(LanguageInfo(
                language=lang,
                config_file=config_file,
                server=server,
            ))
            seen.add(lang)

    # Fallback: scan file extensions
    if not results:
        ext_counts: dict[str, int] = {}
        for f in project_root.rglob("*"):
            if f.is_file() and not f.name.startswith("."):
                ext = f.suffix.lower()
                if ext in (".py", ".ts", ".js", ".rs", ".go", ".java", ".rb", ".cpp", ".c"):
                    ext_counts[ext] = ext_counts.get(ext, 0) + 1

        ext_to_lang = {
            ".py": ("python", "pylsp"),
            ".ts": ("typescript", "tsserver"),
            ".js": ("javascript", "tsserver"),
            ".rs": ("rust", "rust-analyzer"),
            ".go": ("go", "gopls"),
            ".java": ("java", "jdtls"),
            ".rb": ("ruby", "solargraph"),
            ".cpp": ("cpp", "clangd"),
            ".c": ("c", "clangd"),
        }
        for ext, count in sorted(ext_counts.items(), key=lambda x: -x[1]):
            if ext in ext_to_lang:
                lang, server = ext_to_lang[ext]
                results.append(LanguageInfo(
                    language=lang,
                    config_file=f"*{ext}",
                    server=server,
                    confidence=min(count / 5.0, 1.0),
                ))
                if len(results) >= 3:
                    break

    return results
