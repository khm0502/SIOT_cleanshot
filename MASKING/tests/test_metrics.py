# evaluation/metrics.py 단위 테스트: 덮음률·누출 판정·크기 구간·택배 가시성·과잉 가림·ambiguous 제외. 실행: python -m pytest MASKING/tests 또는 python MASKING/tests/test_metrics.py. 상태: 검증됨
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
from metrics import score_image, size_bin

W, H = 200, 100


def region(kind, bbox, **extra):
    return {"kind": kind, "bbox": bbox, **extra}


def test_full_cover_no_leak():
    r = score_image([region("label", [10, 10, 50, 50])], [[0, 0, 100, 100]], W, H)
    assert r["regions"][0]["coverage"] == 1.0 and not r["leak"]


def test_half_cover_leaks():
    r = score_image([region("face", [10, 10, 40, 40])], [[10, 10, 20, 40]], W, H)
    assert abs(r["regions"][0]["coverage"] - 0.5) < 0.03 and r["leak"]


def test_union_of_boxes_counts():
    r = score_image([region("face", [0, 0, 40, 40])], [[0, 0, 20, 40], [20, 0, 20, 40]], W, H)
    assert r["regions"][0]["coverage"] == 1.0


def test_polygon_region():
    tri = region("label", [0, 0, 40, 40], segmentation=[[0, 0, 40, 0, 0, 40]])
    r = score_image([tri], [[0, 0, 40, 40]], W, H)
    assert r["regions"][0]["coverage"] == 1.0


def test_size_bins():
    assert size_bin([0, 0, 10, 23]) == "<24" and size_bin([0, 0, 24, 5]) == "24-48" and size_bin([0, 0, 48, 1]) == ">=48"


def test_over_mask_only_without_private():
    r = score_image([], [[0, 0, 100, 100]], W, H)
    assert abs(r["over_mask"] - 0.5) < 0.01 and not r["leak"]
    assert score_image([region("face", [0, 0, 5, 5])], [], W, H)["over_mask"] is None


def test_visibility_excludes_label():
    regions = [region("parcel", [0, 0, 100, 100]), region("label", [0, 0, 50, 100])]
    r = score_image(regions, [[0, 0, 50, 100]], W, H)
    assert abs(r["visibility"] - 1.0) < 0.01
    r = score_image(regions, [[0, 0, 75, 100]], W, H)
    assert abs(r["visibility"] - 0.5) < 0.02


def test_ambiguous_not_image_leak():
    r = score_image([region("face", [0, 0, 10, 10], ambiguous=True)], [], W, H)
    assert r["regions"][0]["leak"] and not r["leak"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
