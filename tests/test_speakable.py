"""읽어 줄 문장 다듬기 (2026-11-28 현장 시험) — 숫자·단위를 음성 합성이 읽을 수 있는 한글로.

상태: 검증됨 (전부 통과)
"""
from fastapi.testclient import TestClient

from router.common.speakable import sino, speakable
from router.server.app import create_app


def test_sino_numbers():
    assert [sino(n) for n in (0, 1, 10, 11, 23, 100, 1234, 10000, 25000)] == \
        ["영", "일", "십", "십일", "이십삼", "백", "천이백삼십사", "만", "이만오천"]


def test_decimal_values_are_rounded_and_read():
    assert speakable("실내 온도는 23.06도예요.") == "실내 온도는 이십삼 점 일 도예요."
    assert speakable("실내 습도는 34.71%예요.") == "실내 습도는 삼십사 점 칠 퍼센트예요."
    assert speakable("20.0°C") == "이십 도"


def test_weather_units():
    assert speakable("현재 바깥 기온은 9.7°C이고 바람은 시속 19.7km로 불어요.") == \
        "현재 바깥 기온은 구 점 칠 도이고 바람은 시속 십구 점 칠 킬로미터로 불어요."
    assert speakable("강수확률은 0%예요.") == "강수확률은 영 퍼센트예요."
    assert speakable("내일 기온 -3~10°C예요.") == "내일 기온 영하 삼 도에서 십 도예요."
    assert "마이크로그램" in speakable("미세먼지는 좋음(25.4㎍/㎥)이에요.")


def test_plain_integers_and_words_untouched():
    for t in ("2시에 3개 켰어요.", "거실 불을 켰어요.", "10도착"):
        assert speakable(t) == t


def test_server_returns_speakable_sentence():
    class Fixed:
        def handle(self, req):
            from router.core.types import PathId
            class R:
                speech, continue_conversation, ok, path, error = "실내 온도는 23.06도예요.", False, True, PathId.P1, None
            return R()
    body = TestClient(create_app(Fixed())).post("/conversation", json={"text": "온도"}).json()
    assert body["speech"] == "실내 온도는 이십삼 점 일 도예요."
