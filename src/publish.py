"""4단계: 인스타그램 캐러셀 게시 (Instagram API with Unified Login).

필요한 값 (GitHub Secrets):
  IG_ACCESS_TOKEN  — 인스타 비즈니스/크리에이터 계정에 게시할 수 있는 토큰
  IG_USER_ID       — 인스타 계정 ID (설정 가이드 참고)

이미지는 인스타 서버가 직접 내려받을 수 있는 공개 JPEG 주소여야 합니다.
"""
from __future__ import annotations

import os
import time

import requests


class IG:
    def __init__(self, cfg: dict):
        ic = cfg["instagram"]
        self.base = f"{ic['api_host']}/{ic['api_version']}"
        self.token = os.environ["IG_ACCESS_TOKEN"]
        self.user = os.environ["IG_USER_ID"]

    def _post(self, path: str, **params):
        params["access_token"] = self.token
        r = requests.post(f"{self.base}/{path}", data=params, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"Instagram API 오류 {r.status_code}: {r.text[:500]}")
        return r.json()

    def _get(self, path: str, **params):
        params["access_token"] = self.token
        r = requests.get(f"{self.base}/{path}", params=params, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"Instagram API 오류 {r.status_code}: {r.text[:500]}")
        return r.json()

    def wait_ready(self, container_id: str, tries: int = 10, delay: int = 15):
        for _ in range(tries):
            st = self._get(container_id, fields="status_code").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"미디어 준비 실패: {container_id} {st}")
            time.sleep(delay)
        raise RuntimeError(f"미디어 준비 시간 초과: {container_id}")

    def publish_carousel(self, image_urls: list[str], caption: str) -> dict:
        if not 2 <= len(image_urls) <= 10:
            raise ValueError("캐러셀은 2~10장이어야 합니다.")
        children = []
        for url in image_urls:
            res = self._post(f"{self.user}/media", image_url=url, is_carousel_item="true")
            children.append(res["id"])
        for cid in children:
            self.wait_ready(cid)
        parent = self._post(f"{self.user}/media", media_type="CAROUSEL",
                            children=",".join(children), caption=caption)["id"]
        self.wait_ready(parent)
        media = self._post(f"{self.user}/media_publish", creation_id=parent)
        # 여기서부터는 이미 게시된 상태. 링크 조회가 실패해도 게시 기록은 남겨야 두 번 게시하지 않습니다.
        try:
            info = self._get(media["id"], fields="permalink,timestamp")
        except Exception as e:
            print(f"게시는 됐지만 링크를 가져오지 못했습니다: {type(e).__name__}")
            info = {"permalink": ""}
        return {"media_id": media["id"], **info}

    def publishing_limit(self) -> dict:
        return self._get(f"{self.user}/content_publishing_limit", fields="quota_usage,config")
