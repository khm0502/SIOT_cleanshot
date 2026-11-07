# 모델 카드: privacy_yolo11n_640.onnx — 운송장+얼굴 통합 모델 A

| 항목 | 내용 |
|---|---|
| 한 줄 설명 | 운송장과 얼굴을 모델 하나로 같이 찾는다. 얼굴 사진을 적게(3,000장) 넣어 학습한 첫 판 |
| 쓰는 코드 | `detectors/privacy.py` (`PrivacyDetector(model_path=...)`) |
| 만든 방법 | YOLO11n(Ultralytics 8.4.203)을 COCO 사전학습 가중치 `yolo11n.pt`에서 이어서 학습 |
| 학습 사진 | 운송장 1,447장(공개 147 + 가짜 한국 운송장 합성 1,300) + 공개 얼굴 사진 WIDER FACE 3,000장 |
| 학습 | 640px, 20회, PC RTX 3050 약 27분 (`training/label/runs/yolo11n_640_face_label/`) |
| 라이선스 | 모델 AGPL-3.0(Ultralytics). WIDER FACE는 비상업·재배포 금지(CC BY-NC-ND) |
| 설정 | 운송장 점수 0.25·여유 15%, 얼굴 점수 0.1·박스 2.2배, 4스레드 |
| 크기 | 10.7MB |
| 성능 | 공개 운송장 35/35. 집 현관 한국 운송장 7장 중 4장에서 약하게 찾음. 얼굴은 결과보고 2절 |
| 처리 시간 | 루빅파이 0.15초 |
| 원자료 | `results/eval/privacy_yolo11n_640/`, `results/face_eval/privacy_summary.json` |
