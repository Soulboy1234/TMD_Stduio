"""Synthetic Keras graph contracts. No author weights or optional TF install required."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import h5py
import numpy as np
import pytest

from thermodensity.core.exceptions import ModelError
from thermodensity.models.tmd_resnet import runtime


class Dense:
    """Sum the inputs and broadcast the result to the next synthetic layer."""

    def __init__(self, index, columns, width):
        self.name = f"dense{index}"
        self.kernel = np.ones((columns, width), dtype=np.float32) if index == 0 else None
        self.width = width

    def __call__(self, inputs):
        return np.repeat(inputs.sum(axis=1, keepdims=True), self.width, axis=1)


@pytest.fixture
def graph(tmp_path, monkeypatch):
    def build(device="CPU:0", *, rate=0.6, training=True, output_shape=(None, 1), last="Add"):
        nodes = [{"class_name": "InputLayer", "name": "features"}]
        layers = []
        previous = "features"
        columns = 67
        for i, width in enumerate((*runtime.WIDTHS, 1)):
            dense = Dense(i, columns, width)
            layers.append(dense)
            nodes.append(
                dict(class_name="Dense", name=dense.name, inbound_nodes=[[[previous, 0, 0, {}]]])
            )
            previous = dense.name
            columns = width
            if width != 1:
                previous = f"drop{i}"
                nodes.append(
                    dict(
                        class_name="Dropout",
                        name=previous,
                        config=dict(rate=rate, noise_shape=None),
                        inbound_nodes=[[[dense.name, 0, 0, {"training": training}]]],
                    )
                )
        nodes.append(
            dict(
                class_name=last,
                name="residual",
                inbound_nodes=[[[previous, 0, 0, {}], [previous, 0, 0, {}]]],
            )
        )
        layers.append(Mock(side_effect=sum))
        layers[-1].name = "residual"
        instance = runtime.Runtime()
        instance.path = tmp_path / "synthetic.h5"
        config = dict(layers=nodes, output_layers=[["residual", 0, 0]])
        with h5py.File(instance.path, "w") as file:
            file.attrs["model_config"] = json.dumps({"config": config})
        monkeypatch.setattr(runtime, "WEIGHT_SHA256", runtime.file_sha256(instance.path))
        monkeypatch.setattr(instance, "availability", lambda: None)
        network = SimpleNamespace(
            input_shape=(None, 67),
            output_shape=output_shape,
            count_params=lambda: 8982369,
            layers=layers,
            run_eagerly=False,
        )
        load = Mock(return_value=network)
        keras = SimpleNamespace(
            __version__="synthetic",
            models=SimpleNamespace(load_model=load),
            layers=SimpleNamespace(Dense=Dense),
        )

        def trace(fn, input_signature):
            assert input_signature == [[None, 67], tuple([None, w] for w in runtime.WIDTHS)]
            return fn

        def probe(x, kernel):
            assert x.shape == (1, 67) and kernel.shape == (67, 512)
            return SimpleNamespace(device="/device:" + device)

        tf = SimpleNamespace(
            __version__="synthetic",
            float32=np.float32,
            zeros=np.zeros,
            function=trace,
            TensorSpec=lambda shape, dtype: shape,
            matmul=probe,
        )
        monkeypatch.setitem(sys.modules, "tf_keras", keras)
        monkeypatch.setitem(sys.modules, "tensorflow", tf)
        monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform="darwin"))
        return instance, load

    return build


@pytest.mark.parametrize("device,eager", [("CPU:0", False), ("GPU:0", True)])
def test_graph_loader_reuses_network_and_applies_all_seven_masks(graph, device, eager):
    model, load = graph(device)
    model.load()
    model.load()
    load.assert_called_once_with(model.path, compile=False)
    assert model.network.run_eagerly is eager and f"matmul={device}" in model.version
    features = np.zeros((2, 67), dtype=np.float32)
    features[:, 0] = [3, 5]
    masks = []
    for width in runtime.WIDTHS:
        values = np.zeros((2, width), dtype=np.float32)
        values[:, 0] = [1, 2]
        masks.append(values)
    # Two identical residual inputs, one surviving unit per layer and per member.
    np.testing.assert_array_equal(model.controlled(features, masks), [[6], [10 * 2**7]])


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"rate": 0.5}, "Dropout"),
        ({"training": False}, "Dropout"),
        ({"output_shape": (None, 2)}, "architecture"),
    ],
)
def test_bad_saved_graph_is_never_published(graph, overrides, reason):
    model, load = graph(**overrides)
    with pytest.raises(ModelError, match=reason):
        model.load()
    assert model.network is None and model.controlled is None
    if reason == "Dropout":
        load.assert_not_called()


def test_unknown_node_cannot_silently_change_controlled_output(graph):
    model, _ = graph(last="Unknown")
    model.load()
    with pytest.raises(ValueError, match="Unsupported"):
        model.controlled(np.ones((2, 67)), runtime.make_masks(2, 42))


def test_zero_ensemble_mean_is_not_a_valid_density():
    with pytest.raises(ModelError, match="positive"):
        runtime.summarize([[1, 0], [2, 0]])
