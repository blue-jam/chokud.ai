"""HTTP client for a self-hosted LocalAI image generation server."""

import base64
import binascii
from urllib.parse import urlsplit

import httpx


class LocalAIError(RuntimeError):
    pass


class LocalAIClient:
    def __init__(self, base_url: str, token: str = "", *, timeout: float = 1800, transport=None):
        parsed = urlsplit(base_url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment):
            raise ValueError("LOCALAI_URL must be an http(s) origin without credentials or query")
        if parsed.path not in {"", "/"}:
            raise ValueError("LOCALAI_URL must not contain a path")
        self.origin = base_url.rstrip("/")
        self.client = httpx.Client(
            base_url=self.origin,
            headers={"Authorization": f"Bearer {token}"} if token else {},
            timeout=httpx.Timeout(30, read=timeout),
            follow_redirects=False,
            transport=transport,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def _request(self, method: str, path: str, **kwargs):
        try:
            response = self.client.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            raise LocalAIError(f"LocalAI {method} {path} failed: {exc}") from exc

    def check(self):
        return self._request("GET", "/v1/models").json()

    def generate(self, *, model: str, prompt: str, seed: int, size: str, step: int | None = None,
                 negative_prompt: str = "") -> bytes:
        payload = {"model": model, "prompt": prompt, "seed": seed, "size": size,
                   "n": 1, "response_format": "b64_json"}
        if step is not None:
            payload["step"] = step
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        response = self._request("POST", "/v1/images/generations", json=payload).json()
        data = response.get("data")
        if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
            raise LocalAIError("LocalAI must return exactly one image")
        image = data[0]
        if isinstance(image.get("b64_json"), str):
            try:
                raw = base64.b64decode(image["b64_json"], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise LocalAIError("LocalAI returned invalid base64 image data") from exc
        elif isinstance(image.get("url"), str):
            url = image["url"]
            parsed = urlsplit(url)
            origin = urlsplit(self.origin)
            if parsed.query or parsed.fragment or parsed.path.startswith("//") or not parsed.path.startswith("/"):
                raise LocalAIError("LocalAI returned an unsafe image URL")
            if parsed.scheme or parsed.netloc:
                if (parsed.scheme, parsed.netloc) != (origin.scheme, origin.netloc):
                    raise LocalAIError("LocalAI returned an unsafe image URL")
            raw = self._request("GET", parsed.path).content
        else:
            raise LocalAIError("LocalAI returned no image data")
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise LocalAIError("LocalAI returned a non-PNG image")
        return raw
