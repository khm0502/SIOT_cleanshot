"""OpenRouter 클라우드 LLM/VLM — OpenAI 호환 chat completions API.

상태: 검증됨 (요청 형식·오류 처리, 가짜 전송) — tests/test_p4_cloud_privacy.py. 실제 호출은 모델·키 확정 후
모델은 설정값(OPENROUTER_MODEL)으로만 받는다 — 코드는 특정 모델에 묶이지 않는다.
schema 를 주면 response_format=json_schema(strict) 로 구조화 출력을 요청한다. 지원 여부는 모델마다 다르다.
이미지는 messages 의 content 에 {"type": "image_url", "image_url": {"url": data URL}} 로 넣는다.
post: (url, headers, body) → 응답 dict. 테스트에서 가짜 전송으로 바꿔 끼운다.
last_raw / last_usage: 마지막 응답 원문과 사용량(토큰·비용, usage.include) — 검증·로그용.
max_tokens 는 보이지 않는 추론 토큰까지 포함한다 — gpt-6-luna 검증에서 400 으로 두었더니 JSON 이 잘렸다 (2026-11-06). 쓴 만큼만 과금된다.
reasoning_effort: 추론 강도 (low / medium / high). 짧은 홈 비서 답에는 low.
extra: 요청 본문에 더할 옵션. 예) 웹 검색 플러그인 {"plugins": [{"id": "web"}]} (P5 웹 모드).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Callable

from router.core.errors import CloudError

Post = Callable[[str, dict, dict], dict]


def _urllib_post(timeout: float) -> Post:
    def post(url: str, headers: dict, body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise CloudError(f"OpenRouter HTTP {e.code}: {e.read()[:200]!r}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise CloudError(f"OpenRouter 연결 실패: {e}") from e
    return post


def usage_note(llm: object) -> str:
    """요청 로그용 사용량 요약 (2026-11-20 추가: 운영 지연이 추론 토큰 때문인지 보려고). 사용량이 없으면 빈 문자열."""
    u = getattr(llm, "last_usage", None) or {}
    if not u:
        return ""
    r = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
    c = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return f"출력 {u.get('completion_tokens')} (추론 {r}) · 입력 {u.get('prompt_tokens')} (캐시 {c})"


class OpenRouterLLM:
    def __init__(self, api_key: str | None, model: str | None, base_url: str = "https://openrouter.ai/api/v1",
                 timeout: float = 30.0, max_tokens: int = 1500, post: Post | None = None, extra: dict | None = None,
                 reasoning_effort: str | None = None):
        if not api_key or not model:
            raise CloudError("OPENROUTER_API_KEY / OPENROUTER_MODEL 이 설정되지 않음 (.env)")
        self.name = f"openrouter:{model}"
        self._key, self._model, self._url = api_key, model, base_url.rstrip("/") + "/chat/completions"
        self._max_tokens = max_tokens
        self._post = post or _urllib_post(timeout)
        self._extra = extra or {}
        if reasoning_effort:
            self._extra = {**self._extra, "reasoning": {"effort": reasoning_effort}}
        self.last_raw: str | None = None
        self.last_usage: dict | None = None

    def chat_json(self, messages: list[dict], schema: dict | None = None) -> str:
        body = {"model": self._model, "messages": messages, "temperature": 0, "max_tokens": self._max_tokens,
                "usage": {"include": True}, **self._extra}
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "route_output", "strict": True, "schema": schema}}
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "X-Title": "SIOT"}
        resp = self._post(self._url, headers, body)
        self.last_usage = resp.get("usage")
        try:
            self.last_raw = resp["choices"][0]["message"]["content"] or ""
            return self.last_raw
        except (KeyError, IndexError, TypeError) as e:
            raise CloudError(f"OpenRouter 응답 형식 오류: {str(resp)[:200]}") from e
