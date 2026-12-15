# MASKING/ — P4 개인정보 마스킹 검출기 (팀원 정동채 작업 폴더)

## 하는 일

P4(CLOUD_PRIVACY) 경로는 현관 카메라 사진을 클라우드 VLM 에 보내기 전에 얼굴·운송장·개인정보 글자를 무작위 노이즈로 바꾼다. 이 폴더는 그중 **"가릴 영역을 찾는" 검출기**와 그 학습·평가 코드를 담고 있다. 카메라 연결, 축소, 노이즈로 가리기, 전송은 Router(`router/privacy/`, `router/paths/p4_cloud_privacy/`)가 한다.

먼저 읽을 문서:
- [`SPEC.md`](SPEC.md) — 검출기 명세(입력·출력 규격 §7, 합격 기준 §6, 데이터·폴더 규칙).
- [`결과보고.md`](결과보고.md) — 2026-11-07 결과 보고(검출기별 수치, 조합별 처리 시간, 남은 일, 다시 돌리는 방법).

## 동작 원리

### 검출기 규격 (SPEC §7)
- 입력: 긴 변이 **1024px 이하로 이미 축소된** BGR `uint8 (H, W, 3)` 사진. 1024 를 넘거나 형식이 틀리면 `ValueError`.
- 출력: `detect(img) -> list[Box]`, `Box(x, y, w, h, kind, score)`, `kind` 는 `label` / `face` / `text`. 좌표는 사진 안으로 자른 정수.
- 여유 폭(박스를 넓히는 것)은 검출기 안에서 한다. 모델 파일이 없으면 `FileNotFoundError` 를 던진다(빈 목록을 돌려 마스킹 없이 사진이 나가는 일을 막기 위해).
- 추론은 onnxruntime·OpenCV·numpy 만 쓴다(학습 라이브러리 import 금지). `router.privacy.boxes.Box` 가 있으면 그것을, 없으면 같은 모양의 namedtuple 을 쓴다.

### 검출기별 처리 순서 (`detectors/*.py` 머리 주석과 코드)

| 파일 | 처리 순서 |
|---|---|
| [`detectors/label.py`](detectors/label.py) `LabelDetector` (D1 운송장) | ① 1024×1024 회색(114) 캔버스 왼쪽 위에 사진을 놓는다(오른쪽·아래 채움, 학습 때와 같음). ② BGR→RGB, `/255`, `[1,3,1024,1024]` 로 onnxruntime 실행. 모델 `label_yolo11n_640_ft1202g.onnx`(2026-12-02 반영, 이전 `label_yolo11n_640_synth.onnx`, 모델 카드 `models/label_yolo11n_640_ft1202g.md`)는 **onnx 안 앞단에 Resize(1024→640)** 가 붙어 있다(`training/label/add_resize.py`). ③ 출력 `[1,5,8400]`(cx, cy, w, h, 점수)에서 점수 ≥ `CONF=0.25` 만 남기고, 좌표에 메타데이터 `coord_scale`(=1024/640=1.6)을 곱해 1024 좌표로 되돌린다. ④ 자체 NMS(`IOU=0.5`). ⑤ 박스를 가로·세로 각 `PAD=15%` 씩 사방으로 넓혀 사진 안으로 자른다. 4스레드 |
| [`detectors/face.py`](detectors/face.py) `FaceDetector` (D2 얼굴) | OpenCV `FaceDetectorYN`(YuNet `face_detection_yunet_2023mar.onnx`, opencv_zoo, MIT, `CONF=0.3`, `NMS=0.3`). 기본은 사진을 **원래 크기 그대로** 검사한다(`side` 를 주면 긴 변을 그 값으로 줄여 빠르게 검사하고 좌표를 되돌림). 찾은 박스를 중심 기준 `SCALE=2.2` 배로 키워 사진 안으로 자른다. 모델 파일을 바이트로 읽어 넘긴다(윈도우 한글 경로 문제) |
| [`detectors/privacy.py`](detectors/privacy.py) `PrivacyDetector` (D1+D2 통합) | YOLO11n 하나(클래스 0 `label`, 1 `face`, 출력 `[1,6,8400]`)를 label.py 와 같은 방식(1024 회색 채움, 모델 안에서 640 축소)으로 돌린다. 클래스마다 점수 기준(`label 0.25`, `face 0.1`)과 여유 폭(`label 15%`, `face 60%`)을 따로 둔다. 모델은 `privacy_yolo11n_640{,_all,_rep}.onnx`(통합 모델 A/B/C) |
| [`detectors/text.py`](detectors/text.py) `TextDetector` (D3 글자, PP-OCRv4) | PaddleOCR PP-OCRv4 모바일 검출 모델(DBNet, RapidOCR onnx 변환본, Apache-2.0). ① 긴 변을 `SIDE=640` 으로 줄이고 가로·세로를 32의 배수로 맞춘다. ② ImageNet 평균·표준편차로 정규화해 글자 확률 지도를 얻는다. ③ 확률 > `BIN=0.3` 을 이진화해 8-연결 영역으로 나누고, 짧은 변 < `MIN_SIDE=4` 이거나 영역 평균 점수 < `BOX=0.6` 이면 버린다. ④ 외곽 사각형을 원래 좌표로 되돌리고 **글자 높이 × `PAD=1.0`** 만큼 사방으로 넓힌다(DBNet 은 글자 영역을 줄여 내놓기 때문). 글자를 읽지는 않는다 |
| [`detectors/text_yolo.py`](detectors/text_yolo.py) `TextYoloDetector` (D3 글자, 우리 학습) | COCO-Text 로 글자 한 클래스만 학습한 YOLO11n(`text_yolo11n_640.onnx`). `LabelDetector` 를 상속해 같은 방식으로 돌리고(`CONF=0.1`, 자체 여유 폭 0), 글자 박스가 가로로 길고 얇아서 **박스 높이 × `PAD=0.5`** 를 사방에 똑같이 붙인다. 현관 사진을 많이 가려 운영에는 넣지 않았다 |

