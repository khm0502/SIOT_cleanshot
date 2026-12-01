"""STT 보정 모듈 B — 자모 거리, 어휘 후보 생성, 경로 감싸개(원문 거절 + 보정문 통과일 때만 채택).

상태: 검증됨 (전부 통과)
보정 예는 실제 녹음 오인식(eval/results/stt_small-*): 과실불(거실), 짐실(침실), 지반(집안).
"""
import pytest

from router.core.errors import PathRejected
from router.core.trace import Trace
from router.core.types import Request, Utterance
from router.nlu.jamo import decompose, distance
from router.nlu.normalize import normalize
from router.nlu.stt_fix import SttFixer
from router.paths.p1_local_direct.path import LocalDirectPath
from router.paths.stt_fixing import SttFixingPath


def test_jamo():
    assert decompose("과실") == "ㄱㅘㅅㅣㄹ"
    assert distance("과실", "거실") == 1
    assert distance("지반", "집안") == 1
    assert distance("거실", "침실") == 3


@pytest.fixture
def fixer(lex):
    return SttFixer.from_lexicon(lex)


@pytest.mark.parametrize("text, fixed", [
    ("과실불 꺼줘", "거실불 꺼줘"),
    ("짐실 불 켜줘", "침실 불 켜줘"),
    ("지반 습도 몇 퍼센트야?", "집안 습도 몇 퍼센트야?"),
    ("한풍기 꺼줘", "환풍기 꺼줘"),
])
def test_fix_candidates(fixer, text, fixed):
    assert fixer.fix(text)[0] == fixed


@pytest.mark.parametrize("text", ["침실 불 꺼줘", "불 전부 꺼줘", "거실에 강아지 봐줘", "오늘 날씨 어때?", "과일 사왔어"])
def test_fix_leaves_correct_or_unrelated_words(fixer, text):
    assert fixer.fix(text) == (text, [])


@pytest.fixture
def p1(lex, catalog, policy, fixer):
    return SttFixingPath(LocalDirectPath(lex, catalog, policy), fixer)


def _run(path, text):
    trace = Trace()
    return path.run(Utterance(Request(text), normalize(text)), trace), trace


def test_wrapper_accepts_fix_only_when_original_rejected(p1):
    out, trace = _run(p1, "과실불 꺼줘")
    assert out.actions[0].entity_id == "light.living_test_light"
    assert any(s.name == "p1.stt_fix" and s.note == "과실→거실" for s in trace.stages)
    _, trace = _run(p1, "거실 불 꺼줘")
    assert "p1.stt_fix" not in trace.names()


def test_wrapper_keeps_original_reason_when_fix_also_fails(p1):
    with pytest.raises(PathRejected, match="후보 여러 개"):
        _run(p1, "불 꺼줘")


def test_model_prompts_carry_transcript_note():
    from router.common.transcript import TRANSCRIPT_NOTE
    from router.paths.p3_local_llm import prompt as p3
    from router.paths.p4_cloud_privacy import prompt as p4
    from router.paths.p5_cloud_direct import prompt as p5
    for system in (p3.SYSTEM, p4.SYSTEM, p5.SYSTEM):
        assert TRANSCRIPT_NOTE in system


def test_real_words_are_not_fixed_into_device_words():
    """2026-11-30 코너케이스: '전기장판 켜줘'가 '전구장판'으로, '난방'이 '안방'으로 보정돼 불을 켤지 되물었다."""
    from router.config import CONFIG_DIR
    from router.nlu.lexicon import Lexicon
    from router.nlu.stt_fix import SttFixer
    f = SttFixer.from_lexicon(Lexicon.from_yaml(CONFIG_DIR / "lexicon_ko.yaml"))
    assert f.fix("전기장판 켜줘")[1] == [] and f.fix("난방 좀 틀어줘")[1] == []
    assert f.fix("과실불 꺼줘")[0] == "거실불 꺼줘"
