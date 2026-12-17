"""Local, fingerprinted legacy Keras runtime and explicit orbit-member masks."""

import importlib.util
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path
from threading import RLock
from typing import Any

import numpy as np
from numpy.typing import NDArray

from thermodensity.core.exceptions import ModelError
from thermodensity.core.files import file_sha256
from thermodensity.core.operation import checkpoint
from thermodensity.models.tmd_resnet.batching import DEFAULT_ROWS

ROOT = Path(__file__).resolve().parent
WEIGHT_NAME = (
    "TMDResNetModel_SYMH_AE_IMF_noDaily_Use_SYMH_AE_IMF_noDaily_data_lr3_2023-08-29-19-50.hdf5"
)
WEIGHT_SHA256 = "885147b2da373805327dab9787dd9a702173357d302268d2e1f1e0c2eb43dc5d"
OrbitPredictor = Callable[[NDArray[np.float32]], NDArray[np.float64]]
WIDTHS = (512, 1024, 2048, 1024, 512, 256, 128)
# Legacy Keras native Dropout uses a process RNG. Own the whole seeded sequence.
_NATIVE_LOCK = RLock()


MC_SAMPLES = range(1, 101)


def make_masks(members: int, seed: int) -> tuple[NDArray[np.float32], ...]:
    if type(members) is not int or members not in MC_SAMPLES or seed < 0:
        raise ValueError("1 to 100 members and a nonnegative seed are required")
    streams = np.random.SeedSequence(seed).spawn(7)
    result = []
    for width, stream in zip(WIDTHS, streams, strict=True):
        rows = [
            np.random.default_rng(s).binomial(1, 0.4, width).astype(np.float32) * 2.5
            for s in stream.spawn(members)
        ]
        mask = np.stack(rows)
        mask.setflags(write=False)
        result.append(mask)
    return tuple(result)


def summarize(samples: Any) -> tuple[Any, Any]:
    values = np.asarray(samples, dtype=np.float64)
    if not np.all(np.isfinite(values) & (values >= 0)):
        raise ModelError("TMD returned a nonfinite or negative Dropout member")
    mean, std = values.mean(axis=0), values.std(axis=0, ddof=0)
    if np.any(mean <= 0):
        raise ModelError("TMD mean density must be positive")
    return mean, std


