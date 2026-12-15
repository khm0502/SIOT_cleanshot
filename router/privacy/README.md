# router/privacy — 사진 속 개인정보 영역을 찾아 무작위 노이즈로 바꾸고, 원본을 메모리에서 지운다

## 하는 일
P4 경로([router/paths/p4_cloud_privacy](../paths/p4_cloud_privacy/README.md))가 카메라 사진을 클라우드에 보내기 전에 쓰는 로컬 마스킹 부품들이다.
가릴 영역(`Box`)을 표현하고, 바코드·QR 이 붙은 송장 라벨을 찾고, 찾은 영역을 원본과 무관한 노이즈로 **교체**하며,
요청이 끝나면 원본 이미지 바이트와 거기서 나온 배열을 0 으로 덮는다.
운영 P4 의 운송장·얼굴 검출기는 `MASKING/detectors/` 의 학습 모델을 쓰고, 이 폴더의 `CodeDetector` 는 안전망으로 함께 돌아간다.
이 폴더의 `FaceDetector`(YuNet 1.4배)는 기준선으로 남아 있고 테스트에서만 쓴다(운영은 `MASKING/detectors/face.py`, 2.2배).

## 동작 원리
`PrivacyMasker.mask(img)` 한 번의 흐름은 다음과 같다. 입력은 긴 변 1024 이하로 줄인 BGR uint8 배열 `(H, W, 3)` 이다.

1. **검출**: 등록된 검출기마다 `detect(img)` 를 불러 `Box(x, y, w, h, kind, score)` 목록을 이어 붙인다. 검출기가 예외를 던지면 잡지 않고 그대로 올린다 → P4 는 이미지를 보내지 않는다.
2. **사본 생성**: `out = img.copy()` — 원본 배열은 바꾸지 않는다.
3. **교체**: 각 박스 영역 `out[y:y+h, x:x+w]` 를 `noise_patch(h, w)` 로 통째로 덮어쓴다.
4. **보고**: `MaskReport(boxes)` 를 함께 돌려주고, `counts()` 는 `Counter` 로 `{'face': 2, 'label': 1}` 같은 종류별 개수를 만든다.

### CodeDetector — 코드를 찾고 그 코드를 품은 라벨 전체를 찾는다
1. `codes(img)`: `cv2.QRCodeDetectorAruco().detectMulti` 로 QR 을, `cv2.barcode.BarcodeDetector().detect` 로 1D 바코드를 찾는다.
   ArUco 기반 QR 검출기를 쓰는 이유는 OpenCV 5.0 기본 `QRCodeDetector.detectMulti` 가 실패했기 때문이다(2026-11-06 확인).
   각 검출의 꼭짓점들을 `Box.from_points()` 로 감싸는 사각형(최소·최대 x, y)으로 바꾸고 `kind="code"` 를 붙인다.
2. `detect(img)`: 코드 박스마다 `label_box(img, code)` 로 라벨 박스(`kind="label"`)를 구하고, `dict.fromkeys` 로 같은 박스를 한 번만 남긴다.

### label_region.label_box — "종이 밝기" 방법
코드 주변의 이름·주소·전화번호는 라벨마다 위치가 달라서, 코드를 대칭으로 넓히는 방식은 글자를 놓쳤다(2026-11-06).
그래서 "코드의 흰 칸 = 라벨 종이 색"이라는 점을 이용한다.
1. **탐색 범위(ROI)**: 코드 박스를 중심 기준 `ROI_SCALE = 6.0` 배로 넓혀 이미지 경계로 자른다.
2. **종이 밝기 재기** (`_paper_level`): 코드 영역을 그레이스케일로 바꿔 밝기 90 백분위값을 종이 밝기로 본다.
3. **밝은 영역 이진화** (`_bright_regions`): ROI 그레이스케일에서 `종이 밝기 − PAPER_MARGIN(30)` 이상인 화소만 255 로 둔다.
   (고정 임계값은 배경 벽까지 잡았고, ROI Otsu 는 벽+라벨을 한 덩어리로 잡아 상자 전체를 가렸다 — 2026-11-06 확인)
4. **글자 구멍 메우기**: `k × k` 사각 커널(`k = max(5, min(코드 w, h) // 3)`)로 닫힘(MORPH_CLOSE) 연산을 한 뒤 바깥 외곽선(`RETR_EXTERNAL`)의 감싸는 사각형을 구한다.
5. **라벨 고르기**: 코드 중심을 포함하고, 넓이가 코드보다 크고 ROI 의 90% 보다 작은 사각형 중 **가장 작은 것**을 라벨로 본다. 그 박스를 `PAD = 1.06` 배로 조금 넓힌다.
6. **못 찾으면**: 코드 박스를 `FALLBACK_SCALE = 3.0` 배로 넓혀 라벨로 가린다(덜 가리는 것보다 더 가리는 쪽).

