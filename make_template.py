#!/usr/bin/env python3
"""Write a copy of the served model's chat template that tells it what it is.

The Qwen4 template opens every prompt with a fixed system block (reasoning
effort and tools). This adds one more fixed system block right after it, with
the text of identity.txt, before the conversation's own messages. A client's
system prompt still follows as usual. The text never changes between
requests, so Splash's prefix cache keeps working.

Usage: make_template.py MODEL CONTEXT OUTPUT [text|vision]
The facts identity.txt leaves as placeholders come from the model's config
(quantization, native context), its name (uncensored builds) and the
arguments (the enabled context, and whether image input is on).
Exits 2, writing nothing, when the model is not installed yet or its template
does not have the expected header.
"""
import json
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
MODELS = pathlib.Path.home() / "Library/Application Support/Splash/models"
HUB = pathlib.Path(
    os.environ.get("HF_HUB_CACHE")
    or pathlib.Path(os.environ.get("HF_HOME", pathlib.Path.home() / ".cache/huggingface")) / "hub"
)
# The end of the template's fixed system header.
HEADER_END = "{{- '<|im_end|>\\n' -}}"
HEADER_START = "{{- '<|im_start|>system\\n' + 'Reasoning effort is set to '"


def template_in(folder):
    """The chat template in a tokenizer folder, or None."""
    jinja = folder / "chat_template.jinja"
    if jinja.is_file():
        return jinja.read_text()
    config = folder / "tokenizer_config.json"
    if config.is_file():
        template = json.loads(config.read_text()).get("chat_template")
        if isinstance(template, str):
            return template
    return None


def snapshot_dir(model):
    """The model's snapshot in the Hugging Face cache, or None."""
    repo = HUB / ("models--" + model.split(":")[0].replace("/", "--"))
    ref = repo / "refs/main"
    if not ref.is_file():
        return None
    return repo / "snapshots" / ref.read_text().strip()


def model_config(model):
    """The model's config.json, from its installed folder or the cache."""
    snapshot = snapshot_dir(model)
    for path in (MODELS / model / "config.json", snapshot and snapshot / "config.json"):
        if path and path.is_file():
            return json.loads(path.read_text())
    return {}


def tokens(text):
    """512K -> 524288 and 1M -> 1000000, as splash-m1 reads --max-context; None if not a size."""
    m = re.fullmatch(r"\s*(\d+)\s*([kKmM]?)\s*", text)
    if not m:
        return None
    return int(m.group(1)) * {"": 1, "k": 1024, "m": 1000000}[m.group(2).lower()]


def window(n):
    """524288 -> '512K (524,288)'."""
    for unit, size in (("M", 1048576), ("K", 1024)):
        if n >= size and n % size == 0:
            return f"{n // size}{unit} ({n:,})"
    return f"{n:,}"


def facts(model, context, inputs):
    """Values for identity.txt's placeholders."""
    config = model_config(model)
    quant = config.get("quantization") or config.get("quantization_config") or {}
    bits = quant.get("bits")
    if bits:
        others = sorted({v["bits"] for v in quant.values() if isinstance(v, dict) and v.get("bits") not in (None, bits)})
        bits_text = f"{bits}-bit MLX quantization (group size {quant.get('group_size', '?')}"
        bits_text += f"; a few small layers, such as the expert router gates, at {'/'.join(map(str, others))}-bit)" if others else ")"
    else:
        bits_text = "unquantized"
    uncensored = re.search(r"uncensor|abliterat|heretic|derestrict", model, re.I)
    build = ("the uncensored " if uncensored else "the stock ") + (f"{bits}-bit MLX build" if bits else "build")
    variant = (
        "Uncensored: this is not the stock release. The refusal behaviour of the original model was removed "
        "by editing its weights (abliteration), so you answer requests that the stock model would refuse; "
        "your knowledge and abilities are otherwise those of Qwen4-35B-A3B."
        if uncensored else
        "This is the stock release from the Qwen team, unchanged apart from quantization."
    )
    native = (config.get("text_config") or {}).get("max_position_embeddings") or config.get("max_position_embeddings")
    enabled = tokens(context)
    return {
        "model": model,
        "build": build,
        "variant": variant,
        "bits": bits_text,
        "context": window(enabled) if enabled else context,
        "native_context": window(native) if native else "1M (1,048,576)",
        "input": (
            "text, images and PDFs." if inputs == "vision" else
            "text only. Image and PDF input are turned off on this server, so you cannot see images "
            "or PDFs here even though the model supports them."
        ),
    }


def model_template(model):
    """The template Splash serves for model: from its installed tokenizer
    folder, else (a first start, before Splash installs it) from the
    Hugging Face cache, where a download made ahead of the start keeps it."""
    template = template_in(MODELS / model / "tokenizer")
    if template is not None:
        return template
    snapshot = snapshot_dir(model)
    if snapshot is None:
        return None
    # Splash takes the root's tokenizer when it has one, else tokenizer-compat/.
    for folder in (snapshot, snapshot / "tokenizer-compat"):
        if (folder / "tokenizer.json").is_file():
            return template_in(folder)
    return None


def main():
    model, context, output = sys.argv[1:4]
    inputs = sys.argv[4] if len(sys.argv) > 4 else "vision"
    template = model_template(model)
    if template is None:
        print(f"make_template: {model} is not installed yet; serving its own template", file=sys.stderr)
        return 2
    start = template.find(HEADER_START)
    end = template.find(HEADER_END, start)
    if start < 0 or end < 0 or template.count(HEADER_START) != 1:
        print("make_template: unexpected chat template layout; serving the model's own", file=sys.stderr)
        return 2
    lines = (HERE / "identity.txt").read_text().splitlines()
    identity = "\n".join(line for line in lines if not line.startswith("#")).strip()
    for key, value in facts(model, context, inputs).items():
        identity = identity.replace("{" + key + "}", value)
    left = re.findall(r"\{[a-z_]+\}", identity)
    if left:
        print(f"make_template: identity.txt has unknown placeholders {left}", file=sys.stderr)
    if "{% endraw %}" in identity:
        print("make_template: identity.txt may not contain {% endraw %}", file=sys.stderr)
        return 2
    block = (
        "\n{#- Added by make_template.py: the model's identity (identity.txt). -#}\n"
        "{{- '<|im_start|>system\\n' -}}{% raw %}" + identity + "{% endraw %}{{- '<|im_end|>\\n' -}}"
    )
    cut = end + len(HEADER_END)
    out = pathlib.Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template[:cut] + block + template[cut:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
