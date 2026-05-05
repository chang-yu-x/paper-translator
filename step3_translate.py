import sys
import os
import re
from pathlib import Path
from typing import List, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed

from openai import OpenAI

from step2_split import split_sections

# ── DeepSeek config ───────────────────────────────────────────
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-v4-pro"
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
MAX_WORDS_PER_BATCH = 1500
MAX_WORKERS = 10


# ── helpers ───────────────────────────────────────────────────

def _count_words(text: str) -> int:
    return len(text.split())


def _paragraph_blocks(lines: List[str]) -> List[str]:
    """Split lines into paragraph blocks (separated by blank lines)."""
    paras = []
    current = []
    for line in lines:
        if line.strip():
            current.append(line)
        else:
            if current:
                paras.append("\n".join(current))
                current = []
    if current:
        paras.append("\n".join(current))
    return paras


def _split_into_batches(paragraphs: List[str], max_words: int) -> List[List[str]]:
    """Split paragraphs into batches, each ≤ max_words. Never mid-paragraph."""
    batches = []
    cur_batch = []
    cur_words = 0
    for para in paragraphs:
        w = _count_words(para)
        if cur_batch and cur_words + w > max_words:
            batches.append(cur_batch)
            cur_batch = []
            cur_words = 0
        cur_batch.append(para)
        cur_words += w
    if cur_batch:
        batches.append(cur_batch)
    return batches


# ── API call (runs inside thread pool) ────────────────────────

def _call_deepseek(api_key: str, section_name: str, batch_idx: int,
                   total_batches: int, paragraphs: List[str]) -> str:
    client = OpenAI(api_key=api_key, base_url=DEEPSEEK_BASE_URL)
    n = len(paragraphs)
    prompt = (
        f"你是学术论文翻译专家，正在翻译【{section_name}】部分"
        f"（第{batch_idx}/{total_batches}批）。\n"
        f"原文共{n}个段落，请翻译成中文，输出恰好{n}个段落。\n"
        f"段落之间用空行分隔，只输出译文，不要输出任何解释或说明。"
    )
    source = "\n\n".join(paragraphs)
    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": source},
        ],
        temperature=0.1,
    )
    return response.choices[0].message.content


# ── section → batch tasks ─────────────────────────────────────

def _prepare_section(heading: str, stype: str, content: str):
    """Return (heading_line, paragraphs_for_translation) for a section."""
    lines = content.split("\n")

    heading_line = ""
    body_start = 0
    if lines and re.match(r"^#{1,6}\s+", lines[0]):
        heading_line = lines[0]
        body_start = 1

    body_paras = _paragraph_blocks(lines[body_start:])

    if stype == "title":
        title_text = re.sub(r"^#{1,6}\s+", "", heading_line)
        if not body_paras and title_text.strip():
            body_paras = [title_text]
        heading_line = heading_line[:heading_line.index(" ") + 1] if " " in heading_line else "# "

    return heading_line, body_paras


