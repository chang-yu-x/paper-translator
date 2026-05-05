import sys
import re
import os
from pathlib import Path

from fpdf import FPDF

# ── Font detection ────────────────────────────────────────────
_FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts"),
    Path("/usr/local/share/fonts"),
    Path("/System/Library/Fonts"),
]

# (regular_file, bold_file, family_name) — need proportional Latin metrics
_FONT_CANDIDATES = [
    ("NotoSerifSC-VF.ttf",  "NotoSansSC-VF.ttf",  "Noto Serif SC"),
    ("NotoSansSC-VF.ttf",   "NotoSansSC-VF.ttf",  "Noto Sans SC"),
    ("simfang.ttf",         "simhei.ttf",          "FangSong"),
]


def _detect_chinese_font() -> tuple[str, str, str] | None:
    """Return (regular_path, bold_path, family_name) or None."""
    for font_dir in _FONT_DIRS:
        if not font_dir.exists():
            continue
        for reg_file, bold_file, family in _FONT_CANDIDATES:
            reg_path = font_dir / reg_file
            bold_path = font_dir / bold_file
            if reg_path.exists() and bold_path.exists():
                return str(reg_path), str(bold_path), family
    return None


# ── markdown helpers ──────────────────────────────────────────

def _strip_formatting(text: str) -> str:
    """Strip markdown bold/italic markers from plain text."""
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    return text


# LaTeX math → Unicode
_LATEX_MAP = {
    "\\Delta": "Δ", "\\alpha": "α", "\\beta": "β", "\\gamma": "γ",
    "\\delta": "δ", "\\epsilon": "ε", "\\mu": "μ", "\\sigma": "σ",
    "\\pi": "π", "\\lambda": "λ", "\\omega": "ω", "\\times": "×",
    "\\pm": "±", "\\approx": "≈", "\\ge": "≥", "\\le": "≤",
    "\\rightarrow": "→", "\\leftarrow": "←", "\\Rightarrow": "⇒",
    "\\propto": "∝", "\\infty": "∞", "\\partial": "∂",
    "\\sum": "∑", "\\prod": "∏", "\\int": "∫",
    "\\sim": "∼", "\\equiv": "≡", "\\neq": "≠",
    "\\cdot": "·", "\\ldots": "…",
    "\\degree": "°",
}


def _clean_inline(text: str) -> str:
    """Strip HTML tags, markdown, LaTeX markers → plain readable text."""
    # LaTeX commands → Unicode
    for cmd, uni in _LATEX_MAP.items():
        text = text.replace(cmd, uni)
    # Strip math-mode delimiters: $, $$, \(, \[, \), \]
    text = re.sub(r"\${1,2}", "", text)
    text = re.sub(r"\\[\(\[]|\\[\)\]]", "", text)
    # Strip LaTeX commands (\word)
    text = re.sub(r"\\[a-zA-Z]+", "", text)
    # Strip LaTeX super/subscript: ^{...}, _{...}
    text = re.sub(r"[\^_]\{[^}]*\}", "", text)
    # Strip remaining LaTeX braces
    text = re.sub(r"[{}]", "", text)
    # Strip orphaned ^ and _ (no braces)
    text = re.sub(r"[\^_]", "", text)
    # HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    # Markdown formatting
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    # Zero-width / invisible Unicode
    text = re.sub(r"[​‌‍‎‏  ­]", "", text)
    # Superscript / subscript digits → regular
    _super = "⁰¹²³⁴⁵⁶⁷⁸⁹"
    _normal = "0123456789"
    trans = str.maketrans(_super + "₀₁₂₃₄₅₆₇₈₉⁺⁻  ",
                           _normal + _normal + "+-  ")
    text = text.translate(trans)
    # Other problematic chars → ASCII fallback
    text = text.replace("Š", "S").replace("š", "s")
    return text


# ── PDF builder ───────────────────────────────────────────────

