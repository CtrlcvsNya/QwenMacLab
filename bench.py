#!/usr/bin/env python3
"""Fixed-prompt speed check for the local Splash-M1 server.

Measures what the post reports: decode tok/s, prompt (prefill) tok/s and
time to first token. Each case runs several times with the same prompt,
temperature 0 and reasoning off, so runs are comparable with each other and
with the numbers in github.com/iamcheyan/ollama.

Usage:
    python3 bench.py                  # short prose + code, 3 runs each
    python3 bench.py --runs 5
    python3 bench.py --long 16000     # add a ~16K-token retrieval check
Only talks to 127.0.0.1. Standard library only.
"""
import argparse
import json
import statistics
import time
import urllib.request

CASES = {
    # Same intent as the 55-token prompt in the author's MLX 4/6-bit comparison.
    "prose": "请用中文解释量化位宽对大模型质量、内存占用和生成速度的影响，控制在 150 字左右。",
    "code": "Write a Python function is_prime(n) with a docstring and three example calls. Code only.",
}


def post(base, path, body, timeout=3600):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    return urllib.request.urlopen(req, timeout=timeout)


def model_id(base):
    with urllib.request.urlopen(base + "/v1/models", timeout=10) as r:
        return json.load(r)["data"][0]["id"]


def run_once(base, model, prompt, max_tokens):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "none",
    }
    start = time.perf_counter()
    first = last = None
    pieces, usage, chunks = [], None, 0
    with post(base, "/v1/chat/completions", body) as resp:
        for raw in resp:
            line = raw.decode().strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            event = json.loads(data)
            if event.get("usage"):
                usage = event["usage"]
            for choice in event.get("choices") or []:
                text = (choice.get("delta") or {}).get("content")
                if text:
                    now = time.perf_counter()
                    first = first or now
                    last = now
                    chunks += 1
                    pieces.append(text)
    end = time.perf_counter()
    usage = usage or {}
    out_tokens = usage.get("completion_tokens") or chunks
    in_tokens = usage.get("prompt_tokens")
    ttft = (first - start) if first else None
    decode = (out_tokens - 1) / (last - first) if first and last and last > first else None
    return {
        "prompt_tokens": in_tokens,
        "completion_tokens": out_tokens,
        "ttft_s": round(ttft, 3) if ttft else None,
        "prefill_tps": round(in_tokens / ttft, 1) if in_tokens and ttft else None,
        "decode_tps": round(decode, 2) if decode else None,
        "wall_s": round(end - start, 3),
        "usage_extra": {k: v for k, v in usage.items()
                        if k not in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "text": "".join(pieces),
    }


def long_prompt(target_tokens):
    # Varied log lines with one code in the middle (the author's realistic test).
    lines, n = [], max(50, target_tokens // 30)
    secret, mid = f"BIRCH-{target_tokens}-K9Q2", n // 2
    states = ("ok", "retry", "queued", "complete", "warning")
    for i in range(n):
        row = (f"日志 {i:06d} | 时间 {(i * 7) % 86400:05d}s | 节点 node-{i % 31:02d} | "
               f"状态 {states[i % 5]} | 延迟 {(i * 37) % 1300}ms | 条目 {(i * 53) % 100000}。")
        if i == mid:
            row += f" 人工校验码 {secret}。"
        lines.append(row)
    lines.append(f"问题：日志 {mid:06d} 中的人工校验码是什么？只输出校验码，不要解释。")
    return "\n".join(lines), secret


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--long", type=int, default=0, help="approx tokens for a retrieval check (0 = skip)")
    ap.add_argument("--show-text", action="store_true")
    a = ap.parse_args()

    model = model_id(a.base)
    print(f"model: {model}  server: {a.base}")
    for name, prompt in CASES.items():
        rates = []
        for i in range(1, a.runs + 1):
            r = run_once(a.base, model, prompt, a.max_tokens)
            rates.append(r["decode_tps"] or 0)
            print(f"{name:5s} run {i}: in={r['prompt_tokens']} out={r['completion_tokens']} "
                  f"ttft={r['ttft_s']}s decode={r['decode_tps']} tok/s wall={r['wall_s']}s "
                  f"{json.dumps(r['usage_extra'], ensure_ascii=False) if r['usage_extra'] else ''}")
            if a.show_text:
                print("   >", r["text"][:300].replace("\n", " "))
        print(f"{name:5s} mean decode {statistics.mean(rates):.2f} tok/s, median {statistics.median(rates):.2f}\n")

    if a.long:
        prompt, secret = long_prompt(a.long)
        r = run_once(a.base, model, prompt, 32)
        ok = secret in r["text"]
        print(f"long  in={r['prompt_tokens']} ttft={r['ttft_s']}s prefill={r['prefill_tps']} tok/s "
              f"decode={r['decode_tps']} found={'YES' if ok else 'NO'} answer={r['text'].strip()[:80]!r}")


if __name__ == "__main__":
    main()