def translate_markdown(md_path: str, api_key: str) -> str:
    with open(md_path, "r", encoding="utf-8") as f:
        original = f.read()

    sections = split_sections(original)

    # ── Phase 1: collect all batch tasks ────────────────────
    # Task: (sec_idx, batch_idx, section_name, paragraphs)
    # Result stored in: section_results[sec_idx] = {batch_idx: translated_text}
    section_meta = []  # per-section: (heading_line, is_translatable, original_content)
    all_tasks = []     # (sec_idx, batch_idx, total_batches, heading, paragraphs)

    for sec_idx, (heading, stype, _level, _paras, content) in enumerate(sections):
        if stype == "references" or stype == "frontmatter":
            section_meta.append(("", False, content))
        else:
            hl, body_paras = _prepare_section(heading, stype, content)
            batches = _split_into_batches(body_paras, MAX_WORDS_PER_BATCH)
            total = len(batches)
            for batch_idx, batch in enumerate(batches, 1):
                all_tasks.append((sec_idx, batch_idx, total, heading, batch))
            section_meta.append((hl, True, content))

    # ── Phase 2: parallel translate ─────────────────────────
    # results[sec_idx][batch_idx] = translated_text
    from collections import defaultdict
    results = defaultdict(dict)

    if all_tasks:
        print(f"  Submitting {len(all_tasks)} batch task(s) to {MAX_WORKERS} workers...")
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            future_map = {}
            for (sec_idx, batch_idx, total, heading, batch) in all_tasks:
                fut = executor.submit(
                    _call_deepseek, api_key,
                    f"{heading}",
                    batch_idx, total, batch,
                )
                future_map[fut] = (sec_idx, batch_idx, heading, batch)

            for fut in as_completed(future_map):
                sec_idx, batch_idx, heading, batch = future_map[fut]
                try:
                    results[sec_idx][batch_idx] = fut.result()
                except Exception as e:
                    print(f"  [ERROR] [{heading}] batch {batch_idx}: {e}")
                    results[sec_idx][batch_idx] = "\n\n".join(
                        f"【翻译失败】 {p}" for p in batch
                    )

    # ── Phase 3: reassemble ─────────────────────────────────
    translated_parts: List[str] = []
    last_end = 0

    for sec_idx, (heading, stype, _level, _paras, content) in enumerate(sections):
        pos = original.find(content, last_end)
        if pos < 0:
            pos = original.find(heading, last_end)
            if pos < 0:
                continue

        translated_parts.append(original[last_end:pos])

        hl, is_translatable, _ = section_meta[sec_idx]

        if not is_translatable:
            translated_parts.append(content)
        else:
            # Reassemble from batch results in order
            batch_results = results.get(sec_idx, {})
            translated_paras = [
                batch_results[i]
                for i in sorted(batch_results.keys())
            ]
            translated_body = "\n\n".join(translated_paras)
            if hl:
                translated_parts.append(hl + "\n\n" + translated_body)
            else:
                translated_parts.append(translated_body)

        last_end = pos + len(content)

    translated_parts.append(original[last_end:])
    return "".join(translated_parts)


# ── Test ──────────────────────────────────────────────────────

def test_batch_split():
    """Verify batch splitting logic."""
    print("=" * 60)
    print("TEST: Batch splitting (>1500 words)")
    print("=" * 60)

    paras = []
    for i in range(1, 21):
        para = (
            f"Paragraph {i}. This is a synthetic paragraph designed to test the "
            f"batch splitting logic of the translation pipeline. The system should "
            f"never split a paragraph in the middle; it should always break at a "
            f"paragraph boundary when the cumulative word count exceeds the maximum "
            f"allowed words per batch, which has been configured to fifteen hundred. "
            f"We need enough text to trigger the split, so each paragraph contains "
            f"approximately one hundred and twenty English words to ensure that the "
            f"total word count across all paragraphs comfortably exceeds the batch "
            f"threshold. The translation engine will process each batch sequentially "
            f"and call the DeepSeek API with the appropriate prompt template. "
        )
        paras.append(para)

    total_words = sum(_count_words(p) for p in paras)
    print(f"Total paragraphs: {len(paras)}")
    print(f"Total words: {total_words}")

    batches = _split_into_batches(paras, MAX_WORDS_PER_BATCH)
    print(f"Batches: {len(batches)}")
    for i, batch in enumerate(batches, 1):
        bw = sum(_count_words(p) for p in batch)
        print(f"  Batch {i}: {len(batch)} paragraphs, {bw} words")
    print()


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--test":
        test_batch_split()
        return

    if len(sys.argv) < 2:
        print("Usage: python step3_translate.py <parsed_md_file>")
        print("       python step3_translate.py --test")
        sys.exit(1)

    api_key = os.environ.get("DEEPSEEK_API_KEY", DEEPSEEK_API_KEY)
    if not api_key:
        print("Error: DEEPSEEK_API_KEY not set.")
        sys.exit(1)

    md_path = sys.argv[1]
    if not Path(md_path).is_file():
        print(f"Error: File not found: {md_path}")
        sys.exit(1)

    print(f"Translating: {md_path}")
    result = translate_markdown(md_path, api_key)

    output_path = Path(md_path).parent / f"{Path(md_path).stem}_translated.md"
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(result)

    print(f"Done -> {output_path}")


if __name__ == "__main__":
    main()
