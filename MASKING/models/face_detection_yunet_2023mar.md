# 모델 카드: face_detection_yunet_2023mar.onnx — 얼굴 검출기 YuNet (OpenCV 공개)

| 항목 | 내용 |
|---|---|
| 용도 | 얼굴 검출 (`detectors/face.py`) |
| 구조·출처 | YuNet, OpenCV Zoo (github.com/opencv/opencv_zoo, models/face_detection_yunet), 사전학습 그대로 사용 |
| 라이선스 | MIT |
| 학습 데이터 | 원저자 학습 (WIDER FACE 기반으로 알려짐, 확인 필요) |
| 입력·설정 | BGR, 긴 변 1024 이하를 원래 크기로 검사(빠르게 하려면 `side=768/640/512`로 줄여 검사). 점수 0.3, 겹침 제거 0.3, 박스 2.2배 확장, OpenCV 4.14(보드)·5.0(PC), 4스레드 |
| 크기 | 0.2MB |
| 성능 | 공개 얼굴 사진 WIDER FACE 3,226장, 가까운 얼굴(48px 이상) 95.2%. 자세히는 결과보고 2절. 보드 카메라 얼굴 사진 5장 5/5 |
| 처리 시간 | 루빅파이 원래 크기 0.07초, 768px 0.04초, 640px 0.03초, 512px 0.02초 |
| 알려진 약점 | 큰 얼굴도 99%에 못 미침, 점수 기준을 낮추면 잘못 가림 증가 |
| 원자료 | `results/eval/yunet/`, `results/face_eval/yunet_summary.json`, `yunet_side*_summary.json` |
