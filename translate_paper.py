"""
translate_paper.py — 学术论文 PDF 全自动翻译流水线

用法:
    python translate_paper.py 论文.pdf
    python translate_paper.py 论文.pdf --debug    (保留中间文件)

流程:  PDF 解析 → 章节切分 → DeepSeek 翻译 → PDF 渲染
输出:  论文_中文.pdf
"""

import sys
import os
import time
from pathlib import Path

# Suppress noisy library logs
os.environ["GRPC_VERBOSITY"] = "ERROR"
os.environ["GLOG_minloglevel"] = "2"
os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"

# ── Pipeline step functions ──────────────────────────────────

def _step_parse(pdf_path: str) -> str:
    """Step 1: PDF → Markdown."""
    from step1_parse import parse_pdf
    return parse_pdf(pdf_path)


def _step_split_info(md_text: str):
    """Step 2: print section summary."""
    from step2_split import split_sections, _compute_display_level

    sections = split_sections(md_text)
    display_levels = _compute_display_level(sections)

    TYPE_LABELS = {
        "frontmatter": "[FRONTMATTER]",
        "title":       "[TITLE]",
        "abstract":    "[ABSTRACT]",
        "chapter":     "[CHAPTER]",
        "references":  "[REFERENCES — discarded]",
    }

    print(f"\n  {'─'*60}")
    print(f"  Sections identified: {len(sections)}")
    print(f"  {'─'*60}\n")

    for (heading, stype, _raw, paras, _content), dl in zip(sections, display_levels):
        label = TYPE_LABELS.get(stype, f"[{stype}]")
        indent = "  " * max(0, dl - 1) if dl > 0 else ""
        display = heading[:65] + "..." if len(heading) > 65 else heading
        print(f"  {indent}{label:<28s} {display:<45s} {paras:>4d}p")

    counts = {}
    for _, t, _, _, _ in sections:
        counts[t] = counts.get(t, 0) + 1
    top_c = sum(1 for (_, t, _, _, _), dl in zip(sections, display_levels)
                if t == "chapter" and dl == 1)
    sub_c = sum(1 for (_, t, _, _, _), dl in zip(sections, display_levels)
                if t == "chapter" and dl >= 2)
    total_p = sum(p for _, t, _, p, _ in sections if t != "references")

    print(f"\n  Title: {counts.get('title',0)}  Abstract: {counts.get('abstract',0)}  "
          f"Chapters: {counts.get('chapter',0)} ({top_c}+{sub_c})  "
          f"Refs: {counts.get('references',0)} → {total_p} paragraphs to translate\n")
    return sections


def _step_translate(md_path: str) -> str:
    """Step 3: translate markdown file → translated markdown text."""
    from step3_translate import DEEPSEEK_API_KEY, translate_markdown
    return translate_markdown(md_path, DEEPSEEK_API_KEY)


def _step_render(md_path: str, output_pdf: str):
    """Step 4: rendered markdown → PDF."""
    from step4_render import render_pdf
    render_pdf(md_path, output_pdf)


# ── Main pipeline ─────────────────────────────────────────────

def main():
    debug = "--debug" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--debug"]

    if len(args) < 1:
        print("Usage: python translate_paper.py <论文.pdf> [--debug]")
        sys.exit(1)

    pdf_path = args[0]
    if not Path(pdf_path).is_file():
        print(f"Error: file not found: {pdf_path}")
        sys.exit(1)

    base_dir = Path(pdf_path).parent
    base_name = Path(pdf_path).stem

    total_start = time.time()

    # ── Step 1: Parse ─────────────────────────────────────
    print("=" * 60)
    print("[1/4] Parsing PDF with marker-pdf ...")
    t0 = time.time()
    md_text = _step_parse(pdf_path)
    print(f"      Done in {time.time() - t0:.0f}s  ({len(md_text)} chars)")

    parsed_path = base_dir / f"{base_name}_parsed.md"
    with open(parsed_path, "w", encoding="utf-8") as f:
        f.write(md_text)

    # ── Step 2: Split ─────────────────────────────────────
    print("\n[2/4] Identifying sections ...")
    _step_split_info(md_text)

    # ── Step 3: Translate ──────────────────────────────────
    print("[3/4] Translating with DeepSeek ...")
    t0 = time.time()
    translated_text = _step_translate(str(parsed_path))
    print(f"      Done in {time.time() - t0:.0f}s")

    translated_path = base_dir / f"{base_name}_translated.md"
    with open(translated_path, "w", encoding="utf-8") as f:
        f.write(translated_text)

    # ── Step 4: Render PDF ─────────────────────────────────
    print("\n[4/4] Rendering PDF ...")
    t0 = time.time()
    output_pdf = base_dir / f"{base_name}_中文.pdf"
    _step_render(str(translated_path), str(output_pdf))
    print(f"      Done in {time.time() - t0:.0f}s")

    # ── Cleanup ────────────────────────────────────────────
    if not debug:
        parsed_path.unlink(missing_ok=True)
        translated_path.unlink(missing_ok=True)
    else:
        print(f"\n  [debug] Parsed markdown: {parsed_path}")
        print(f"  [debug] Translated markdown: {translated_path}")

    print(f"\n{'='*60}")
    print(f"  Done → {output_pdf}")
    print(f"  Total time: {time.time() - total_start:.0f}s")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
