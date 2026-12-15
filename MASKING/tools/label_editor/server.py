# 운송장·택배 네 꼭짓점 정답 고치는 화면 (PC 안에서만).
# 처음엔 icloud/annotations_tight.json(자동 줄임 + 손 판정, '삭제' 표시는 뺌)에서 시작하고,
# 저장할 때마다 icloud/annotations_수정.json 과 icloud/labels_obb_수정/<사진>.txt (YOLO-OBB, 0=운송장 1=택배)에 씀. 원래 파일은 건드리지 않음.
import json, sys, threading, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote

R = Path(__file__).resolve().parents[2] / "data" / "parcel_dataset" / "icloud"
STORE = R / "annotations_수정.json"
OBB = R / "labels_obb_수정"
OBB.mkdir(exist_ok=True)
HTML = Path(__file__).with_name("index.html")
lock = threading.Lock()


def load():
    if STORE.exists():
        return json.loads(STORE.read_text(encoding="utf-8"))
    t = json.loads((R / "annotations_tight.json").read_text(encoding="utf-8"))
    out = {}
    for rel, v in t.items():
        if rel.startswith("_"):
            continue
        info = v.get("_info", [""] * len(v["label"]))
        labs = [q for q, i in zip(v["label"], info) if not str(i).startswith("삭제")]
        out[rel] = {"size": v["size"], "label": labs, "parcel": v["parcel"], "done": False}
    return out


DATA = load()


def write_obb(rel, v):
    W, H = v["size"]
    lines = []
    for c, k in ((0, "label"), (1, "parcel")):
        for q in v[k]:
            if len(q) != 4:
                continue
            pts = [(min(max(x, 0), W) / W, min(max(y, 0), H) / H) for x, y in q]
            lines.append(f"{c} " + " ".join(f"{x:.6f} {y:.6f}" for x, y in pts))
    (OBB / (Path(rel).stem + ".txt")).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def save_all():
    STORE.write_text(json.dumps(DATA, ensure_ascii=False, indent=0), encoding="utf-8")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = unquote(self.path.split("?")[0])
        if p == "/":
            return self.send(200, HTML.read_bytes(), "text/html; charset=utf-8")
        if p == "/api/list":
            items = [{"file": k, **v} for k, v in DATA.items()]
            return self.send(200, json.dumps(items, ensure_ascii=False).encode(), "application/json")
        if p.startswith("/img/"):
            f = R / "images" / Path(p[5:]).name
            if f.exists():
                return self.send(200, f.read_bytes(), "image/jpeg")
        self.send(404, b"no", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/save":
            rel = body["file"]
            with lock:
                v = DATA[rel]
                v["label"] = [[[round(x), round(y)] for x, y in q] for q in body["label"]]
                v["parcel"] = [[[round(x), round(y)] for x, y in q] for q in body["parcel"]]
                v["done"] = bool(body.get("done", v.get("done")))
                write_obb(rel, v)
                save_all()
            return self.send(200, b'{"ok":true}', "application/json")
        if self.path == "/api/export":
            with lock:
                for rel, v in DATA.items():
                    write_obb(rel, v)
                save_all()
            return self.send(200, json.dumps({"ok": True, "n": len(DATA)}).encode(), "application/json")
        self.send(404, b"no", "text/plain")


if __name__ == "__main__":
    port = 8765
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"정답 고치는 화면: http://127.0.0.1:{port}  (끄려면 이 창을 닫기)")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    srv.serve_forever()
