import sys
import re
from pathlib import Path
from typing import List, Tuple


# ── regex patterns ────────────────────────────────────────────
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")

ABSTRACT_KW = re.compile(
    r"\b(abstract|a b s t r a c t|摘要|概要|résumé|resumen|sommario|抄録)\b",
    re.IGNORECASE,
)

REFERENCE_KW = re.compile(
    r"\b(references?|bibliography|works\s+citied|cited\s+works|"
    r"参考文献|参考|bibliographie|referencias|références|"
    r"literatur|literaturverzeichnis|참고\s?문헌)\b",
    re.IGNORECASE,
)

METADATA_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"https?://",
        r"\bdoi\b",
        r"\bReceived:",
        r"\bAccepted:",
        r"\bPublished\s",
        r"^\s*Check\s+for\s+updates?\s*$",
        r"\bUniversity\b",
        r"\bInstitute\b",
        r"\bCollege\b",
        r"\bLaboratory\b",
        r"\bSchool\s+of\b",
        r"\bDepartment\b",
        r"\bCorrespondence\b",
        r"©",
        r"\bE-mail\b",
        r"\bemail\b",
        r"\bThese\s+authors\s+contributed\s+equally\b",
        r"\bcontributed\s+equally\b",
        r"\bORCID\b",
    ]
]

# Known top-level chapter names (case-insensitive matching)
KNOWN_CHAPTER_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"^(?:\d+\.?\s+)?(?:introduction|intro)\b",
        r"^(?:\d+\.?\s+)?(?:methods?|methodology|experimental\s+setup"
        r"|materials?\s+and\s+methods?|experimental\s+procedures?)\b",
        r"^(?:\d+\.?\s+)?(?:results?|findings)\b",
        r"^(?:\d+\.?\s+)?(?:discussion)\b",
        r"^(?:\d+\.?\s+)?(?:conclusions?|summary|concluding\s+remarks)\b",
        r"^(?:\d+\.?\s+)?(?:related\s+work|literature\s+review|background)\b",
        r"^(?:\d+\.?\s+)?(?:acknowledg?ments?)\b",
        r"^(?:\d+\.?\s+)?(?:results?\s+and\s+discussion)\b",
        r"^(?:\d+)?\s*(?:main)\b",
        r"^(?:\d+\.?\s+)?(?:supplementary|supporting\s+information"
        r"|supplementary\s+materials?)\b",
    ]
]


def _looks_like_metadata(text: str) -> bool:
    # Dense <sup> tags → author line (≥5 per block).  Body-text
    # citations like "<sup>1</sup>" have far fewer, so they won't match.
    sup_count = len(re.findall(r"<\s*sup\s*[^>]*>", text, re.IGNORECASE))
    if sup_count >= 5:
        return True

    for p in METADATA_PATTERNS:
        if p.search(text):
            return True
    return len(text) < 120


def _is_known_chapter(heading: str) -> bool:
    """Return True if heading text names a known top-level chapter."""
    for p in KNOWN_CHAPTER_PATTERNS:
        if p.search(heading):
            return True
    return False


def _section_number_depth(heading: str) -> int:
    """Extract numbering depth: '1. Intro'→1, '2.1 Data'→2, '2.1.1'→3, else 0."""
    m = re.match(r"^(\d+(?:\.\d+)*)\b", heading.strip())
    if m:
        return len(m.group(1).split("."))
    return 0


def _count_paragraphs(lines: List[str]) -> int:
    count = 0
    in_block = False
    for line in lines:
        if line.strip():
            if not in_block:
                count += 1
                in_block = True
        else:
            in_block = False
    return count


def _paragraph_blocks(lines: List[str]) -> List[List[str]]:
    blocks = []
    current = []
    for line in lines:
        if line.strip():
            current.append(line)
        else:
            if current:
                blocks.append(current)
                current = []
    if current:
        blocks.append(current)
    return blocks


def _split_title_body(content_lines: List[str]) -> Tuple[int, int, str]:
    """
    Split the title-section content (starting with the heading line) into
    metadata paragraphs and body paragraphs.

    The body is everything from the first non-metadata block to the end
    of the section (i.e. until the next heading).  No further subdivision.

    Returns (metadata_paragraphs, body_paragraphs, body_text).
    """
    if len(content_lines) <= 1:
        return 0, 0, ""

    blocks = _paragraph_blocks(content_lines[1:])
    if not blocks:
        return 0, 0, ""

    body_start = len(blocks)
    for i, block in enumerate(blocks):
        if not _looks_like_metadata(" ".join(block)):
            body_start = i
            break

    metadata_count = body_start
    body_count = len(blocks) - body_start
    body_text = "\n\n".join(" ".join(b) for b in blocks[body_start:]) if body_count > 0 else ""
    return metadata_count, body_count, body_text


def _compute_display_level(
    sections: List[Tuple[str, str, int, int, str]],
) -> List[int]:
    """
    Assign a display level (1..N) to each section.
    For chapters, the level is based on semantic name recognition,
    NOT on the raw # count.

    - Known chapter names (Introduction, Methods, Results, etc.) → level 1
    - Numbered sub-sections (1.1, 2.3.1) → level = numbering depth
    - Everything else → level 2 (sub-section by default)
    """
    display_levels: List[int] = []

    for heading, stype, raw_level, _paras, _content in sections:
        if stype == "chapter":
            if _is_known_chapter(heading):
                display_levels.append(1)
            else:
                num_depth = _section_number_depth(heading)
                if num_depth >= 2:
                    display_levels.append(num_depth)
                else:
                    display_levels.append(2)
        else:
            display_levels.append(raw_level if raw_level > 0 else 0)

    return display_levels


