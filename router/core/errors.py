"""경로 처리 중 예외.

상태: 검증됨 — tests/test_p1_local_direct.py, tests/test_common.py
PathRejected: 이 경로로는 처리 불가. 캐스케이드 라우터가 붙으면 다음 경로로 넘기는 신호가 된다.
              지금(이상적 라우팅)은 시나리오 라벨 오류나 모듈 버그를 뜻한다.
HandoffTo: PathRejected 의 한 종류. 모델이 다른 경로가 필요하다고 답함 (P5 handoff=vision → P4). Assistant 가 그 경로를 이어서 시도한다.
HAError: Home Assistant API 호출 실패.
CloudError: 클라우드 LLM·VLM 호출 실패 또는 키·모델 미설정.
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
