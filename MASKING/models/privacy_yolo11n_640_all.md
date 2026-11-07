# 모델 카드: privacy_yolo11n_640_all.onnx — 운송장+얼굴 통합 모델 B

| 항목 | 내용 |
|---|---|
| 한 줄 설명 | 통합 모델 A에 얼굴 사진을 4배 넘게(12,876장) 넣어 이어서 학습한 판 |
| 쓰는 코드 | `detectors/privacy.py` (`PrivacyDetector(model_path=...)`) |
| 만든 방법 | 통합 모델 A의 가중치에서 이어서 학습 |
| 학습 사진 | 운송장 1,447장 + WIDER FACE 학습 사진 중 얼굴 있는 12,876장 (학습 사진 중 운송장 비중 10%) |
| 학습 | 640px, 40회, 코랩 A100 약 32분 (`colab/train_face_all.ipynb`, 결과 `colab/all/`) |
| 라이선스 | 모델 AGPL-3.0(Ultralytics). WIDER FACE는 비상업·재배포 금지 |
| 설정 | 통합 모델 A와 같음 |
| 크기 | 10.7MB |
| 성능 | 공개 운송장 34/35(1장 누출). **집 현관 한국 운송장 7장 중 1장만 찾음.** 얼굴은 결과보고 2절 |
| 처리 시간 | 루빅파이 0.15초 |
| 알려진 약점 | 얼굴 사진이 90%라 한국 운송장을 거의 못 찾음 |
| 원자료 | `results/eval/privacy_yolo11n_640_all/`, `results/face_eval/privacy_privacy_yolo11n_640_all_summary.json` |
