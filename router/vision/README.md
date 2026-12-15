# router/vision — 카메라 스냅샷을 받고, 이미지를 배열·축소·JPEG data URL 로 바꾼다

## 하는 일
P4 경로([router/paths/p4_cloud_privacy](../paths/p4_cloud_privacy/README.md))가 쓰는 카메라·이미지 도구다.
발화에서 위치를 찾아 그 위치의 카메라를 고르고, 카메라에서 이미지 1장을 바이트로 받아 온다.
받은 바이트를 OpenCV 배열로 풀고, 긴 변을 줄이고, 클라우드 VLM 에 보낼 JPEG data URL 로 만든다.

## 동작 원리
1. **설정 읽기** (`camera_select.load_cameras`): `config/cameras.yaml` 을 읽어 위치(area) → 카메라 객체 딕셔너리와 `default` 위치를 돌려준다.
   - `source: file` → `FileCamera(name, path)`. 상대 경로는 저장소 루트(`ROOT`) 기준이다. 지금은 실제 카메라가 없어 합성 현관 이미지 `eval/p4/images/entry_parcel_sample.jpg` 를 쓴다(Agent.md 결정 15).
   - `source: ha` → `HACamera(name, entity_id, settings.ha_url, settings.ha_token)`.
   - 그 밖의 값이면 `ValueError("cameras.yaml: 모르는 source ...")`. `name` 이 없으면 위치 이름을 쓴다.
   - 현재 설정: `default: 현관`, 현관 = 파일 카메라.
2. **카메라 고르기** (`select_camera`): `find_keys(text, lex.areas)` 로 발화 속 위치 키를 찾는다(공백을 무시하고, 겹치는 표현은 긴 것을 우선해 발화 순서대로 돌려줌).
   찾은 위치 중 카메라가 있는 첫 위치의 카메라를 돌려준다. 없으면 `default` 위치 카메라, `default` 도 없으면 `None` (→ P4 거절).
   예: "현관에 택배 왔어?" → 현관 카메라, "택배 왔어?" + default 현관 → 현관 카메라, 카메라 없음 → `None`.
3. **스냅샷** (`CameraSource.snapshot() -> bytes`):
   - `FileCamera`: 파일 바이트를 그대로 읽는다.
   - `HACamera`: `GET {ha_url}/api/camera_proxy/{entity_id}` 에 `Authorization: Bearer <token>` 헤더를 붙여 요청하고(타임아웃 5초) 응답 본문을 돌려준다.
4. **디코드** (`image.decode`): `np.frombuffer(data, uint8)` → `cv2.imdecode(..., IMREAD_COLOR)` 로 BGR uint8 `(H, W, 3)` 배열을 만든다.
5. **축소** (`limit_size(img, max_side)`): `scale = max_side / max(H, W)`. `scale >= 1` 이면(이미 작으면) 원래 배열을 그대로 돌려주고,
   아니면 `cv2.resize(..., (round(W*scale), round(H*scale)), INTER_AREA)` 로 가로세로 비율을 유지하며 줄인다. P4 는 `max_side = 1024` 를 쓴다.
   줄이는 이유: 클라우드 비용·지연 감소, 원본 해상도 유출 방지(독스트링), 그리고 마스킹 검출 지연 감소(P4).
6. **인코딩** (`to_data_url(img, quality=85)`): `cv2.imencode(".jpg", img, [IMWRITE_JPEG_QUALITY, 85])` → base64 → `"data:image/jpeg;base64,..."`.
   OpenAI 호환 `image_url` 형식에 그대로 넣는다. `from_data_url()` 은 그 반대(쉼표 뒤를 base64 디코드 후 `decode`)로, 테스트에서 보낸 이미지를 되살려 검사할 때 쓴다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [camera.py](camera.py) | 카메라 소스 | `CameraSource` 프로토콜(`name`, `snapshot()`), `FileCamera`(파일 읽기), `HACamera`(HA `camera_proxy` REST, urllib, 5초) |
| [camera_select.py](camera_select.py) | 설정 로드·위치별 선택 | YAML → 카메라 딕셔너리, lexicon `areas` + `find_keys`, `default` 대체 |
| [image.py](image.py) | 바이트↔배열, 축소, JPEG data URL | OpenCV `imdecode`/`resize(INTER_AREA)`/`imencode(q=85)`, base64 |

## 거절·실패 조건
- `HACamera.snapshot()` 이 `URLError`·`TimeoutError` 를 만나면 `HAError("카메라 스냅샷 실패 <이름>: ...")` 를 던진다.
- `FileCamera` 의 파일이 없으면 `FileNotFoundError` 가 그대로 올라간다(따로 감싸지 않음).
- `decode()` 가 이미지를 풀지 못하면 `ValueError("이미지를 읽을 수 없음")`, `to_data_url()` 인코딩 실패는 `ValueError("JPEG 인코딩 실패")`.
  P4 에서는 디코드·축소 오류가 "마스킹 실패"로 묶여 이미지를 보내지 않고 거절된다.
- 카메라가 하나도 없으면 `select_camera()` 가 `None` 을 돌려 P4 가 "사용할 카메라 없음"으로 거절한다.

## 검증 상태
- 검증됨: `FileCamera`, `camera_select`, `image` — `tests/test_p4_privacy.py`(이미지 왕복·축소, 카메라 선택 3가지), `tests/test_p4_cloud_privacy.py`(끝까지 실행).
- `HACamera` 는 시연 구성에서 쓰지 않는다. 시연에서는 보드 CSI 카메라(QmmfCamera/LiveQmmfCamera)를 쓴다.
