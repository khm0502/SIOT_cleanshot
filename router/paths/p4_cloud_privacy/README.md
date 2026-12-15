# router/paths/p4_cloud_privacy — 카메라 사진을 로컬에서 가린 뒤 클라우드 VLM 에 묻는 경로 (P4 CLOUD_PRIVACY)

## 하는 일
"현관에 택배 왔어?"처럼 카메라 사진을 봐야 답할 수 있는 질문을 처리한다.
이 경로는 카메라 스냅샷 1장을 받아 얼굴·운송장·바코드 라벨을 **루빅파이 안에서** 무작위 노이즈로 바꾼 뒤,
가린 사본만 JPEG 로 만들어 OpenRouter VLM 에 보낸다. 모델 답은 공통 게이트를 통과해야 사용자에게 나간다.
P4 는 장치를 제어하지 않고 답 문장만 만든다 (`handoff=none`, `intent=answer`).
전체 명세는 [Agent.md §6.12](../../../Agent.md), 검출기 명세는 [MASKING/SPEC.md](../../../MASKING/SPEC.md) 에 있다.

## 동작 원리
처리 순서는 고정이다 (`path.py` 독스트링, SPEC §2).

```
발화 ─▶ ① 카메라 선택·스냅샷(bytes) ─▶ RawImageHold(bytearray)
        ─▶ decode(BGR uint8) ─▶ ② limit_size(긴 변 1024) ─▶ ③ 검출 3종 ─▶ ④ 노이즈로 교체
        ─▶ ⑤ 마스킹본만 to_data_url(JPEG q85, base64) ─▶ ⑥ VLM chat_json(SCHEMA) ─▶ gate ─▶ RouteOutput
        (요청이 끝나면 성공·실패와 상관없이 원본 버퍼·배열을 0 으로 덮음)
```

1. **카메라 선택** (`trace` 단계 `p4.camera`): `pick_camera(text)` 는 발화에서 위치(lexicon 의 areas)를 찾아
   `config/cameras.yaml` 의 카메라를 고른다. 위치가 없으면 `default`(지금은 현관) 카메라를 쓰고, 카메라가 하나도 없으면
   `PathRejected("사용할 카메라 없음")` 으로 거절한다. 고른 카메라의 `snapshot()` 이 JPEG/PNG 바이트를 돌려준다
   → [router/vision](../../vision/README.md).
2. **원본 보관 시작**: 받은 바이트는 곧바로 `RawImageHold(raw)` 의 가변 `bytearray` 로 옮기고 `del raw` 로 원래 참조를 끊는다.
   이후 모든 처리는 `with hold:` 블록 안에서 일어나므로, 블록이 끝나면 원본이 0 으로 덮인다 → [router/privacy/retention.py](../../privacy/README.md).
3. **디코드·축소** (`p4.mask`): `decode(hold.buffer)` 가 `cv2.imdecode` 로 BGR uint8 배열을 만든다.
   `limit_size(img, MAX_SIDE=1024)` 가 긴 변이 1024 를 넘을 때만 `INTER_AREA` 로 줄인다.
   축소를 검출보다 **먼저** 하는 이유는 지연 시간이다. 대가로 멀리 있는 작은 얼굴·송장을 놓칠 수 있다(원본 40px 얼굴이 2560→1024 축소 시 16px).
   두 배열 모두 `hold.keep()` 으로 등록해 나중에 0 으로 덮는다.
4. **검출** (`PrivacyMasker.mask`): `factory.build_detectors()` 가 만든 검출기 3개를 차례로 돌려 `Box` 목록을 모은다.
   - 운송장: `MASKING/detectors/label.py` 의 `LabelDetector` (YOLO11n, `MASKING/models/label_yolo11n_640_synth.onnx`).
     사진을 1024×1024 캔버스 왼쪽 위에 놓고 나머지를 회색 114 로 채워 RGB·0~1 float 로 바꾼 뒤 onnxruntime(CPU, 4스레드)으로 돌린다.
     점수 0.25 이상만 남기고 IoU 0.5 NMS 를 한 다음, 박스를 가로·세로 15%씩 사방으로 넓힌다(`PAD=0.15`). 모델 메타데이터 `coord_scale` 로 좌표를 원래 크기로 되돌린다.
   - 얼굴: `MASKING/detectors/face.py` 의 `FaceDetector` (OpenCV YuNet, 원래 크기 그대로 검사). 점수 0.3, NMS 0.3, 찾은 박스를 중심 기준 2.2배로 키운다.
   - 바코드·QR 라벨: `router/privacy/detectors.py` 의 `CodeDetector`. 코드를 찾으면 그 코드를 품은 라벨 스티커 전체를 찾아 가린다(안전망).
   - 글자 검출기는 넣지 않았다. 현관 사진 화면의 29%까지 가려 택배가 안 보이게 되고, 큰 글씨도 82%만 덮었기 때문이다(`factory.py` 독스트링).
5. **노이즈로 교체**: 각 `Box` 영역을 원본과 무관한 4px 블록 무작위 노이즈로 **덮어쓴다**(더하기 아님). 원본 배열은 바꾸지 않고 사본에 쓴다.
   가린 개수는 `report.counts()`(예: `{'label': 1, 'face': 2}` — 찾은 종류만 들어가는 종류별 개수)로 `p4.mask` trace note 에 남긴다.
6. **인코딩** (`p4.encode`): 마스킹본 `masked` 만 `to_data_url()` 로 JPEG(품질 85) → `data:image/jpeg;base64,...` 로 만든다. 원본 배열은 이 단계에 들어가지 않는다.
   `build_messages()` 가 시스템 프롬프트와 사용자 메시지(텍스트 + `image_url`)를 만든다.
