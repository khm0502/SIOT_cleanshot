# 모델 카드: text_ppocrv5_det.onnx — 글자 검출기 PP-OCRv5 (바이두 PaddleOCR 공개)

| 항목 | 내용 |
|---|---|
| 한 줄 설명 | 사진에서 글자가 있는 곳을 찾는 공개 모델. 글자를 읽지는 않음. PP-OCRv4의 다음 판 |
| 쓰는 코드 | `detectors/text.py` (`TextDetector(model_path=models/text_ppocrv5_det.onnx, side=480 또는 640)`) |
| 출처 | Hugging Face `PaddlePaddle/PP-OCRv5_mobile_det_onnx`의 `inference.onnx` (SHA-256 a4319856…e61d 일치 확인). 학습하지 않고 그대로 씀 |
| 라이선스 | Apache-2.0 |
| 설정 | 사진을 긴 변 480 또는 640px로 줄여 검사, 글자 픽셀 기준 0.3, 영역 점수 0.6, 글자 높이만큼 사방으로 넓힘, 4스레드 |
| 크기 | 4.8MB |
| 성능 | COCO-Text 손글씨 사진 389장, 큰 글씨(48px 이상): 480px 159/310(51.3%), 640px 167/310(53.9%). 자세히는 결과보고 3절 |
| 처리 시간 | 루빅파이 480px 0.09초, 640px 0.16초 |
| 원자료 | `results/eval/text_cocotext/text_ppocrv5_det_val/`, `results/latency/board_grid_20261107.jsonl` |
