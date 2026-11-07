# 사진을 1024x1024로 맞추고 라벨 좌표를 같은 비율로 바꾸는 공통 함수. 긴 변이 1024보다 크면 비율을 유지해 줄이고(작으면 그대로), 오른쪽·아래를 회색(114)으로 채운다. 채운 곳을 잘라내면 파이프라인과 같은 "긴 변 1024" 사진이 된다. 상태: 작업중
from pathlib import Path

from PIL import Image

SIZE = 1024
PAD = (114, 114, 114)
QUALITY = 95


def scale_for(width, height):
    return min(1.0, SIZE / max(width, height))


def letterbox(src: Path, dst: Path, expect=None):
    image = Image.open(src)
    image.load()
    if expect and image.size != tuple(expect):
        raise ValueError(f"{src}: 사진 크기 {image.size}가 라벨의 {tuple(expect)}와 다름")
    image = image.convert("RGB")
    width, height = image.size
    scale = scale_for(width, height)
    if scale < 1.0:
        image = image.resize((round(width * scale), round(height * scale)), Image.Resampling.BOX)
    canvas = Image.new("RGB", (SIZE, SIZE), PAD)
    canvas.paste(image, (0, 0))
    dst.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dst, quality=QUALITY)
    return {"width": SIZE, "height": SIZE, "content_width": image.size[0], "content_height": image.size[1],
            "orig_width": width, "orig_height": height, "scale": scale}


def scale_box(box, scale):
    return [round(v * scale, 2) for v in box]


def scale_polygons(polygons, scale):
    return [[round(v * scale, 2) for v in poly] for poly in polygons or []]
