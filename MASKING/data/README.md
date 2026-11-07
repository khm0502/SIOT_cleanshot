# MASKING 학습 데이터 (1024x1024)

> 2026-11-07 · 정동채 · SPEC.md §4 데이터셋
> 원본 사진과 변환본은 git에 올리지 않는다 (SPEC §4.2)

## 1. 현황

| 대상 | 데이터 | 장수 | 박스 | 위치 |
|---|---|---|---|---|
| 운송장 `label` | Roboflow 2종에서 검수 통과분 | train 147 / valid 22 / test 3 (합 172) | 249 | `data/train_1024/label/` |
| 얼굴 `face` | WIDER FACE | train 12,880 / val 3,226 (합 16,106) | 199,128 | `data/processed_1024/wider_face/` |
| 얼굴 (우리 카메라) | 보드 촬영 원본 4608x2592 | 5 | 없음 | `data/raw/faces/` |
| 운송장 합성 (학습만) | 가짜 한국 운송장을 복도 장면 900장 + 실제 train 사진 400장에 붙임 | 1,300 | 2,063 | `data/train_1024/label_synth/` |
| 운송장+얼굴 통합 학습 목록 (통합 모델 A) | 운송장 1,447장 + WIDER train 3,000장 | 4,447 | - | `data/train_1024/face_label/` |
| 운송장+얼굴 통합 학습 목록 (통합 모델 B·C) | 운송장 1,447장 + WIDER train 얼굴 있는 사진 전부 12,876장 | 14,323 | - | `data/train_1024/face_label_all/`, 640 사본 `data/train_640/` |
| 글자 (COCO-Text v1.4) | 일상 사진 속 글자 위치. 손글씨 있는 사진만 받음(학습용 1,786 + 검증용 389) | 2,175 | 손글씨 단어 6,816 | `data/raw/public/coco_text/` |
| 실제 현관 (평가만) | 직접 촬영 | 7 | 없음 | `data/raw/home/` |
| 공개 현관 택배 (평가만) | package at front door (Roboflow, MIT) valid+test | 70 | 상자 93 | `data/raw/public/package/pafd/` |

- 합성: `training/label/synth/make_synth.py --scenes 900 --pastes 400 --bags 0 --seed 0 --v1`
- 통합 목록: `training/prepare/wider_to_yolo.py --train-faces 3000` (A), `--train-faces 20000 --out face_label_all` (B·C)
- 640 사본과 코랩용 압축: `training/prepare/make_640.py face_label_all`, `training/prepare/make_colab_zip.py face_label_all`
- 글자 학습 사진 10,000장은 코랩 노트북(`colab/train_text.ipynb`)이 COCO 서버에서 직접 받는다(PC에는 없음)
- 평가 22장 목록: `data/manifests/label_eval_22.txt`, 라벨링 기준: `data/annotation_guide.md`

- 모든 사진은 1024x1024다. 긴 변이 1024보다 크면 비율을 유지해 줄이고(작으면 그대로) 오른쪽·아래를 회색(114)으로 채운다. 채운 부분을 잘라내면 파이프라인과 같은 "긴 변 1024" 사진이 된다.
- 라벨은 COCO(`annotations.json`)와 YOLO(`labels/*.txt`, `data.yaml`)를 함께 둔다. 사진별 원래 크기·배율은 `annotations.json`의 `orig_width`, `orig_height`, `scale`.
- 운송장 클래스는 `label` 하나다. 원본의 조각 박스(바코드·QR·주소·우편번호)는 버리고 운송장 전체 박스만 남겼다.

## 2. 출처·라이선스

