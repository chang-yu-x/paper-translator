# 学术论文 PDF 全自动翻译流水线

一键将英文学术论文 PDF 翻译为排版完整的中文 PDF。

## 流程

```
PDF → [Step1: 5模型视觉解析] → Markdown → [Step2: 章节语义切分]
     → [Step3: LLM 并行翻译] → [Step4: CJK PDF 渲染] → 中文PDF
```

## 快速开始

```bash
# 1. 安装依赖
pip install marker-pdf openai fpdf

# 2. 设置 API Key
set DEEPSEEK_API_KEY=你的key

# 3. 运行
python translate_paper.py 论文.pdf
```

输出：`论文_中文.pdf`

## 环境要求

- Python 3.10+
- NVIDIA GPU + CUDA（CPU 也可运行但速度很慢）
- DeepSeek API Key

## 分步使用

```bash
python step1_parse.py 论文.pdf          # PDF → Markdown
python step2_split.py 论文_parsed.md     # 章节结构分析
python step3_translate.py 论文_parsed.md # 翻译（消耗API tokens）
python step4_render.py 论文_translated.md # 渲染为PDF
```

## 项目结构

| 文件 | 功能 |
|------|------|
| `translate_paper.py` | 一键入口，串联全部流程 |
| `step1_parse.py` | PDF 解析（5个AI模型协同） |
| `step2_split.py` | 学术章节语义切分 |
| `step3_translate.py` | LLM 并行翻译引擎 |
| `step4_render.py` | CJK PDF 渲染（自研引擎） |
