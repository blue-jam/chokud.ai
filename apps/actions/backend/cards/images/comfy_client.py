"""Small HTTP client for a self-hosted ComfyUI instance."""

import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx


class ComfyError(RuntimeError):
    pass


class ComfyJobFailed(ComfyError):
    """The saved job cannot produce a usable result."""


class ComfyClient:
    def __init__(self, base_url: str, token: str = "", *, transport=None):
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("COMFYUI_URL must be an http(s) origin without credentials or query")
        if parsed.path not in {"", "/"}:
            raise ValueError("COMFYUI_URL must not contain a path")
        self.client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"} if token else {},
            timeout=httpx.Timeout(30, read=60),
            follow_redirects=False,
            transport=transport,
        )

    def close(self):
        self.client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _request(self, method: str, path: str, **kwargs):
        try:
            response = self.client.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            raise ComfyError(f"ComfyUI {method} {path} failed: {exc}") from exc

    def check(self):
        return self._request("GET", "/system_stats").json()

    def submit(self, workflow: dict) -> str:
        response = self._request("POST", "/prompt", json={
            "prompt": workflow, "client_id": str(uuid4()),
        }).json()
        if response.get("error") or response.get("node_errors"):
            raise ComfyError(f"ComfyUI rejected workflow: {response}")
        prompt_id = response.get("prompt_id")
        if not isinstance(prompt_id, str) or not prompt_id:
            raise ComfyError("ComfyUI did not return prompt_id")
        return prompt_id

    def result(self, prompt_id: str, *, timeout: float = 1800, interval: float = 2):
        deadline = time.monotonic() + timeout
        while True:
            history = self._request("GET", f"/history/{prompt_id}").json()
            entry = history.get(prompt_id)
            if entry is not None:
                status = entry.get("status", {})
                if status.get("status_str") == "error" or status.get("completed") is False:
                    raise ComfyJobFailed(f"ComfyUI execution failed for {prompt_id}: {status}")
                return entry
            if time.monotonic() >= deadline:
                queue = self._request("GET", "/queue").json()
                jobs = queue.get("queue_running", []) + queue.get("queue_pending", [])
                if any(job[1] == prompt_id for job in jobs):
                    raise ComfyError(f"Timed out waiting for ComfyUI prompt {prompt_id}")
                # A job can leave the queue after the first history request.
                entry = self._request("GET", f"/history/{prompt_id}").json().get(prompt_id)
                if entry is None or entry.get("status", {}).get("status_str") == "error":
                    raise ComfyJobFailed(f"ComfyUI job is unavailable: {prompt_id}")
                return entry
            time.sleep(min(interval, max(0, deadline - time.monotonic())))

    def download(self, image: dict) -> bytes:
        filename, subfolder, folder_type = (image.get(key) for key in ("filename", "subfolder", "type"))
        if not isinstance(filename, str) or not filename or not isinstance(subfolder, str) or folder_type != "output":
            raise ComfyError("ComfyUI returned an invalid output image descriptor")
        response = self._request("GET", "/view", params={
            "filename": filename, "subfolder": subfolder, "type": folder_type,
        })
        if not response.content:
            raise ComfyError("ComfyUI returned an empty image")
        return response.content
