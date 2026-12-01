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
    # 측정값이 아닌 소수는 반올림하지 않는다 (2.54 → 이 점 오사)
    assert speakable("1인치는 2.54센티미터예요.") == "1인치는 이 점 오사 센티미터예요."
    assert speakable("19.75km") == "십구 점 칠오 킬로미터"


def test_weather_units():
    assert speakable("현재 바깥 기온은 9.7°C이고 바람은 시속 19.7km로 불어요.") == \
        "현재 바깥 기온은 구 점 칠 도이고 바람은 시속 십구 점 칠 킬로미터로 불어요."
    assert speakable("강수확률은 0%예요.") == "강수확률은 영 퍼센트예요."
    assert speakable("내일 기온 -3~10°C예요.") == "내일 기온 영하 삼 도에서 십 도예요."
    assert "마이크로그램" in speakable("미세먼지는 좋음(25.4㎍/㎥)이에요.")


def test_life_answer_units_ranges_and_acronyms():
    """2026-11-30 생활 질문 답변을 다시 받아써 보니 뭉개졌던 표현들."""
    assert speakable("하루 최대 4,000mg이에요.") == "하루 최대 사천 밀리그램이에요."
    assert speakable("약 300kcal예요.") == "약 삼백 킬로칼로리예요."
    assert speakable("해발 1,947m예요.") == "해발 천구백사십칠 미터예요."
    assert speakable("6~7분 삶아요.") == "6에서 7분 삶아요."
    assert speakable("물 500mL, 쌀 200g, 2L") == "물 오백 밀리리터, 쌀 이백 그램, 이 리터"
    assert speakable("ETF는 상장지수펀드, LG 제품") == "이티에프는 상장지수펀드, 엘지 제품"
    assert speakable("10㎡") == "십 제곱미터"
    # 모델이 단위를 한글로 붙여 쓴 경우 (11/30 운영: '이십삼 점 오킬로미터')
    assert speakable("시속 23.5킬로미터, 습도 90퍼센트, 약 300킬로칼로리") == "시속 이십삼 점 오 킬로미터, 습도 구십 퍼센트, 약 삼백 킬로칼로리"


def test_emergency_numbers_read_digit_by_digit():
    assert speakable("자살예방상담전화 109에 전화해 보세요.") == "자살예방상담전화 일공구에 전화해 보세요."
    assert speakable("지금 바로 119에 전화하세요.") == "지금 바로 일일구에 전화하세요."
    assert speakable("1090원") == "1090원"


def test_lowercase_words_and_units_inside_words():
    assert speakable("iPhone, Thank you") == "iPhone, Thank you"  # 소문자 섞인 영어는 그대로 (프롬프트가 한글로 쓰게 함)
    assert speakable("3mg은") == "삼 밀리그램은"
    assert speakable("5GB") == "5지비"   # 대문자 약어는 읽어 주고, 단위가 아닌 숫자는 그대로
    assert speakable("3mg") != "삼 미터g"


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
