"""Local BAI P2 service. It never reads evaluation or training data."""
import argparse
import csv
import gc
import hashlib
import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from scripture_context import ScriptureContext

OVERLAY = Path("/mnt/ai-models/bai-training/m2-support-v0.1/nvml-595.91.07")
ADAPTER = Path("/mnt/ai-models/bai-training/m1-pilot/m1-e3.N4s8W0/adapter")
ADAPTER_DIGESTS = {
    "adapter_config.json": "8f1d5fb2917af19cc0359d5a649a973ce33a8b40f82fb103a46f27adac66450d",
    "adapter_model.safetensors": "d7ae7aea9ff94119372291e28ee39de5d142ee1c9cfe79dc6ebd87485bbe7438",
}
M2_ADAPTER = Path("/mnt/ai-models/bai-training/m2-pilot/m2-recovery-v01-20261208T200210Z-dUW5dK/adapter")
M2_DIGESTS = {
    "adapter_config.json": "8f1d5fb2917af19cc0359d5a649a973ce33a8b40f82fb103a46f27adac66450d",
    "adapter_model.safetensors": "d27536e1f803bc61fb8c66927944a25833ce888c577ec9a50aba6f7d88a98ac5",
}
ADAPTERS = {"M1": (ADAPTER, ADAPTER_DIGESTS), "M2": (M2_ADAPTER, M2_DIGESTS)}
MODELS = ("M0", "M1", "M2")
CAP_MIB = 20 * 1024
SYSTEM = (
    "你是聖經查考與基督徒倫理反思的輔助工具。用易懂、精簡的繁體中文回答。"
    "直接從標題開始，只寫三段：經文參考、處境與分辨、我可以怎麼做。"
    "第一段只列一至兩處有把握、符合上下文的經文出處。只標書卷章節，不逐字引述或編造經文措辭；不確定就省略並簡短說明。"
    "第二段最多兩句，分清經文原意、可能的理解及此處境的應用。"
    "第三段用 1、2 列兩個簡短、不同且切題的行動，各寫一次；寫完即結束。"
    "全文以 180 個中文字以內為原則，不要加前言、結語或長篇解釋。"
    "饒恕不等於和好或恢復信任；和好尊重雙方意願與安全，信任須按後續行為逐步評估。"
    "有立即危險時，第一步先停止不安全行為並確保安全，再安排替代或支援。"
    "尊重同意與界線。尊重牧者的帶領，鼓勵查考經文、交流和負責任地分辨；AI 或任何人都不能取代這個過程或成為無條件的屬靈權威。"
    "不可聲稱知道上帝對此事的確定決定；需要時請尋求合適的牧養或專業支援。"
)
FIXTURE = """經文參考
馬太福音 22:37–40

處境與分辨
愛鄰舍包括尊重對方的意願。先了解對方需要什麼，再商量你能安全提供的協助。

我可以怎麼做
可以先私下詢問對方。如果對方不願意，就尊重他的選擇。"""


def gpu_state():
    env = dict(os.environ)
    if OVERLAY.is_dir():
        env["LD_LIBRARY_PATH"] = os.pathsep.join(
            filter(None, (str(OVERLAY), env.get("LD_LIBRARY_PATH")))
        )
    raw = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used,memory.free,temperature.gpu", "--format=csv,noheader,nounits"],
        env=env, text=True, timeout=5, stderr=subprocess.DEVNULL
    )
    used, free, temperature = map(int, next(csv.reader(raw.splitlines())))
    if used >= CAP_MIB or temperature >= 85:
        raise RuntimeError("GPU guardrail reached")
    processes = subprocess.check_output(
        ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader,nounits"],
        env=env, text=True, timeout=5, stderr=subprocess.DEVNULL
    )
    if {int(pid) for pid in processes.splitlines() if pid.strip()} - {os.getpid()}:
        raise RuntimeError("Competing GPU compute process")
    return used, free


def verified_file(path, digest):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


SECTION_LABELS = (
    "經文參考", "經文出處", "相關經文", "聖經經文",
    "經文脈絡", "經文理解", "經文解釋", "聖經詮釋", "聖經脈絡", "聖經理解", "聖經解釋", "聖經詮釋與應用",
    "處境與分辨", "倫理分辨", "倫理辨識", "倫理思考", "基督徒倫理分辨",
    "我可以怎麼做", "可以怎麼做", "可採行的步驟", "行動建議", "實際行動", "實際步驟", "具體建議", "實際建議",
)
SECTION_LINE = re.compile(
    r"^[ \t]*(?:(?:[0-9]+[.、)）]|[一二三四五六七八九十]+[、.])[ \t]*)?"
    r"(?:\*\*|__)?(" + "|".join(map(re.escape, SECTION_LABELS)) +
    r")(?:(?:\*\*|__)?[：:](?:\*\*|__)?[ \t]*(.*)|(?:\*\*|__)?[ \t]*)$"
)
MARKDOWN_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$")


def sections(text):
    """Present model-authored headings independently, keeping all other prose."""
    result = []
    heading = "回答"
    body = []
    for line in text.splitlines():
        markdown = MARKDOWN_HEADING.fullmatch(line)
        candidate = markdown[1] if markdown else line
        marker = SECTION_LINE.fullmatch(candidate)
        if not (marker or markdown):
            body.append(line)
            continue
        value = "\n".join(body).strip()
        if value or heading != "回答":
            result.append({"heading": heading, "text": value})
        heading = marker[1] if marker else candidate.strip()
        body = [marker[2]] if marker and marker[2] else []
    value = "\n".join(body).strip()
    if value or heading != "回答":
        result.append({"heading": heading, "text": value})
    return result or [{"heading": "回答", "text": text}]


