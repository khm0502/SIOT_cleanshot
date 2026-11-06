"""P4 검증용 현관 이미지 생성 — 배달원 얼굴 + 송장(QR·바코드·글자)이 붙은 택배 상자.

상태: 검증됨 — eval/p4/images/entry_parcel_sample.jpg 생성
실제 카메라가 없어서 만든 합성 이미지다 (Agent.md 결정 15). 얼굴은 scikit-image 의 NASA 우주비행사 사진(퍼블릭 도메인).
송장 글자는 가짜 개인정보(OpenCV 는 한글을 못 그려서 영문). 결과: eval/p4/images/entry_parcel_sample.jpg
실행: python -m eval.p4.make_sample
"""
from __future__ import annotations

import cv2
import numpy as np

from router.config import EVAL_DIR

IMAGES = EVAL_DIR / "p4" / "images"
EAN13 = "8801234567893"


def _ean13_strip(code: str, module: int = 3, height: int = 90) -> np.ndarray:
    L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
    G = ["0100111", "0110011", "0011011", "0100001", "0011101", "0111001", "0000101", "0010001", "0001001", "0010111"]
    R = ["1110010", "1100110", "1101100", "1000010", "1011100", "1001110", "1010000", "1000100", "1001000", "1110100"]
    parity = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"][int(code[0])]
    bits = "101" + "".join((L if p == "L" else G)[int(c)] for p, c in zip(parity, code[1:7])) + "01010"
    bits += "".join(R[int(c)] for c in code[7:]) + "101"
    row = np.array([0 if b == "1" else 255 for b in "0" * 10 + bits + "0" * 10], np.uint8)
    return cv2.cvtColor(np.repeat(np.repeat(row[None], height, 0), module, 1), cv2.COLOR_GRAY2BGR)


def make() -> np.ndarray:
    img = np.full((720, 1280, 3), (190, 195, 200), np.uint8)
    cv2.rectangle(img, (0, 520), (1280, 720), (120, 130, 140), -1)
    cv2.rectangle(img, (80, 60), (420, 520), (60, 80, 110), -1)
    person = cv2.resize(cv2.imread(str(IMAGES / "astronaut.png")), (300, 300))
    img[120:420, 900:1200] = person
    cv2.rectangle(img, (520, 330), (860, 560), (70, 120, 170), -1)
    cv2.rectangle(img, (560, 350), (830, 540), (245, 245, 245), -1)
    qr = cv2.resize(cv2.QRCodeEncoder.create().encode("CJ 6012-3456-7890"), (90, 90), interpolation=cv2.INTER_NEAREST)
    img[365:455, 575:665] = cv2.cvtColor(qr, cv2.COLOR_GRAY2BGR)
    bar = cv2.resize(_ean13_strip(EAN13), (240, 60), interpolation=cv2.INTER_NEAREST)
    img[465:525, 575:815] = bar
    for i, t in enumerate(["HONG GILDONG", "010-1234-5678", "SEOUL 12-3"]):
        cv2.putText(img, t, (675, 385 + 25 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1)
    return img


if __name__ == "__main__":
    out = IMAGES / "entry_parcel_sample.jpg"
    cv2.imwrite(str(out), make(), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(out)
