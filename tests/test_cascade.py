"""규칙 캐스케이드 라우터 — 시도 순서, 거절 시 다음 경로, 이미지 판정, 마지막 단계 P4/P5 분리.

상태: 검증됨 (전부 통과)
"""
from router.bootstrap import build_assistant
from router.config import CONFIG_DIR
from router.core.types import PathId, Request, Utterance
from router.llm.scripted import ScriptedLLM
from router.nlu.normalize import normalize
from router.routing.cascade import CascadeRouter
from tests.test_p5_cloud_direct import API_ANSWER, _assistant

R = CascadeRouter.from_yaml(CONFIG_DIR / "routing.yaml")
LOCAL = [PathId.P1, PathId.P2, PathId.CACHE]


def _route(text):
    return R.route(Utterance(Request(text), normalize(text)))


def _ran(res):
    return [n for n in res.trace.names() if n.endswith(".run")]


def test_order_and_image_rule():
    assert _route("침실 불 꺼줘") == LOCAL + [PathId.P5]
    assert _route("내일 비 와?") == LOCAL + [PathId.P5]
    for t in ["현관에 택배 왔어?", "현관 앞에 누가 왔는지 봐줘", "거실에 강아지 지금 뭐 하고 있는지 봐줘"]:
        assert _route(t)[-1] == PathId.P4, t


def test_p1_handles_without_trying_others(ha):
    res = build_assistant(ha=ha).handle(Request("침실 불 꺼줘"))
    assert res.ok and res.path == PathId.P1 and _ran(res) == ["P1.run"]


def test_p1_rejects_then_p2_handles(ha):
    res = build_assistant(ha=ha).handle(Request("켜져 있는 거 다 꺼줘"))
    assert res.path == PathId.P2 and _ran(res) == ["P1.run", "P2.run"]


def test_falls_through_to_p5(ha, catalog, policy, tmp_path):
    res = _assistant(ha, catalog, policy, tmp_path, llm=ScriptedLLM({"미세먼지": API_ANSWER})).handle(Request("오늘 미세먼지 어때?"))
    assert res.ok, res.error
    assert res.path == PathId.P5 and _ran(res) == ["P1.run", "P2.run", "CACHE.run", "P5.run"]


def test_vision_question_never_goes_to_p5(ha):
    res = build_assistant(ha=ha).handle(Request("현관에 택배 왔어?"))
    assert not res.ok and res.path == PathId.P4 and "P5.run" not in _ran(res)
    assert "P1:" in res.error and "P4: 클라우드 VLM 실패" in res.error


def test_who_questions_without_a_visit_do_not_send_camera_images():
    """11/20 시험 세트: '누구·누가' 단독이 사진 판정에 걸려 일반 질문에도 카메라 사진을 보냈다."""
    for text in ["우리나라 초대 대통령이 누구야?", "다음 서울시장 누가 될 것 같아?"]:
        assert PathId.P4 not in _route(text) and PathId.P5 in _route(text)
    for text in ["현관에 누가 왔어?", "문 앞에 누구 있어?", "밖에 누가 서 있어?"]:
        assert PathId.P4 in _route(text)


def test_p5_vision_handoff_goes_to_p4(ha, catalog, policy, tmp_path):
    """12/07 시험: '사진에 사람이 있어?'는 카메라 단어 목록에 없어 P5 로 갔고, P5 의 handoff=vision 이 게이트에서 실패했다 → P4 로 넘긴다."""
    from router.config import Settings
    from router.context.store import ContextStore
    from router.paths.p5_cloud_direct.factory import build_p5
    from tests.test_p5_cloud_direct import j
    from tests.test_p5_external import fake_open_meteo
    text = "사진에 사람이 있어?"
    assert PathId.P4 not in _route(text)
    llm = ScriptedLLM({"사람": j(handoff="vision")})
    vlm = ScriptedLLM({"사람": '{"handoff": "none", "intent": "answer", "speech": "현관에 사람이 한 명 서 있어요."}'})
    p5 = build_p5(catalog, policy, Settings(ha_url="", ha_token=None, home_lat=37.38, home_lon=126.67), ContextStore(ha),
                  llm=llm, get=fake_open_meteo, cache=tmp_path / "c.json")
    res = build_assistant(ha=ha, vlm=vlm, overrides={PathId.P5: p5}).handle(Request(text))
    assert res.ok and res.path == PathId.P4, res.error
    assert _ran(res)[-2:] == ["P5.run", "P4.run"] and res.speech.startswith("현관에 사람이")
    assert len(vlm.calls) == 1


def test_p5_vision_handoff_reports_both_reasons_when_p4_fails(ha, catalog, policy, tmp_path):
    """P4 도 실패하면(여기서는 VLM 키 없음) 두 경로의 사유를 모두 남긴다. P4 는 한 번만 시도한다."""
    from tests.test_p5_cloud_direct import j
    res = _assistant(ha, catalog, policy, tmp_path, llm=ScriptedLLM({"사람": j(handoff="vision")})).handle(Request("사진에 사람이 있어?"))
    assert not res.ok and res.path == PathId.P4
    assert "P5: P5 출력 handoff=vision → P4" in res.error and "P4: 클라우드 VLM 실패" in res.error
    assert _ran(res).count("P4.run") == 1
