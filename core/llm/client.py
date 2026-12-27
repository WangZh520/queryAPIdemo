"""LLM 客户端工厂 + 便捷函数：chat / chat_json / vision / read_image。

统一封装 OpenAI 兼容协议（默认 DeepSeek），配置取自 `settings.llm`。所有请求带超时 +
重试（含超时重试），重试仍失败则向上抛异常，由各调用点按自己的策略降级（mock / 罗列 / 跳过）。
"""
import base64
import json
import time

from config import settings


def _image_mime(path: str) -> str:
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else "png"
    return {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "gif": "gif", "webp": "webp"}.get(suffix, "png")


def extract_json(text: str) -> dict:
    """从 LLM 输出里提取 JSON（容忍 markdown 代码块包裹）。"""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:]
        text = text.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("LLM 输出中未找到 JSON")
    return json.loads(text[start : end + 1])


class LLMClient:
    """OpenAI 兼容客户端封装：chat（纯文本）/ chat_json（解析 JSON）/ vision（识图）。

    每个请求都有 timeout + max_retries（含超时重试，指数退避）；重试耗尽后抛最后一次异常，
    由上层 try/except 决定如何降级。
    """

    def __init__(self, base_url: str, api_key: str, model: str,
                 vision_model: str | None = None, timeout: float = 60.0, max_retries: int = 2,
                 max_tokens: int = 8192):
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.vision_model = vision_model or model
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_tokens = max_tokens

    def _openai(self, timeout: float | None = None):
        from openai import OpenAI

        return OpenAI(api_key=self.api_key, base_url=self.base_url,
                      timeout=self.timeout if timeout is None else timeout,
                      max_retries=0)  # 重试由 _request 统一控制（含超时重试）

    def _request(self, fn, timeout: float | None, max_retries: int | None):
        """带重试地执行一次 LLM 请求；重试耗尽后抛最后一次异常。"""
        timeout = self.timeout if timeout is None else timeout
        max_retries = self.max_retries if max_retries is None else max_retries
        last: Exception | None = None
        for attempt in range(int(max_retries) + 1):
            try:
                return fn()
            except Exception as e:  # noqa: BLE001 —— 超时/网络/服务端错误统一重试
                last = e
                if attempt >= int(max_retries):
                    break
                time.sleep(min(2 ** attempt, 4.0))  # 1s → 2s → 4s 封顶，避免重试风暴
        raise last  # type: ignore[misc]

    def chat(self, prompt: str, temperature: float | None = None,
             timeout: float | None = None, max_retries: int | None = None) -> str:
        kwargs = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        if self.max_tokens and self.max_tokens > 0:
            kwargs["max_tokens"] = self.max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        resp = self._request(
            lambda: self._openai(timeout).chat.completions.create(**kwargs),
            timeout, max_retries,
        )
        return resp.choices[0].message.content or ""

    def chat_json(self, prompt: str, temperature: float | None = None,
                  timeout: float | None = None, max_retries: int | None = None) -> dict:
        return extract_json(self.chat(prompt, temperature=temperature, timeout=timeout, max_retries=max_retries))

    def vision(self, image_path: str, prompt: str,
               timeout: float | None = None, max_retries: int | None = None) -> str:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        resp = self._request(
            lambda: self._openai(timeout).chat.completions.create(
                model=self.vision_model,
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url",
                         "image_url": {"url": f"data:image/{_image_mime(image_path)};base64,{b64}"}},
                    ],
                }],
            ),
            timeout, max_retries,
        )
        return resp.choices[0].message.content or ""


def create_llm_client() -> LLMClient:
    """工厂：按 settings.llm 创建客户端。"""
    return LLMClient(
        base_url=settings.llm.base_url,
        api_key=settings.llm.api_key,
        model=settings.llm.model,
        vision_model=settings.llm.vision_model,
        timeout=settings.llm.timeout,
        max_retries=settings.llm.max_retries,
        max_tokens=settings.llm.max_tokens,
    )


def read_image(image_path: str, prompt: str) -> str:
    """便捷函数：用视觉模型识别图片内容（默认 DeepSeek deepseek-flash）。"""
    return create_llm_client().vision(image_path, prompt)
