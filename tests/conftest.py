"""테스트 공용 픽스처 — 실제 config/*.yaml + 가짜 HA(모든 장치 켜짐, 거실 테스트 조명은 침실 전구 그룹).

상태: 검증됨
요청 로그는 테스트마다 임시 폴더로 보낸다 — 실제 data/logs 를 더럽히지 않게.
단위 테스트는 빈 설정 파일을 본다 (_isolated_env) — 실제 HA 토큰·OpenRouter 키를 읽거나 유료 API 를 부르지 않게. live 테스트만 예외.
"""
import os
from pathlib import Path

import pytest

# 테스트는 실제 보드 카메라를 열지 않고 샘플 사진을 카메라로 쓴다 (2026-12-04, config/cameras.yaml 은 qmmf)
os.environ.setdefault("SIOT_CAMERAS", str(Path(__file__).parent / "data" / "cameras_file.yaml"))

from router.bootstrap import build_assistant
from router.common.policy import Policy
from router.config import CONFIG_DIR
from router.core.catalog import Catalog
from router.ha.memory import InMemoryHAClient
from router.nlu.lexicon import Lexicon


@pytest.fixture(scope="session")
def lex() -> Lexicon:
    return Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml")


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    return Catalog.from_yaml(CONFIG_DIR / "devices.yaml")


@pytest.fixture(scope="session")
def policy() -> Policy:
    return Policy.from_yaml(CONFIG_DIR / "policy.yaml")


@pytest.fixture
def ha(catalog) -> InMemoryHAClient:
    """모든 장치가 켜진 집. 거실 테스트 조명은 침실 전구를 멤버로 가진 그룹 (실제 HA 와 동일)."""
    states = {d.entity_id: "on" for d in catalog}
    states["sensor.temp_sensor_1_temperature"] = "23.5"
    states["sensor.temp_sensor_1_humidity"] = "48"
    return InMemoryHAClient(states, groups={"light.living_test_light": ["light.bedroom_bulb"]})


@pytest.fixture
def assistant(ha):
    return build_assistant(ha=ha)


@pytest.fixture(autouse=True)
def _isolated_env(request, tmp_path, monkeypatch):
    monkeypatch.setenv("SIOT_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("SIOT_CACHE_FILE", str(tmp_path / "route_cache.json"))
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setenv("SIOT_ENV_FILE", str(tmp_path / "no.env"))
    for key in ("HA_TOKEN", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_WEB_MODEL", "OPENROUTER_REASONING"):
        monkeypatch.delenv(key, raising=False)
