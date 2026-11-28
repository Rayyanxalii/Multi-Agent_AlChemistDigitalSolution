"""Tool for Agent 4: hard numbers about the draft, computed in code.

LLMs are bad at counting words or spotting the keyword position. Giving the
Critic measured facts makes its score consistent and explainable.
"""

import re
from dataclasses import asdict, dataclass

# Phrases that make text sound machine-written. Kept short and specific so
# normal writing isn't flagged.
AI_CLICHES = [
    "in today's fast-paced world",
    "in today's digital age",
    "in the ever-evolving",
    "ever-evolving landscape",
    "delve into",
    "let's dive in",
    "dive deep into",
    "unlock the power",
    "unlock the potential",
    "game-changer",
    "a testament to",
    "navigate the complexities",
    "navigating the landscape",
    "it's important to note",
    "it is important to note",
    "in conclusion",
    "rich tapestry",
    "embark on a journey",
    "look no further",
    "at the end of the day",
    "elevate your",
    "harness the power",
    "seamlessly integrate",
    "revolutionize the way",
]


@dataclass
class TextMetrics:
    word_count: int
    sentence_count: int
    avg_sentence_length: float
    flesch_reading_ease: float
    h1_count: int
    h2_count: int
    h3_count: int
    keyword: str
    keyword_count: int
    keyword_density_percent: float
    keyword_in_h1: bool
    keyword_in_first_100_words: bool
    keyword_in_an_h2: bool
    keyword_in_meta_title: bool
    keyword_in_meta_description: bool
    meta_title_length: int
    meta_description_length: int
    cliches_found: list[str]

    def as_dict(self) -> dict:
        return asdict(self)


def _plain_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown, flags=re.DOTALL)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)  # images
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # keep link text
    text = re.sub(r"[#>*_`|-]", " ", text)
    return text


def _count_syllables(word: str) -> int:
    # A simple vowel-group heuristic; accurate enough for a readability score.
    word = word.lower()
    groups = re.findall(r"[aeiouy]+", word)
    count = len(groups)
    if word.endswith("e") and count > 1:
        count -= 1
    return max(count, 1)


def _contains(haystack: str, keyword: str) -> bool:
    return keyword.lower() in haystack.lower()


def analyze(markdown: str, keyword: str, meta_title: str, meta_description: str) -> TextMetrics:
    plain = _plain_text(markdown)
    words = re.findall(r"[A-Za-z0-9']+", plain)
    sentences = [s for s in re.split(r"[.!?]+\s", plain) if s.strip()]
    word_count = len(words)
    sentence_count = max(len(sentences), 1)
    syllables = sum(_count_syllables(word) for word in words) or 1

    avg_sentence_length = word_count / sentence_count
    # Standard Flesch formula: higher = easier. 60-70 is plain English.
    flesch = 206.835 - 1.015 * avg_sentence_length - 84.6 * (syllables / max(word_count, 1))

    h1_lines = re.findall(r"^#\s+(.+)$", markdown, flags=re.MULTILINE)
    h2_lines = re.findall(r"^##\s+(.+)$", markdown, flags=re.MULTILINE)
    h3_lines = re.findall(r"^###\s+(.+)$", markdown, flags=re.MULTILINE)

    keyword_count = len(re.findall(re.escape(keyword.lower()), plain.lower())) if keyword else 0
    keyword_words = max(len(keyword.split()), 1)
    density = (keyword_count * keyword_words / max(word_count, 1)) * 100
    first_100 = " ".join(words[:100])

    lowered = markdown.lower()
    return TextMetrics(
        word_count=word_count,
        sentence_count=sentence_count,
        avg_sentence_length=round(avg_sentence_length, 1),
        flesch_reading_ease=round(flesch, 1),
        h1_count=len(h1_lines),
        h2_count=len(h2_lines),
        h3_count=len(h3_lines),
        keyword=keyword,
        keyword_count=keyword_count,
        keyword_density_percent=round(density, 2),
        keyword_in_h1=any(_contains(line, keyword) for line in h1_lines),
        keyword_in_first_100_words=_contains(first_100, keyword),
        keyword_in_an_h2=any(_contains(line, keyword) for line in h2_lines),
        keyword_in_meta_title=_contains(meta_title, keyword),
        keyword_in_meta_description=_contains(meta_description, keyword),
        meta_title_length=len(meta_title),
        meta_description_length=len(meta_description),
        cliches_found=[phrase for phrase in AI_CLICHES if phrase in lowered],
    )
