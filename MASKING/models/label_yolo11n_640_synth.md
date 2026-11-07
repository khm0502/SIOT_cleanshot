# 모델 카드: label_yolo11n_640_synth.onnx — 운송장 검출기 (우리 학습)

| 항목 | 내용 |
|---|---|
| 용도 | 운송장 스티커 전체 검출 (`detectors/label.py` 기본 모델) |
| 구조·출처 | YOLO11n, Ultralytics 8.4.203, COCO 사전학습 가중치 `yolo11n.pt`에서 미세조정 |
| 라이선스 | 모델·코드 AGPL-3.0 (Ultralytics) |
| 학습 데이터 | 공개 운송장 147장(waybill detect, label-detection, CC BY 4.0, 검수 통과분) + 한국식 가짜 운송장 합성 1,300장 |
| 입력·설정 | BGR, 긴 변 1024 이하. 1024x1024 회색 채움 → 모델 안에서 640 축소. 점수 0.25, 겹침 제거 IoU 0.5, 여유 폭 15%, 4스레드 |
| 학습 | 640, 60 epoch, batch 16, seed 0, RTX 3050 0.27시간 (`training/label/runs/yolo11n_640_synth/`) |
| 크기 | 10.9MB |
| 성능 | 공개 22장 운송장 34/35 가림(사진 누출 1/22), 우리 현관 한국 운송장 6/7, 빈 현관 잘못 가림 0% |
| 처리 시간 | 루빅파이 0.14초 |
| 알려진 약점 | 무늬 가방 위 작은 바코드 스티커, 24px 미만 작은 운송장, 흰 배경 위 흰 운송장 경계 |
| 원자료 | `results/eval/label_yolo11n_640_synth/`, `results/spec_metrics.json`, `results/latency/` |
