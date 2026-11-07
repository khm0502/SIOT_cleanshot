# 모델 카드: text_ppocrv4_det.onnx — 글자 검출기 PP-OCRv4 (바이두 PaddleOCR 공개, 이전에 쓰던 것)

| 항목 | 내용 |
|---|---|
| 용도 | 글자가 있는 영역 검출, 글자는 읽지 않음 (`detectors/text.py`) |
| 구조·출처 | PP-OCRv4 모바일 검출(DBNet 계열), PaddleOCR 공식 모델을 RapidOCR이 onnx로 변환한 것 (Hugging Face SWHL/RapidOCR, PP-OCRv4/ch_PP-OCRv4_det_infer.onnx), 사전학습 그대로 사용 |
| 라이선스 | Apache-2.0 |
| 학습 데이터 | 원저자 학습 (중국어·영어 위주) |
| 입력·설정 | BGR → 긴 변 640(기본) 또는 480px로 줄여 검사, 글자 픽셀 기준 0.3, 영역 점수 0.6, 글자 높이만큼 사방으로 넓힘, 4스레드 |
| 크기 | 4.7MB |
| 성능 | COCO-Text 손글씨 사진 389장, 큰 글씨(48px 이상): 480px 140/310(45.2%), 640px 151/310(48.7%). 자세히는 결과보고 3절 |
| 처리 시간 | 루빅파이 480px 0.09초, 640px 0.16초 |
| 알려진 약점 | 바코드는 못 찾음, 운송장과 무관한 인쇄 글자도 가림 |
| 원자료 | `results/eval/text_cocotext/text_ppocrv4_det_val/`, `results/latency/board_grid_20261107.jsonl` |
