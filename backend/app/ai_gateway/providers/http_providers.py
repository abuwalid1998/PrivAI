from __future__ import annotations

import httpx

from .base import AIProvider, ProviderError, Result


class _Http(AIProvider):
    def _request(self, method: str, path: str, timeout: float, **kw) -> dict:
        headers = {"authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            # Redirects stay off: a redirect would send the payload somewhere unapproved.
            with httpx.Client(timeout=httpx.Timeout(timeout, connect=5), follow_redirects=False,
                              trust_env=self.external) as c:
                r = c.request(method, self.base_url + path, headers=headers, **kw)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label} did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label} cannot be reached") from exc
        if r.status_code == 404 and method == "POST":
            raise ProviderError(f"{self.label} does not have the requested model")
        if r.status_code != 200:
            raise ProviderError(f"{self.label} answered with an error ({r.status_code})")
        return r.json()


class Ollama(_Http):
    def models(self) -> list[str]:
        return [m["name"] for m in self._request("GET", "/api/tags", 3).get("models", [])]

    def generate(self, prompt, context, model_config) -> Result:
        model = model_config.get("model") or self.default_model or next(iter(self.models()), "")
        if not model:
            raise ProviderError("Ollama has no models installed. Run: ollama pull <model>")
        d = self._request("POST", "/api/chat", self.timeout, json={
            "model": model, "stream": False,
            "options": {"temperature": model_config.get("temperature", .2), "num_predict": 1200,
                        "num_ctx": max(4096, self.context_chars // 3 + 1500)},
            "messages": [{"role": "system", "content": context["system"]}, {"role": "user", "content": prompt}]})
        return Result(d["message"]["content"], model, {"input": d.get("prompt_eval_count"), "output": d.get("eval_count")})


class OpenAICompatible(_Http):
    """vLLM, Hugging Face TGI, llama.cpp server and most internal endpoints."""

    def models(self) -> list[str]:
        return [m["id"] for m in self._request("GET", "/v1/models", 3).get("data", [])]

    def generate(self, prompt, context, model_config) -> Result:
        model = model_config.get("model") or self.default_model or next(iter(self.models()), "")
        d = self._request("POST", "/v1/chat/completions", self.timeout, json={
            "model": model, "temperature": model_config.get("temperature", .2), "max_tokens": 1200,
            "messages": [{"role": "system", "content": context["system"]}, {"role": "user", "content": prompt}]})
        u = d.get("usage") or {}
        return Result(d["choices"][0]["message"]["content"] or "", model, {"input": u.get("prompt_tokens"), "output": u.get("completion_tokens")})
