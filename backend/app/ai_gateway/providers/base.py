from __future__ import annotations

from dataclasses import dataclass, field


class ProviderError(Exception):
    pass


@dataclass
class Result:
    text: str
    model: str
    usage: dict = field(default_factory=dict)


class AIProvider:
    """One AI backend. Endpoints come from server configuration only; a request
    can choose among configured providers but can never supply a URL."""

    def __init__(self, cfg: dict) -> None:
        self.id: str = cfg["id"]
        self.label: str = cfg.get("label", cfg["id"])
        self.base_url: str = cfg.get("base_url", "").rstrip("/")
        self.default_model: str = cfg.get("default_model", "")
        self.external: bool = bool(cfg.get("external", False))
        self.timeout: int = int(cfg.get("timeout_seconds", 300))
        self.api_key: str = cfg.get("api_key", "")
        self.context_chars: int = int(cfg.get("context_chars", 16000))

    def generate(self, prompt: str, context: dict, model_config: dict) -> Result:
        raise NotImplementedError

    def models(self) -> list[str]:
        raise NotImplementedError
