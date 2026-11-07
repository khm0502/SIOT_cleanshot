# 모델 카드: privacy_yolo11n_640_rep.onnx — 운송장+얼굴 통합 모델 C

| 항목 | 내용 |
|---|---|
| 한 줄 설명 | 통합 모델 B가 한국 운송장을 못 찾아서, 운송장 사진을 반복해 넣어(비중 10% → 25%) 이어서 학습한 판 |
| 쓰는 코드 | `detectors/privacy.py` (`PrivacyDetector(model_path=...)`) |
| 만든 방법 | 통합 모델 B의 가중치에서 이어서 학습 |
| 학습 사진 | 통합 모델 B와 같은 사진. 운송장 사진 1,447장을 한 바퀴에 3번씩 보게 해, 한 바퀴 17,217장 중 운송장 4,341장(25%) |
| 학습 | 640px, 40회, 코랩 A100 약 44분 (`colab/train_face_rep.ipynb`, 결과 `colab/rep/`) |
| 라이선스 | 모델 AGPL-3.0(Ultralytics). WIDER FACE는 비상업·재배포 금지 |
| 설정 | 통합 모델 A와 같음 |
| 크기 | 10.7MB |
| 성능 | 공개 운송장 35/35. **집 현관 한국 운송장 7장 중 1장만 찾음**(점수 기준을 0.05까지 낮춰도 같음). 얼굴은 결과보고 2절 |
| 처리 시간 | 루빅파이 0.15초 |
| 알려진 약점 | 운송장 비중을 늘려도 한국 운송장 검출이 돌아오지 않음 |
| 원자료 | `results/eval/privacy_yolo11n_640_rep/`, `results/face_eval/privacy_privacy_yolo11n_640_rep_summary.json` |
