"""
llm.py - A language model on this computer, and nowhere else (V5.0)
===================================================================
A small client for Ollama's /api/chat (standard library only). The promise the
agents rest on is that client data does not leave this machine, so it is
enforced here rather than left to settings:

  * the address must be loopback (127.0.0.1, ::1 or localhost); http.client
    is used directly, so no proxy variable and no redirect can move a request
  * Ollama also offers *cloud* models under the same address, which send the
    prompt to its servers. /api/tags marks them (remote_host / remote_model);
    they are refused by name, by that mark, and again on every reply

Ollama drops the start of a prompt that is longer than the context window
without an error. `fits()` is the callers' guard, and a reply whose prompt
filled the window raises instead of being used.
"""
from __future__ import annotations

import http.client
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:9b-q4_K_M"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
NUM_CTX = 24_576           # tokens; about what a 9B model and 24 GB of memory hold with room
NUM_PREDICT = 4_096        # tokens kept free for the reply
SEED = 2026


class LLMError(RuntimeError):
    """The model answered, but not in a way that can be used."""


class LLMUnavailable(LLMError):
    """No local server, or the model is not installed."""


class NotLocal(LLMError):
    """The address or the model would send data off this computer."""


class Stopped(Exception):
    """The user stopped the run."""


@dataclass
class Reply:
    content: str = ""
    tool_calls: list[dict] = field(default_factory=list)      # {"name", "args"}
    raw_calls: list[dict] = field(default_factory=list)       # as sent, to replay in the history
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0


def is_cloud(m: dict) -> bool:
    name = str(m.get("name") or m.get("model") or "")
    return bool(m.get("remote_host") or m.get("remote_model")
                or re.search(r"[:\-]cloud$", name, re.I))


class LocalModel:
    def __init__(self, model: str = DEFAULT_MODEL, url: str = DEFAULT_URL,
                 num_ctx: int = NUM_CTX, think: bool = False, timeout: float = 600,
                 seed: int = SEED, temperature: float = 0.0):
        u = urlsplit(url)
        if u.scheme != "http" or (u.hostname or "") not in LOOPBACK:
            raise NotLocal("只允许使用本机地址（127.0.0.1 或 localhost）的模型服务")
        self.host, self.port = u.hostname, u.port or 11434
        self.model, self.num_ctx, self.think, self.timeout = model, num_ctx, think, timeout
        self.seed, self.temperature = seed, temperature

    # -- plumbing
    def _open(self, method: str, path: str, body: dict | None = None):
        con = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            con.request(method, path, json.dumps(body).encode() if body is not None else None,
                        {"Content-Type": "application/json"})
            r = con.getresponse()
        except (OSError, http.client.HTTPException) as e:
            con.close()
            raise LLMUnavailable("本机没有运行 Ollama 服务") from e
        if r.status != 200:
            text = r.read(2000).decode("utf-8", "replace")
            con.close()
            if r.status == 404:
                raise LLMUnavailable(f"本机没有安装模型 {self.model}")
            raise LLMError(f"模型服务返回 {r.status}：{text[:300]}")
        return con, r

    def models(self) -> list[dict]:
        """Installed models: name, size, digest, cloud (True = refused)."""
        con, r = self._open("GET", "/api/tags")
        try:
            data = json.loads(r.read())
        except ValueError as e:
            raise LLMError("模型服务的回复无法读取") from e
        finally:
            con.close()
        return [{"name": m.get("name") or m.get("model"), "size": m.get("size"),
                 "digest": m.get("digest"), "cloud": is_cloud(m)}
                for m in data.get("models") or []]

    def check(self) -> dict:
        """The installed, local model this client will use; raises if there is none."""
        for m in self.models():
            if m["name"] in (self.model, f"{self.model}:latest"):
                if m["cloud"]:
                    raise NotLocal(f"{self.model} 是云端模型，会把内容发送到外部服务器，不能使用")
                return m
        if is_cloud({"name": self.model}):
            raise NotLocal(f"{self.model} 是云端模型，会把内容发送到外部服务器，不能使用")
        raise LLMUnavailable(f"本机没有安装模型 {self.model}")

    def release(self) -> None:
        """Give the model's memory back now, not after keep_alive. Never fails a run."""
        try:
            con, r = self._open("POST", "/api/generate", {"model": self.model, "keep_alive": 0})
            r.read()
            con.close()
        except (LLMError, OSError, http.client.HTTPException):
            pass

    # -- context
    def fits(self, messages: list[dict], tools: list[dict] | None = None, extra: int = 0) -> bool:
        """
        One token per character: more than Chinese text or figures need, so a
        prompt that passes is never cut off.
        """
        n = sum(len(json.dumps(m, ensure_ascii=False)) for m in messages) + extra
        n += len(json.dumps(tools or [], ensure_ascii=False))
        return n <= self.num_ctx - NUM_PREDICT

    # -- chat
    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             schema: dict | None = None, stopped=lambda: False, limit: int = 0) -> Reply:
        """
        `limit`: for a turn that should only call tools. The reply ends after that many
        tokens, and text cut off there is no error, as nobody reads it.
        """
        body = {"model": self.model, "messages": messages, "stream": True, "think": self.think,
                "keep_alive": "10m",
                "options": {"temperature": self.temperature, "seed": self.seed,
                            "num_ctx": self.num_ctx, "num_predict": limit or NUM_PREDICT}}
        if tools:
            body["tools"] = tools
        if schema:
            body["format"] = schema
        con, r = self._open("POST", "/api/chat", body)
        out, last = Reply(), {}
        try:
            for line in r:
                if stopped():
                    raise Stopped()                  # closing the connection ends generation
                if not line.strip():
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise LLMError(f"模型服务报错：{str(d['error'])[:300]}")
                if is_cloud({"remote_host": d.get("remote_host"),
                             "remote_model": d.get("remote_model")}):
                    raise NotLocal("回复来自云端模型，已停止")
                m = d.get("message") or {}
                out.content += m.get("content") or ""
                out.raw_calls += m.get("tool_calls") or []
                if d.get("done"):
                    last = d
        except (OSError, http.client.HTTPException) as e:
            raise LLMUnavailable("与本机模型服务的连接中断") from e
        except ValueError as e:
            raise LLMError("模型服务的回复无法读取") from e
        finally:
            con.close()
        if not last:
            raise LLMError("模型的回复不完整")
        out.tokens_in = int(last.get("prompt_eval_count") or 0)
        out.tokens_out = int(last.get("eval_count") or 0)
        out.seconds = float(last.get("total_duration") or 0) / 1e9
        if out.tokens_in >= self.num_ctx - 1:
            raise LLMError("内容超过模型的上下文长度，开头部分可能被截断，结果不可用")
        if last.get("done_reason") == "length" and not limit:
            raise LLMError("模型的回复过长，被截断")
        for call in out.raw_calls:
            f = call.get("function") or {}
            args = f.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = None
            out.tool_calls.append({"name": str(f.get("name") or ""),
                                   "args": args if isinstance(args, dict) else None})
        return out