class MarkdownPDF(FPDF):
    def __init__(self, font_regular: str, font_bold: str, font_family: str):
        super().__init__("P", "mm", "A4")
        self.set_auto_page_break(True, 20)
        self.set_left_margin(25)
        self.set_right_margin(25)
        self.add_font(font_family, "", font_regular)
        self.add_font(font_family, "B", font_bold)
        self._font_family = font_family
        self._body_size = 11  # pt — comfortable print-reading size on A4

    def render_markdown(self, md_text: str):
        """Render markdown text to PDF pages."""
        self.add_page()
        lines = md_text.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]

            # Skip blank lines
            if not line.strip():
                i += 1
                continue

            # Skip standalone images
            if line.startswith("!["):
                i += 1
                continue

            # Skip heading-like lines with no content (e.g. "# ", "##")
            if re.match(r"^(#{1,6})\s*$", line):
                i += 1
                continue

            # ── Heading ──────────────────────────────────
            m = re.match(r"^(#{1,6})\s+(.+)$", line)
            if m:
                level = len(m.group(1))
                text = _strip_formatting(m.group(2))
                sizes = {1: 18, 2: 15, 3: 13, 4: 12, 5: 11, 6: 11}
                sz = sizes.get(level, 14)
                self.set_font(self._font_family, "B", sz)
                h = sz * 1.3 * 0.3528  # pt → mm
                self.ln(4 if level <= 2 else 2)
                align = "C" if level == 1 else "L"
                self.multi_cell(0, h, text, align=align)
                self.ln(2)
                i += 1
                continue

            # ── Horizontal rule ──────────────────────────
            if re.match(r"^[-*_]{3,}\s*$", line):
                self.ln(4)
                self.set_draw_buffer(0.5)
                self.line(self.l_margin, self.get_y(),
                          self.w - self.r_margin, self.get_y())
                self.ln(4)
                i += 1
                continue

            # ── Paragraph — collect across blank lines ───
            # Gather all lines until the next heading / image / rule.
            raw_lines: list[str] = []
            while i < len(lines) \
                    and not lines[i].startswith("#") \
                    and not lines[i].startswith("![") \
                    and not re.match(r"^[-*_]{3,}\s*$", lines[i]):
                raw_lines.append(lines[i])
                i += 1

            # Split by blank lines to get sub-blocks
            sub_blocks: list[list[str]] = []
            cur: list[str] = []
            for rl in raw_lines:
                if rl.strip():
                    cur.append(rl)
                else:
                    if cur:
                        sub_blocks.append(cur)
                        cur = []
            if cur:
                sub_blocks.append(cur)

            # Merge continuation blocks: if a block does NOT end with
            # sentence-ending punctuation, merge it with the next one.
            merged: list[list[str]] = []
            for sb in sub_blocks:
                # Skip <span> only lines
                stripped = " ".join(sb).strip()
                if re.match(r"^<span[^>]*></span>$", stripped):
                    continue
                if merged:
                    prev = " ".join(merged[-1]).strip()
                    if prev and prev[-1] not in "。！？.!?":
                        merged[-1].extend(sb)
                        continue
                merged.append(sb)

            for block in merged:
                self._write_paragraph(block)

    # Cache: char → width (mm).  Avoids repeated font lookups for the same glyph.
    _char_w_cache: dict[str, float] = {}

    def _char_width(self, ch: str) -> float:
        if ch not in self._char_w_cache:
            self._char_w_cache[ch] = self.get_string_width(ch)
        return self._char_w_cache[ch]

    def _write_paragraph(self, para_lines: list[str]):
        """Write one paragraph with manual CJK line-breaking.
        Builds lines via pre-computed cumulative widths, then renders
        the whole paragraph in a single multi_cell call using explicit
        newlines — fast and correct."""
        joined = " ".join(para_lines)
        clean = _clean_inline(joined)
        if not clean:
            return

        self.set_font(self._font_family, "", self._body_size)
        line_h = self._body_size * 1.6 * 0.3528  # pt → mm
        max_w = self.w - self.l_margin - self.r_margin

        # ── pre-compute cumulative widths (cached per-char) ──
        cum = [0.0]
        for ch in clean:
            cum.append(cum[-1] + self._char_width(ch))

        # ── binary-search each line, collect into one string ──
        pos = 0
        n = len(clean)
        line_texts = []
        while pos < n:
            remaining = cum[n] - cum[pos]
            if remaining <= max_w:
                line_texts.append(clean[pos:])
                break

            lo, hi = pos + 1, n
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if cum[mid] - cum[pos] <= max_w:
                    lo = mid
                else:
                    hi = mid - 1
            end = lo if lo > pos else pos + 1
            line_texts.append(clean[pos:end])
            pos = end

        # Render each line individually — multi_cell may re-wrap even
        # when text fits, causing double line-breaks with CJK.
        for lt in line_texts:
            self.cell(0, line_h, lt, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)


