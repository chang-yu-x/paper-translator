import sys
import os
import subprocess
import time
from pathlib import Path

os.environ["GRPC_VERBOSITY"] = "ERROR"
os.environ["GLOG_minloglevel"] = "2"
os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
os.environ["MODEL_CACHE_DIR"] = str(Path(__file__).parent / ".model_cache" / "models")


def _ensure_cuda_torch():
    try:
        from importlib.metadata import version
        v = version("torch")
    except Exception:
        return

    if "+cpu" not in v:
        return

    print(f"PyTorch {v} is CPU-only, installing CUDA version...")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "torch",
         "--index-url", "https://download.pytorch.org/whl/cu126"],
        check=True,
    )
    print("Done. Restarting with CUDA PyTorch...")
    os.execv(sys.executable, [sys.executable] + sys.argv)


_ensure_cuda_torch()

from marker.models import create_model_dict
from marker.config.parser import ConfigParser
from marker.output import text_from_rendered


def parse_pdf(pdf_path: str) -> str:
    models = create_model_dict()

    config_parser = ConfigParser({
        "output_dir": str(Path(pdf_path).parent),
        "output_format": "markdown",
    })

    converter_cls = config_parser.get_converter_cls()
    converter = converter_cls(
        config=config_parser.generate_config_dict(),
        artifact_dict=models,
        processor_list=config_parser.get_processors(),
        renderer=config_parser.get_renderer(),
        llm_service=config_parser.get_llm_service(),
    )

    rendered = converter(pdf_path)
    text, _ext, _images = text_from_rendered(rendered)
    return text


def main():
    if len(sys.argv) < 2:
        print("Usage: python step1_parse.py <pdf_file>")
        sys.exit(1)

    pdf_path = sys.argv[1]
    if not os.path.isfile(pdf_path):
        print(f"Error: File not found: {pdf_path}")
        sys.exit(1)

    print(f"Parsing: {pdf_path}")
    start = time.time()

    markdown_text = parse_pdf(pdf_path)

    output_path = Path(pdf_path).parent / f"{Path(pdf_path).stem}_parsed.md"

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(markdown_text)

    print(f"Done in {time.time() - start:.1f}s -> {output_path}")


if __name__ == "__main__":
    main()
