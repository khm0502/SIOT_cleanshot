# 640 입력 onnx 앞에 Resize(1024→640, 선형)를 붙여 1x3x1024x1024를 받게 만들고, 출력 좌표 배율(1024/640)을 메타데이터 coord_scale에 적는다. detectors/label.py는 이 값을 읽어 박스를 1024 좌표로 되돌린다. 상태: 작업중
import sys

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

src, dst, big = sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1024
model = onnx.load(src)
graph = model.graph
inp = graph.input[0]
small = inp.type.tensor_type.shape.dim[2].dim_value
old = inp.name
graph.node.insert(0, helper.make_node("Resize", ["images_big", "", "resize_scales"], [old], mode="linear", name="pre_resize"))
graph.initializer.append(numpy_helper.from_array(np.array([1, 1, small / big, small / big], dtype=np.float32), "resize_scales"))
graph.input.remove(inp)
graph.input.insert(0, helper.make_tensor_value_info("images_big", TensorProto.FLOAT, [1, 3, big, big]))
entry = model.metadata_props.add()
entry.key, entry.value = "coord_scale", str(big / small)
onnx.checker.check_model(model)
onnx.save(model, dst)
print(dst, "input", big, "-> model", small, "coord_scale", big / small)