### Router 가 실제로 쓰는 구성
[`../router/paths/p4_cloud_privacy/factory.py`](../router/paths/p4_cloud_privacy/factory.py) `build_detectors()` 는 결과보고의 **구성 ①** 을 바탕으로, 운송장 모델만 실제 사진 학습본으로 바꿔 쓴다(2026-12-02).
1. `LabelDetector(MASKING/models/label_yolo11n_640_ft1202g.onnx)` — 실제 택배 사진 603장으로 이어 학습. 가림 여유 폭 가로·세로 1.17배(12/08).
2. `FaceDetector(MASKING/models/face_detection_yunet_2023mar.onnx)` — 원래 크기, 박스 2.0배(12/08).
3. `router/privacy/detectors.py` 의 `CodeDetector` — 기존 QR·바코드 라벨 검출기(안전망, 비용 거의 없음).

글자 검출기는 넣지 않았다. factory docstring 에 따르면 현관 사진의 29 % 까지 가려 택배가 안 보이고, 큰 글씨도 82 % 만 덮었기 때문이다. 모델 파일이 없으면 `_Missing` 이 검출 단계에서 예외를 던져 P4 가 거절된다. (결과보고 §6 의 "factory.py 연결 못 함"은 그 뒤 연결되어 지금은 맞지 않는다.)

## 파일