| 데이터 | 라이선스 | 비고 |
|---|---|---|
| [WIDER FACE](http://shuoyang1213.me/WIDERFACE/) train·val | CC BY-NC-ND | 비상업. 변환본 외부 배포 금지. test는 정답 비공개라 안 받음 |
| [COCO-Text v1.4](https://vision.cornell.edu/se3/coco-text-2/) | 정답 CC BY 4.0, 사진 COCO 2014(Flickr 이용 조건) | 정답 파일 s3.amazonaws.com/cocotext, 사진 images.cocodataset.org에서 필요한 것만 받음 |
| [waybill detect](https://universe.roboflow.com/waybill/waybill-detect) v1 | CC BY 4.0 | 중국 택배 분류장, 위에서 찍은 흑백 사진 |
| [label-detection](https://universe.roboflow.com/tim-4ijf0/label-detection-civy2) v1 | CC BY 4.0 | 호주 택배 근접 사진, 좌우 반전 복사본 다수 |

## 3. 운송장 검수 결과

363장 전체를 Claude가 한 장씩 보고 분류, 사용자가 다시 확인(1장 정정).

| 데이터 | C 사용 | M 제외 | P 제외 |
|---|---|---|---|
| waybill detect (199) | 70 | 129 | - |
| label-detection (164) | 102 | 34 | 28 |

- **C 완전**: 보이는 운송장 모두에 운송장 전체 박스가 있음 → 사용
- **M 정답 빠짐**: 박스가 없는 운송장이 있음(가장자리에 잘림·작음·가려짐 포함) → 제외
- **P 조각만**: 운송장 전체 박스 없이 조각에만 박스 → 제외

사진별 판정·이유: `data/manifests/*_review.tsv`, 사용 목록: `data/manifests/*_keep.txt`.
M이 많은 이유는 원래 라벨러가 잘 보이는 운송장만 그렸기 때문이다. 정답 없는 운송장으로 학습하면 "가장자리·작은 운송장은 운송장이 아니다"를 배우므로 뺐다.

## 4. 다시 만드는 방법

PC Python 3.15 + Pillow(`pip install --user pillow`). 스크립트는 `training/prepare/`.

| 순서 | 명령 | 결과 |
|---|---|---|
| ① 얼굴 변환 | `python training/prepare/convert_wider.py data/raw/public/wider_face data/processed_1024/wider_face` | `processed_1024/wider_face/{train,val}` |
| ② 운송장 변환 | `python training/prepare/convert_coco.py "data/raw/public/waybill/waybill detect.v1i.coco" "data/processed_1024/waybill/waybill detect"` (label-detection도 같은 방식) | `processed_1024/waybill/<이름>/{train,valid,test}` |
| ③ 검수 통과분만 모으기 | `python training/prepare/build_label_set.py data/train_1024/label --source "data/processed_1024/waybill/waybill detect" data/manifests/waybill_detect_keep.txt wd --source data/processed_1024/waybill/label-detection data/manifests/label_detection_keep.txt ld` | `train_1024/label/` |

- 경로는 `MASKING/` 기준. `--limit N`(①②)은 앞 N장만 변환(시험용).
- 크기를 바꾸려면 `letterbox.py`의 `SIZE`만 고친 뒤 ①~③을 다시 돌린다. 검수 목록은 파일 이름 기준이라 그대로 쓸 수 있다.
- 원본은 `data/raw/public/`에 압축 푼 상태로 있다.

## 5. 한계

- **한국 운송장 실제 사진은 집 현관 7장뿐.** 집에 있는 택배 상자가 한정돼 SPEC §4.5 규모(운송장 300장 등)를 채울 수 없음. 김현민이 인터넷에서 한국 택배 사진을 찾아 보내 주기로 함(11/6).
- **운송장 test 3장**이라 평가에 못 쓴다. SPEC §4.5대로 실제 현관 사진으로 평가해야 한다.
- 공개 운송장 사진은 분류장·근접 사진이라 현관 카메라 각도·거리와 다르다.
- 좌우 반전 복사본은 Roboflow가 다른 이름으로 저장해, 파일 이름만으로는 split 간 중복을 완전히 확인하지 못했다.
- WIDER FACE 정답 2개는 원본부터 사진 밖·너비 0 박스다(train `54_Rescue_rescuepeople_54_29.jpg`, val `39_Ice_Skating_iceskiing_39_583.jpg`). 학습 전에 거를 것.
- 얼굴 데이터는 공식 벤치마크라 따로 검수하지 않았다.
- M 판정 162장은 1차 모델로 빠진 운송장을 찾아 확인한 뒤 되살릴 수 있다(2차).