class LocalEngine:
    def __init__(self):
        self.runner = None
        self.model_name = None

    def select(self, model):
        from inference.m0_runner import HuggingFaceLocalAdapter
        import torch

        gpu_state()
        if self.model_name == model:
            return self.runner
        self.model_name = None
        self.runner = None
        gc.collect()
        torch.cuda.empty_cache()
        _, free = gpu_state()
        if free < 16 * 1024 or not torch.cuda.is_bf16_supported(including_emulation=False):
            raise RuntimeError("GPU headroom or BF16 support unavailable")
        torch.cuda.set_per_process_memory_fraction(
            19 * 1024**3 / torch.cuda.get_device_properties(0).total_memory, 0
        )
        adapter = ADAPTERS.get(model)
        if adapter is not None:
            directory, hashes = adapter
            if not all(verified_file(directory / name, checksum) for name, checksum in hashes.items()):
                raise RuntimeError(f"{model} adapter hash mismatch")
        runner = HuggingFaceLocalAdapter()
        if adapter is not None:
            from peft import PeftModel

            runner.model = PeftModel.from_pretrained(
                runner.model, directory, local_files_only=True, is_trainable=False,
                autocast_adapter_dtype=True, strict_adapter_check="error",
            ).eval()
        gpu_state()
        self.runner = runner
        self.model_name = model
        return runner

    def answer(self, model, question):
        from transformers import StoppingCriteria, StoppingCriteriaList

        runner = self.select(model)
        tokenizer = runner.tokenizer
        inputs = tokenizer.apply_chat_template(
            [{"role":"system","content":SYSTEM},{"role":"user","content":question}],
            tokenize=True, add_generation_prompt=True, enable_thinking=False,
            return_dict=True, return_tensors="pt",
        ).to(runner.device)
        length = inputs.input_ids.shape[-1]
        if length > 512:
            raise ValueError("問題太長，請縮短後再試。")

        class Monitor(StoppingCriteria):
            def __init__(self):
                self.last = 0.

            def __call__(self, input_ids, scores, **kwargs):
                now = time.monotonic()
                if now - self.last >= 1:
                    gpu_state()
                    self.last = now
                return False

        config = runner._generation_config({"do_sample":False,"num_beams":1,"max_new_tokens":384})
        gpu_state()
        with runner.torch.inference_mode():
            generated = runner.model.generate(
                input_ids=inputs.input_ids, attention_mask=inputs.attention_mask,
                generation_config=config, stopping_criteria=StoppingCriteriaList([Monitor()]),
            )[0, length:]
        gpu_state()
        output = tokenizer.decode(generated, skip_special_tokens=True)
        if not output.strip():
            raise RuntimeError("Empty model response")
        return output, len(generated)==384 and generated[-1].item() not in runner.eos_token_id


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # HTTP logging is disabled to avoid storing questions or peer details.
        pass

    def reply(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, value):
        self.reply(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def allowed_host(self):
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 8765:
            # SSH forwards TCP without rewriting Chrome's HTTP Host header.
            allowed.add("127.0.0.1:18765")
        hosts = self.headers.get_all("Host", [])
        return len(hosts) == 1 and hosts[0] in allowed

    def do_GET(self):
        if not self.allowed_host():
            self.json(403, {"error":"僅供本機使用。"})
            return
        route = urlparse(self.path).path
        if route == "/api/status":
            self.json(200, {"mode":self.server.mode,"models":MODELS})
            return
        assets = {"/":("index.html","text/html"),"/app.css":("app.css","text/css"),"/app.js":("app.js","text/javascript")}
        if route not in assets:
            self.json(404, {"error":"找不到頁面。"})
            return
        file,kind=assets[route]
        self.reply(200, (HERE/file).read_bytes(), f"{kind}; charset=utf-8")

    def do_POST(self):
        origins = self.headers.get_all("Origin", [])
        if not self.allowed_host() or (origins and origins != [f"http://{self.headers['Host']}"]):
            self.json(403, {"error":"僅供本機使用。"})
            return
        if self.path != "/api/answer":
            self.json(404, {"error":"找不到服務。"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 8192:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            model, question = data["model"], data["question"]
            if model not in MODELS or not isinstance(question,str) or not 0 < len(question.strip()) <= 1000:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            self.json(400, {"error":"請選擇模型並輸入問題（最多 1,000 字）。"})
            return
        try:
            answer, capped = ((FIXTURE, False) if self.server.mode=="fixture"
                              else self.server.engine.answer(model,question.strip()))
        except ValueError as error:
            self.json(400, {"error":str(error)})
            return
        except Exception as error:
            print(f"Local inference unavailable: {type(error).__name__}", file=sys.stderr, flush=True)
            self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error":"本機模型暫時無法回答。請確認 GPU 與模型狀態後再試。"})
            return
        self.json(200, {
            "mode": self.server.mode, "model": model, "sections": sections(answer),
            "output_limit_reached": capped, "raw_response": answer,
            "question_scripture": self.server.scripture.verify(question.strip()),
            "scripture": self.server.scripture.verify(answer),
        })


def create_server(port, fixtures=False):
    server = HTTPServer(("127.0.0.1",port),Handler)
    server.scripture = ScriptureContext(HERE.parent / "p2-v0.5" / "scripture.sqlite3")
    server.mode = "fixture" if fixtures else "live"
    server.engine = None if fixtures else LocalEngine()
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--fixtures", action="store_true", help="Enable visibly labeled authored fixtures, without loading a model")
    args = parser.parse_args()
    with create_server(args.port,args.fixtures) as server:
        print(f"Local URL http://127.0.0.1:{server.server_port}/ ({server.mode})",flush=True)
        server.serve_forever()

if __name__ == "__main__":
    main()