class Runtime:
    def __init__(self) -> None:
        self.path = ROOT / "weights" / WEIGHT_NAME
        self.network: Any = None
        self.tf: Any = None
        self.controlled: Any = None
        self._device: str | None = None
        self.version = "not loaded"

    def availability(self) -> str | None:
        if not self.path.is_file():
            return f"Missing model-local weights: {self.path}"
        if (
            importlib.util.find_spec("tensorflow") is None
            or importlib.util.find_spec("tf_keras") is None
        ):
            return "Install optional backend: uv sync --extra tmd-resnet"
        return None

    def load(self) -> None:
        with _NATIVE_LOCK:
            if self.network is not None:
                return
            reason = self.availability()
            if reason:
                raise ModelError(reason)
            if file_sha256(self.path) != WEIGHT_SHA256:
                raise ModelError("TMD local weights SHA-256 mismatch")
            try:
                import h5py
                import tensorflow as tf
                import tf_keras as keras

                with h5py.File(self.path) as f:
                    config = json.loads(f.attrs["model_config"])["config"]
                dropouts = [x for x in config["layers"] if x["class_name"] == "Dropout"]
                if len(dropouts) != 7 or any(
                    x["config"]["rate"] != 0.6
                    or x["config"]["noise_shape"] is not None
                    or x["inbound_nodes"][0][0][3].get("training") is not True
                    for x in dropouts
                ):
                    raise ValueError("Unexpected saved Dropout graph")
                network = keras.models.load_model(self.path, compile=False)
                if (
                    network.input_shape != (None, 67)
                    or network.output_shape != (None, 1)
                    or network.count_params() != 8982369
                ):
                    raise ValueError("Unexpected TMD model architecture")
                layers = {layer.name: layer for layer in network.layers}
                nodes = config["layers"]

                def forward(x: Any, masks: Any) -> Any:
                    outputs = {nodes[0]["name"]: x}
                    member_layer = 0
                    for node in nodes[1:]:
                        inputs = [outputs[n[0]] for n in node["inbound_nodes"][0]]
                        if node["class_name"] == "Dropout":
                            outputs[node["name"]] = inputs[0] * masks[member_layer]
                            member_layer += 1
                        elif node["class_name"] in {"Dense", "Add"}:
                            outputs[node["name"]] = layers[node["name"]](
                                inputs if node["class_name"] == "Add" else inputs[0]
                            )
                        else:
                            raise ValueError("Unsupported saved TMD layer")
                    return outputs[config["output_layers"][0][0]]

                controlled = tf.function(
                    forward,
                    input_signature=[
                        tf.TensorSpec([None, 67], tf.float32),
                        tuple(tf.TensorSpec([None, w], tf.float32) for w in WIDTHS),
                    ],
                )
                # Probe a real Dense kernel. GPU discovery alone does not prove placement.
                kernel = next(
                    layer.kernel
                    for layer in network.layers
                    if isinstance(layer, keras.layers.Dense)
                )
                probe = tf.matmul(tf.zeros([1, 67], dtype=tf.float32), kernel)
                self._device = probe.device
                device = probe.device.split("/device:")[-1]
                if sys.platform == "darwin" and device.startswith("GPU"):
                    # Metal 1.2 repeats seeded Dropout masks across graph-mode predict calls.
                    # Only change this model. The explicit-mask graph has no random ops.
                    network.run_eagerly = True
                self.version = (
                    f"tensorflow={tf.__version__};tf-keras={keras.__version__};matmul={device}"
                )
                logger = logging.getLogger(__name__)
                if device.startswith("CPU"):
                    logger.warning("TMD ResNet 使用 CPU 推理，未启用 GPU 加速。%s", self.version)
                else:
                    logger.info("TMD ResNet %s", self.version)
                self.tf, self.network, self.controlled = tf, network, controlled
            except Exception as error:
                raise ModelError(f"Cannot load TMD local Keras model: {error}") from error

    def native_samples(
        self,
        features: Any,
        members: int,
        seed: int,
        *,
        serial: bool = False,
        batch_rows: int = DEFAULT_ROWS,
    ) -> Any:
        """Return [member, point] in kg/m³. Serial retains v1 for reference checks."""
        if type(members) is not int or members not in MC_SAMPLES or members > batch_rows:
            raise ValueError("Invalid TMD member count")
        self.load()
        with _NATIVE_LOCK:
            self.tf.random.set_seed(seed)
            if serial:
                x = self.tf.convert_to_tensor(features)
                outputs = self.tf.stack([self.network(x, training=True) for _ in range(members)])
                return outputs.numpy()[:, :, 0].astype(np.float64) / 1e12

            # All saved Dropout layers have noise_shape=None, hence independent row masks.
            # Keep each point's members adjacent. Never reset the RNG at a sub-batch boundary.
            points = batch_rows // members
            batches = []
            try:
                for i in range(0, len(features), points):
                    checkpoint()
                    x = np.repeat(features[i : i + points], members, axis=0)
                    batches.append(self.network(x, training=True))
                values = self.tf.concat(batches, axis=0).numpy()
            except self.tf.errors.ResourceExhaustedError as error:
                raise ModelError(
                    f"TMD 推理内存不足（每批上限 {batch_rows} 行），请释放内存后重试。"
                ) from error
            return values.reshape(len(features), members).T.astype(np.float64) / 1e12

    def bind_orbit(self, masks: tuple[NDArray[np.float32], ...]) -> OrbitPredictor:
        """Share the traced network, but keep each run's masks on its compute device."""
        self.load()
        count = len(masks[0])
        forward = self.controlled.get_concrete_function()
        with self.tf.device(self._device):
            tensors = tuple(self.tf.constant(mask) for mask in masks)

        def predict(features: NDArray[np.float32]) -> NDArray[np.float64]:
            if features.shape != (1, 67):
                raise ValueError("Orbit member sampling requires one [1,67] point")
            batch = self.tf.constant(np.repeat(features, count, axis=0))
            result = forward(batch, tensors).numpy()
            return np.asarray(result[:, 0], dtype=np.float64) / 1e12

        return predict

    def member_samples(self, features: Any, masks: Any, *, serial: bool = False) -> Any:
        """One point, task-owned frozen masks; exact same graph and masks in either path."""
        self.load()
        x = np.asarray(features, dtype=np.float32)
        if x.shape != (1, 67):
            raise ValueError("Orbit member sampling requires one [1,67] point")
        count = len(masks[0])
        if len(masks) != 7 or any(
            m.shape != (count, w) for m, w in zip(masks, WIDTHS, strict=True)
        ):
            raise ValueError("Invalid per-layer member masks")
        if serial:
            result = np.concatenate(
                [
                    self.controlled(x, tuple(m[i : i + 1] for m in masks)).numpy()
                    for i in range(count)
                ]
            )
        else:
            result = self.controlled(np.repeat(x, count, axis=0), masks).numpy()
        return result[:, 0].astype(np.float64) / 1e12
