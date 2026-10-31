"""Builds a small CNN (Conv-ReLU-MaxPool-Flatten-Dense-Softmax) as an ONNX file.

Weights are random: this model exists to exercise the signing / licensing /
metering pipeline, not to classify anything. Swap in your own trained model
(e.g. converted with tf2onnx) and sign it the same way.
"""
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from . import config


def build_model(path=config.MODEL_PATH, seed=0):
    rng = np.random.default_rng(seed)
    w1 = (rng.standard_normal((8, 3, 3, 3)) * 0.1).astype(np.float32)
    b1 = np.zeros(8, np.float32)
    w2 = (rng.standard_normal((2048, 10)) * 0.02).astype(np.float32)
    b2 = np.zeros(10, np.float32)

    nodes = [
        helper.make_node("Conv", ["input", "w1", "b1"], ["c1"], kernel_shape=[3, 3], pads=[1, 1, 1, 1]),
        helper.make_node("Relu", ["c1"], ["r1"]),
        helper.make_node("MaxPool", ["r1"], ["p1"], kernel_shape=[2, 2], strides=[2, 2]),
        helper.make_node("Flatten", ["p1"], ["f1"], axis=1),
        helper.make_node("Gemm", ["f1", "w2", "b2"], ["logits"]),
        helper.make_node("Softmax", ["logits"], ["probs"], axis=1),
    ]
    graph = helper.make_graph(
        nodes,
        "tiny_cnn",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT, ["N", 3, 32, 32])],
        [helper.make_tensor_value_info("probs", TensorProto.FLOAT, ["N", 10])],
        initializer=[
            numpy_helper.from_array(w1, "w1"),
            numpy_helper.from_array(b1, "b1"),
            numpy_helper.from_array(w2, "w2"),
            numpy_helper.from_array(b2, "b2"),
        ],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    return path


if __name__ == "__main__":
    config.MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    print("Model written to", build_model())
