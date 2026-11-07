# 모델 카드: text_yolo11n_640.onnx — 글자 검출기 (우리 학습)

| 항목 | 내용 |
|---|---|
| 한 줄 설명 | 글자가 있는 곳만 찾도록 우리가 학습한 모델. 글자를 읽지는 않음 |
| 쓰는 코드 | `detectors/text_yolo.py` (`TextYoloDetector`) |
| 만든 방법 | YOLO11n(Ultralytics 8.4.203)을 COCO 사전학습 `yolo11n.pt`에서 학습, 찾는 것은 "글자" 한 가지 |
| 학습 사진 | COCO-Text v1.4 학습용 사진 중 글자 있는 사진 10,000장(손글씨 있는 1,786장 전부 + 나머지 무작위). 인쇄·손글씨 글자 모두 정답으로 씀 |
| 학습 | 640px, 30회, 코랩 A100 약 17분 (`colab/train_text.ipynb`) |
| 라이선스 | 모델 AGPL-3.0(Ultralytics). COCO-Text 정답 CC BY 4.0, 사진은 COCO 2014(Flickr 이용 조건) |
| 설정 | 점수 0.1, 글자 박스 높이의 50%만큼 사방으로 넓힘, 4스레드 |
| 크기 | 10.7MB |
| 성능 | COCO-Text 손글씨 사진 389장(학습에 안 쓴 사진), 큰 글씨(48px 이상) 253/310(81.6%). 자세히는 결과보고 3절 |
| 처리 시간 | 루빅파이 0.16초 |
| 알려진 약점 | 넓게 가리는 편. 집 현관 사진 1장에서 화면의 29%를 가림. 사람·운송장 없는 빈 현관은 1.8% |
| 원자료 | `results/eval/text_cocotext/text_yolo11n_640_val/`, `results/latency/board_grid_20261107.jsonl` |