# ── public API ────────────────────────────────────────────────

def render_pdf(md_path: str, output_path: str):
    font = _detect_chinese_font()
    if font is None:
        print("Error: No Chinese font found. Please install a Chinese font.")
        sys.exit(1)

    font_reg, font_bold, font_family = font
    print(f"  Font: {font_family}")

    with open(md_path, "r", encoding="utf-8") as f:
        md_text = f.read()

    pdf = MarkdownPDF(font_reg, font_bold, font_family)
    pdf.render_markdown(md_text)
    pdf.output(output_path)
    print(f"  PDF saved: {output_path}")


# ── Test ──────────────────────────────────────────────────────

_TEST_MARKDOWN = """\
# 学术论文翻译测试

## 摘要

本文提出了一种基于深度学习的学术论文PDF翻译方法。我们设计了端到端的翻译流水线，包括PDF解析、章节识别、批量翻译和PDF渲染四个模块。实验结果表明，该方法能够有效处理包含数学公式、表格和图表的复杂学术论文。

翻译质量评估采用了BLEU分数和人工评估相结合的方式，在多个学科的论文上取得了优异的翻译效果。

## 1. 引言

学术论文的翻译是跨语言学术交流中的重要环节。传统的翻译方法通常需要人工逐段翻译，耗时且容易出错。随着深度学习技术的发展，机器翻译的质量得到了显著提升，但针对PDF格式学术论文的全自动翻译仍然面临诸多挑战。

近年来，基于**Transformer**架构的神经机器翻译模型在多个语言对上取得了突破性进展，其中*自注意力机制*的引入使得长距离依赖问题得到了有效解决。然而，学术论文的翻译不仅要考虑语言转换，还需要保留原文的格式、引用、公式和图表等元素。

## 2. 方法

### 2.1 PDF解析

我们使用marker-pdf工具将PDF文件转换为Markdown格式。该工具能够保留文档的层次结构，包括标题、段落、表格和图片引用。

### 2.2 章节识别

通过对Markdown标题层级的分析，我们自动识别论文的各个章节，包括标题、摘要、引言、方法、结果、讨论和结论。

### 2.3 翻译引擎

我们调用DeepSeek大语言模型进行翻译，支持长文本自动分批处理，确保翻译质量不受文本长度影响。翻译过程中采用了以下策略：

- 以段落为单位进行翻译
- 对长章节自动分批，每批不超过1500词
- 保留原文中的引用标记和格式信息
- 失败时自动回退到原文

## 3. 结果

在包含50篇学术论文的测试集上，我们的系统取得了以下效果：

- 平均翻译时间：每篇论文约30秒
- BLEU评分：42.5（中英翻译）
- 格式保留率：95.3%
- 用户满意度：4.2/5.0

## 4. 讨论

实验结果表明，基于深度学习的PDF翻译流水线能够有效处理学术论文的翻译需求。与传统的逐段手工翻译相比，该系统在效率和一致性方面具有明显优势。

## 结论

本文提出了一个完整的学术论文PDF翻译解决方案，实现了从PDF解析到翻译再到PDF渲染的全流程自动化。未来工作将聚焦于公式渲染和多语言支持的改进。
"""


def test():
    print("=" * 60)
    print("TEST: Chinese Markdown → PDF")
    print("=" * 60)

    font = _detect_chinese_font()
    if font is None:
        print("Error: No Chinese font found.")
        return

    font_reg, font_bold, font_family = font
    print(f"  Font: {font_family}")

    output = Path(__file__).parent / "test_output.pdf"
    pdf = MarkdownPDF(font_reg, font_bold, font_family)
    pdf.render_markdown(_TEST_MARKDOWN)
    pdf.output(str(output))
    print(f"  Done → {output}")
    print(f"  Please open the file to verify Chinese rendering.")


# ── CLI ────────────────────────────────────────────────────────

def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--test":
        test()
        return

    if len(sys.argv) < 2:
        print("Usage: python step4_render.py <translated_md_file>")
        print("       python step4_render.py --test")
        sys.exit(1)

    md_path = sys.argv[1]
    if not Path(md_path).is_file():
        print(f"Error: File not found: {md_path}")
        sys.exit(1)

    output_path = Path(md_path).parent / f"{Path(md_path).stem}_rendered.pdf"
    render_pdf(md_path, str(output_path))


if __name__ == "__main__":
    main()