7. **VLM 호출** (`p4.vlm`): `vlm_factory()` 가 처음 부를 때 `OpenRouterLLM(openrouter_key, openrouter_model, reasoning_effort=...)` 을 만들어 캐시하고,
   `chat_json(messages, SCHEMA)` 로 JSON 문자열을 받는다. 키·모델이 없어도 다른 경로는 정상이고 P4 만 거절된다(지연 생성).
8. **게이트** (`p4.gate`): `router/common/llm_gate.gate()` 가 원문을 `RouteOutput` 으로 파싱(JSON·스키마)하고 `handoff=none` 과 공통 검증기를 확인한다.

## 프롬프트 (`prompt.py`, `PROMPT_VERSION = "p4-v3"`)
- 시스템 프롬프트 규칙: ① 알록달록한 노이즈 사각형은 개인정보 보호로 일부러 가린 영역(얼굴·송장)이니 물체로 보지 말고 내용을 추측·언급하지 않는다,
  ② 보이는 것만 근거로 답하고 불확실하면 그렇다고 말한다, ③ 사람이 있는지는 말해도 되지만 누구인지·나이·성별은 말하지 않는다,
  ④ 음성 전사문 오타 안내(`router/common/transcript.TRANSCRIPT_NOTE`, p4-v3 에서 추가), ⑤ 한국어 1~2문장, ⑥ JSON 하나만 출력.
- 사용자 메시지 텍스트: `[카메라] <카메라 이름>\n[가린 영역] 얼굴 N곳, 송장 M곳 (없으면 '없음')\n[사용자 질문] <발화>` + 이미지.
  `kind` 가 `face` 면 '얼굴', `label` 이면 '송장'으로 바꾼다.
- 출력 스키마 `SCHEMA`: `handoff` 는 `"none"` 만, `intent` 는 `"answer"` 만, `speech` 문자열. 세 필드 모두 필수, 다른 필드 금지.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [factory.py](factory.py) | P4 조립 (bootstrap 이 부름) | `load_cameras(config/cameras.yaml)`, `build_detectors()` = [LabelDetector, FaceDetector(MASKING), CodeDetector], VLM 은 리스트 캐시로 첫 호출 때 생성. 모델 파일이 없으면 `_load()` 가 `FileNotFoundError` 를 잡아 `_Missing` 으로 바꾼다 — `_Missing.detect()` 는 호출될 때마다 그 예외를 다시 던진다 |
| [path.py](path.py) | `CloudPrivacyPath.run()` — 고정 순서 실행 | trace 단계 `p4.camera → p4.mask → p4.encode → p4.vlm → p4.gate`, `MAX_SIDE = 1024`, `with RawImageHold` 로 원본 폐기 보장 |
| [prompt.py](prompt.py) | 시스템 프롬프트·메시지·출력 스키마 | OpenAI 호환 메시지(`image_url` 에 data URL), JSON 스키마 `additionalProperties: False` |

## 거절·실패 조건
모든 거절은 `PathRejected` 이고, 마스킹이 끝나기 전 실패에서는 이미지가 밖으로 나가지 않는다(fail-closed).
- 카메라가 없음 → `"사용할 카메라 없음"`. HA 카메라 스냅샷 실패는 `HAError` 로 올라온다.
- 디코드 실패, 축소·검출·채우기 중 **어떤 예외든** → `"마스킹 실패 — 이미지를 보내지 않음: ..."`.
  모델 파일이 없으면 `_Missing` 이 여기서 예외를 던진다. 검출기는 문제가 있으면 빈 목록 대신 예외를 던져야 한다(빈 목록은 "가릴 것 없음"이라 사진이 그대로 나가기 때문, SPEC §2).
  MASKING 검출기는 긴 변이 1024 를 넘거나 BGR uint8 (H,W,3) 이 아니면 `ValueError` 를 던진다.
- VLM 의 `CloudError` (키 없음, 네트워크, 응답 오류) → `"클라우드 VLM 실패: ..."`.
- 게이트 탈락(JSON 파싱 실패, 스키마 위반, handoff≠none, 검증기 오류) → `"VLM 출력 게이트 탈락: ..."`.
- 위 어느 경우든 `with hold:` 를 빠져나가면서 원본 바이트와 등록된 배열이 0 으로 덮인다.

## 검증 상태
- `tests/test_p4_cloud_privacy.py`: 가짜 VLM 으로 끝까지 실행해 **마스킹본만 전송**되는지(보낸 이미지에서 얼굴·코드가 다시 검출되지 않음),
  마스킹 실패 시 전송 없이 거절, VLM 미설정 시 거절, 답변 후·거절 후 원본이 0 으로 덮였는지 확인한다.
- `tests/test_p4_masking.py`: 모델 파일이 없으면 마스킹이 막히는지, `build_detectors()` 가 LabelDetector·FaceDetector 를 쓰는지 확인한다.
- 루빅파이 지연(합성 현관 1024×576, n=10 중앙값, Agent.md §6.12): 운송장 113ms + 얼굴 43ms + 바코드 22ms = 마스킹 합계 208ms.
- 실제 카메라는 보드 CSI 카메라(QmmfCamera/LiveQmmfCamera)로 검증했다(2026-12-07). SPEC §6 합격 기준(얼굴 99%, 누출 사진 1% 이하 등)은 공개 사진 기준으로 미달이며, 실제 사진 603장으로 이어 학습한 결과는 MASKING/models/label_yolo11n_640_ft1202g.md 에 있다.