| 경로 | 역할 | 구현 방식 |
|---|---|---|
| `detectors/` | 검출기 5개(위 표) | onnxruntime / OpenCV |
| `models/*.onnx`, `models/*.md` | 모델 8개와 모델 카드(용도·학습 데이터·라이선스·수치) | onnx 는 git 제외, `.md` 카드만 git 에 있음. `models/pt/` 는 우리가 학습한 5개의 원본 가중치 |
| `training/label/` | 운송장 학습(`train.py`, ultralytics YOLO nano), 예측(`predict.py`), onnx 앞에 Resize 붙이기(`add_resize.py`), 합성 데이터(`synth/`: 가짜 한국 운송장을 복도 장면·실제 사진에 붙이고 밝기·흐림·잡음·JPEG 로 흔듦) | 학습은 PC/코랩 |
| `training/prepare/` | 학습 데이터 변환(`convert_coco.py`, `convert_wider.py`, `wider_to_yolo.py`), 640 축소(`make_640.py`, `letterbox.py`), 운송장 세트 구성(`build_label_set.py`), 코랩용 압축(`make_colab_zip.py`) | |
| `training/parcel/` | 실제 택배 사진 기반 운송장·택배 검출기(YOLO11n-OBB) 학습: 사진 정리(`prep_real.py`), 정답 정리·보정(`draw_ann.py`, `refine_labels.py`, `label_tiles.py`), 운송장 잘라 펴기(`crop_labels.py`), 합성 데이터(`synth_parcel.py`), 데이터셋 구성(`build_dataset.py`), 코랩 학습 노트북(`train_parcel_obb.ipynb`) | 사진·정답 파일은 git 제외 |
| `tools/label_editor/` | 운송장·택배 네 꼭짓점 정답을 고치는 로컬 웹 화면(`server.py` + `index.html`, 127.0.0.1 에서만 열림) | |
| `colab/` | 코랩 학습 노트북 3개(`train_face_all`, `train_face_rep`, `train_text`) | |
| `evaluation/` | SPEC §5·§6 지표 계산(`metrics.py`: 정답·검출을 1024 마스크로 그려 덮음률·누출 계산), 세트별 평가(`eval_sets.py`, `eval_face_wider.py`, `eval_text*.py`, `eval_new_privacy.py`), 지연(`latency.py`, `bench_*_board.py`), 누출 사진(`leak_gallery.py`, `leak_lists.py`) | |
| `data/` | `README.md`(데이터 현황·출처·라이선스), `annotation_guide.md`(라벨링 기준), `manifests/`(평가 22장 목록, 검수 결과 목록) | 원본·변환 사진은 git 제외 |
| `tests/` | 검출기 규격(`test_detectors.py`), 실제로 찾는지·학습 라이브러리 import 여부(`test_detectors_find.py`), 지표(`test_metrics.py`) | 루트 `pytest` 대상(`tests/`)이 아니라 따로 실행 |
| `results/` | 평가 결과(json/jsonl)와 전후 사진 | **사진(`*.jpg`, `*.png`)은 git 제외**: WIDER FACE 재배포 금지, 집 현관 사진에 실제 이름·주소(`.gitignore`, 결과보고 §9) |
| `MASKING.zip`, `eval_set.zip`, `requirements.txt` | 전달용 압축, 평가 세트 압축, 의존성 | |

## 실행 방법

```bash
cd MASKING/tests && python test_detectors.py && python test_detectors_find.py && python test_metrics.py
python evaluation/eval_sets.py label            # MASKING/ 에서. 그 밖의 명령은 결과보고.md §8
.venv/bin/python -m pytest tests/test_p4_masking.py   # 저장소 루트: Router 연결 확인
```

## 검증 상태

- 결과보고(2026-11-07, 공개 사진 기준 출발점 수치): **SPEC §6 합격 기준은 어떤 구성으로도 맞추지 못했다.** 가까운 얼굴 98 % 덮음 95.5 %(목표 99 %), 큰 글씨 81.6 %, 얼굴 누출 사진 27.7 %(YuNet, 목표 1 % 이하). 처리 시간은 글자 검출기를 빼면 0.15–0.198초, 붙이면 0.27초 이상(목표 0.2초).
- Router 연결: `tests/test_p4_masking.py` 가 2026-11-07 루빅파이에서 확인됐다. Agent.md §9.3.1 에 따르면 새 운송장 검출기가 합성 현관 이미지의 상자 앞면을 거의 덮어 VLM 이 "택배 있음"이라고 답한 것이 9회 중 1회였다. 이후 실제 사진 학습(ft1202g)으로 새 실제 사진에서 상자가 보이는 비율이 0.62에서 0.78로 올랐고, 12/08에 가림 여유 폭도 줄였다.
- 이 보고는 공개 사진 기준이다. 실제 사진 603장으로 이어 학습한 결과는 [models/label_yolo11n_640_ft1202g.md](models/label_yolo11n_640_ft1202g.md)에 있다.