### fill.noise_patch — 왜 "더하기"가 아니라 "교체"인가
- 원본 위에 노이즈를 더하거나 흐림·모자이크를 쓰면 노이즈 제거 등으로 원본이 일부 복원될 수 있다. 그래서 영역 화소를 원본과 상관없는 값으로 **바꿔 넣는다**(2026-11-06 결정).
- 만드는 법: `rng.integers(0, 256)` 로 `(ceil(h/4), ceil(w/4), 3)` 크기 uint8 난수를 뽑고, `np.repeat` 로 가로·세로 4배 늘려 `[:h, :w]` 로 자른다(`BLOCK = 4`).
  화소 단위 노이즈는 JPEG 압축에서 뭉개져 다른 무늬처럼 보일 수 있어서 4px 블록으로 만든다.
- 난수는 호출마다 `np.random.default_rng()` 로 새로 뽑고 원본 화소에서 유도하지 않는다.

### boxes.Box.expand — 중심 유지 확장
중심 `(x + w/2, y + h/2)` 를 유지한 채 너비를 `sx` 배, 높이를 `sy` 배로 키우고, 좌표를 반올림한 뒤 `0 ~ 이미지 너비/높이` 로 자른다.
얼굴은 머리카락·윤곽까지, 송장은 코드 주변의 글자까지 덮으려고 키운다. `Box` 는 `frozen` dataclass 라 해시 가능하다(중복 제거에 사용).

### retention.RawImageHold — 원본 0 덮어쓰기
1. 생성 시 카메라가 준 불변 `bytes` 를 가변 `bytearray` 로 복사해 `buffer` 에 둔다(P4 는 원래 `bytes` 참조를 바로 `del` 한다).
2. `keep(arr)` 로 원본에서 나온 배열(디코드본, 축소본, 마스킹본)을 등록하고 그 배열을 그대로 돌려준다.
3. `with` 블록이 끝나면(정상 종료·예외 모두) `discard()` 가 `buffer[:] = bytes(len(buffer))` 로 버퍼를 0 으로 덮고, 등록된 배열마다 `fill(0)` 한 뒤 목록을 비우고 `discarded = True` 로 표시한다.
4. 카메라가 처음 준 불변 `bytes` 사본은 덮어쓸 수 없어 참조만 끊는다(GC 에 맡김). 원본은 처음부터 디스크·요청 로그·trace 에 쓰지 않는다.

## 파일
| 파일 | 역할 | 구현 방식 |
|---|---|---|
| [boxes.py](boxes.py) | 가릴 영역 `Box` 와 확장 | `expand(sx, sy, shape)`, `from_points(pts, kind)` |
| [detectors.py](detectors.py) | 얼굴(기준선)·코드 라벨 검출 | `FaceDetector`: `cv2.FaceDetectorYN`, 점수 0.6, `FACE_SCALE = 1.4`. `CodeDetector`: ArUco QR + 바코드 → `label_box` |
| [label_region.py](label_region.py) | 코드를 품은 라벨 스티커 경계 찾기 | 종이 밝기(90 백분위 − 30) 이진화 → 닫힘 → 외곽선 → 최소 포함 사각형, 실패 시 3배 |
| [fill.py](fill.py) | 노이즈 패치 생성 | 4px 블록 균등 난수 uint8, 매번 새 난수 |
| [masker.py](masker.py) | 검출 → 사본에 교체 → 보고 | `PrivacyMasker`, `MaskReport.counts()`, 예외는 그대로 전파 |
| [retention.py](retention.py) | 원본 이미지 폐기 | `RawImageHold` 컨텍스트 매니저, 0 덮어쓰기 |

## 거절·실패 조건
- 검출기 예외는 `PrivacyMasker` 가 삼키지 않는다. 빈 목록은 "가릴 것 없음"이라 사진이 그대로 나가므로, 실패를 빈 목록으로 바꾸면 안 된다.
- 라벨 경계를 못 찾는 것은 실패가 아니다. 코드 주변 3배를 가리는 쪽으로 넘어간다.
- 한계: 코드 없이 글자만 있는 라벨, 손글씨 주소는 `CodeDetector` 가 못 잡는다(운영에서는 MASKING 의 YOLO 운송장 검출기가 이를 맡는다).

## 검증 상태
- 검증됨: `fill`, `masker`, `boxes`, `retention` — `tests/test_p4_privacy.py`(노이즈가 블록 단위·매번 다름·크기 맞음, 실제 사진의 얼굴이 가려진 뒤 다시 검출되지 않음, 라벨은 가려지고 택배 상자는 보임, 박스 확장),
  `tests/test_p4_cloud_privacy.py`(보낸 이미지에서 얼굴·코드 재검출 없음, 답변 후·거절 후 원본 0 덮어쓰기).
- 안전망: `detectors.py` 의 `CodeDetector` 와 `label_region.py` 는 운영 P4 에서 바코드·QR 라벨 안전망으로 쓴다. 운송장·얼굴 검출은 [MASKING/](../../MASKING/) 검출기가 맡는다.
- 루빅파이 지연(Agent.md §6.12): 바코드·QR 라벨 검출 22ms(합성 현관 1024×576, n=10 중앙값).