def split_sections(text: str) -> List[Tuple[str, str, int, int, str]]:
    """
    Split markdown text by headings and classify each section.
    Returns list of (heading_text, section_type, raw_level, paragraph_count, content_text).
    content_text is the full text of the section (heading + body) for translation.
    """
    lines = text.split("\n")

    # ── Pass 1: locate all headings ───────────────────────────
    raw_sections = []  # (level, heading_text, start_line, end_line)
    current_level = 0
    current_heading = None
    current_start = 0
    pre_heading_lines: List[str] = []

    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m:
            if current_heading is not None:
                raw_sections.append((current_level, current_heading, current_start, i))
            current_level = len(m.group(1))
            current_heading = m.group(2).strip()
            current_start = i
        elif current_heading is None:
            pre_heading_lines.append(line)

    if current_heading is not None:
        raw_sections.append((current_level, current_heading, current_start, len(lines)))

    if not raw_sections:
        return [("(no headings found)", "chapter", 1, _count_paragraphs(lines))]

    # ── Pass 2: find the main title heading ───────────────────
    # Title = heading with the smallest # count (highest HTML level).
    min_level = min(l for l, _, _, _ in raw_sections)
    title_idx = 0
    for i, (l, _, _, _) in enumerate(raw_sections):
        if l == min_level:
            title_idx = i
            break

    # ── Pass 3: build result ──────────────────────────────────
    result: List[Tuple[str, str, int, int, str]] = []

    # Pre-heading frontmatter (e.g. images, before any heading)
    fm_paras = _count_paragraphs(pre_heading_lines)
    if fm_paras > 0:
        result.append(("(images, logos, etc.)", "frontmatter", 0, fm_paras,
                       "\n".join(pre_heading_lines)))

    # Headings before title → frontmatter (e.g. journal name banner)
    for i in range(title_idx):
        level, heading, start, end = raw_sections[i]
        content = lines[start:end]
        result.append((heading, "frontmatter", level, _count_paragraphs(content),
                       "\n".join(content)))

    # ── Title section ─────────────────────────────────────────
    title_level, title_heading, title_start, title_end = raw_sections[title_idx]
    title_content = lines[title_start:title_end]
    _meta_n, body_n, body_text = _split_title_body(title_content)

    # Title = just the heading line (1 paragraph)
    result.append((title_heading, "title", title_level, 1, title_content[0]))

    # Everything else between title and next heading = one block
    abstract_found_in_title = False
    if body_n > 0:
        result.append(("(abstract / intro)", "abstract", title_level + 1, body_n,
                       body_text))
        abstract_found_in_title = True

    # ── Remaining sections ────────────────────────────────────
    for i in range(title_idx + 1, len(raw_sections)):
        level, heading, start, end = raw_sections[i]
        content = lines[start:end]
        paras = _count_paragraphs(content)
        heading_lower = heading.lower().strip()

        if ABSTRACT_KW.search(heading_lower) and not abstract_found_in_title:
            result.append((heading, "abstract", level, paras, "\n".join(content)))
            abstract_found_in_title = True
        elif REFERENCE_KW.search(heading_lower):
            result.append((heading, "references", level, paras, "\n".join(content)))
            break
        else:
            result.append((heading, "chapter", level, paras, "\n".join(content)))

    return result


# ── CLI ────────────────────────────────────────────────────────

TYPE_LABELS = {
    "frontmatter": "[FRONTMATTER]",
    "title":       "[TITLE]",
    "abstract":    "[ABSTRACT]",
    "chapter":     "[CHAPTER]",
    "references":  "[REFERENCES — discarded]",
}


def main():
    if len(sys.argv) < 2:
        print("Usage: python step2_split.py <markdown_file>")
        sys.exit(1)

    md_path = sys.argv[1]
    if not Path(md_path).is_file():
        print(f"Error: File not found: {md_path}")
        sys.exit(1)

    with open(md_path, "r", encoding="utf-8") as f:
        text = f.read()

    sections = split_sections(text)
    display_levels = _compute_display_level(sections)

    print(f"\n{'='*70}")
    print(f"  File: {Path(md_path).name}")
    print(f"  Sections identified: {len(sections)}")
    print(f"{'='*70}\n")

    for (heading, stype, _raw_level, paras, _content), dl in zip(sections, display_levels):
        label = TYPE_LABELS.get(stype, f"[{stype}]")
        indent = "  " * max(0, dl - 1) if dl > 0 else ""
        display = heading[:70] + "..." if len(heading) > 70 else heading
        print(f"  {indent}{label:<28s} {display:<45s} {paras:>4d} paragraphs")

    print(f"\n{'-'*70}")

    counts = {}
    for _, stype, _, _, _ in sections:
        counts[stype] = counts.get(stype, 0) + 1

    top_chapters = sum(
        1 for (_, t, _, _, _), dl in zip(sections, display_levels)
        if t == "chapter" and dl == 1
    )
    sub_chapters = sum(
        1 for (_, t, _, _, _), dl in zip(sections, display_levels)
        if t == "chapter" and dl >= 2
    )
    total_paras = sum(p for _, t, _, p, _ in sections if t != "references")

    print(f"  Title:       {counts.get('title', 0)}")
    print(f"  Abstract:    {counts.get('abstract', 0)}")
    print(f"  Chapters:    {counts.get('chapter', 0)}  ({top_chapters} top-level + {sub_chapters} sub-sections)")
    print(f"  References:  {counts.get('references', 0)} (discarded)")
    print(f"  ─────────────────────────────")
    print(f"  Paragraphs to keep: {total_paras}")
    print()


if __name__ == "__main__":
    main()
