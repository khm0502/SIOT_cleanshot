"""테스트 공용 픽스처 — 실제 config/*.yaml + 가짜 HA(모든 장치 켜짐, 거실 테스트 조명은 침실 전구 그룹).

상태: 검증됨
요청 로그는 테스트마다 임시 폴더로 보낸다 (_isolated_logs) — 실제 data/logs 를 더럽히지 않게.
"""
import pytest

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
def _isolated_logs(tmp_path, monkeypatch):
    monkeypatch.setenv("SIOT_LOG_DIR", str(tmp_path / "logs"))
