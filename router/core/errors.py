"""경로 처리 중 예외.

상태: 검증됨 — tests/test_p1_local_direct.py, tests/test_common.py
PathRejected: 이 경로로는 처리 불가. 캐스케이드 라우터가 붙으면 다음 경로로 넘기는 신호가 된다.
              지금(이상적 라우팅)은 시나리오 라벨 오류나 모듈 버그를 뜻한다.
HandoffTo: PathRejected 의 한 종류. 모델이 다른 경로가 필요하다고 답함 (P5 handoff=vision → P4). Assistant 가 그 경로를 이어서 시도한다.
HAError: Home Assistant API 호출 실패.
CloudError: 클라우드 LLM·VLM 호출 실패 또는 키·모델 미설정.
CloudUnreachable: CloudError 의 한 종류. 클라우드에 닿지 못함이 분명할 때만 (DNS 실패·연결 거부·끊김·네트워크 없음). 응답 대기시간 초과는 포함하지 않는다.
CloudDown: PathRejected 의 한 종류. 경로가 CloudUnreachable 로 실패함 → 모든 경로가 실패하면 '인터넷 연결이 불안정' 안내 (2026-12-07).
"""


class PathRejected(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class HandoffTo(PathRejected):
    def __init__(self, path, reason: str):
        super().__init__(reason)
        self.path = path


class HAError(Exception):
    pass


class CloudError(Exception):
    pass


class CloudUnreachable(CloudError):
    pass


class CloudDown(PathRejected):
    pass
