"""Small deterministic feed-forward network used by Warrior genomes."""
from __future__ import annotations

from typing import Any, Dict, Sequence
import numpy as np


class NeuralNetwork:
    """A two-layer MLP with explicit per-instance random state."""

    def __init__(self, input_size: int = 10, hidden_size: int = 8,
                 output_size: int = 8, seed: int | None = None):
        if min(input_size, hidden_size, output_size) <= 0:
            raise ValueError("Network dimensions must be positive")
        self.input_size = int(input_size)
        self.hidden_size = int(hidden_size)
        self.output_size = int(output_size)
        self._rng = np.random.default_rng(seed)
        scale1 = np.sqrt(2.0 / self.input_size)
        scale2 = np.sqrt(2.0 / self.hidden_size)
        self.weights = [
            self._rng.normal(0, scale1, (self.input_size, self.hidden_size)),
            self._rng.normal(0, scale2, (self.hidden_size, self.output_size)),
        ]
        self.biases = [
            np.zeros((1, self.hidden_size), dtype=float),
            np.zeros((1, self.output_size), dtype=float),
        ]

    @staticmethod
    def activate(values: np.ndarray) -> np.ndarray:
        return np.tanh(values)

    def forward(self, inputs: Sequence[float] | np.ndarray) -> np.ndarray:
        vector = np.asarray(inputs, dtype=float).reshape(-1)
        if vector.size != self.input_size:
            raise ValueError(f"Expected {self.input_size} inputs, got {vector.size}")
        if not np.all(np.isfinite(vector)):
            raise ValueError("Network inputs must be finite")
        hidden = self.activate(vector.reshape(1, -1) @ self.weights[0] + self.biases[0])
        return self.activate(hidden @ self.weights[1] + self.biases[1])

    def mutate(self, mutation_rate: float = 0.1, mutation_std: float = 0.1) -> None:
        if not 0.0 <= mutation_rate <= 1.0:
            raise ValueError("mutation_rate must be between 0 and 1")
        if mutation_std < 0:
            raise ValueError("mutation_std cannot be negative")
        for layer in self.weights + self.biases:
            mask = self._rng.random(layer.shape) < mutation_rate
            layer += mask * self._rng.normal(0.0, mutation_std, layer.shape)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "input_size": self.input_size,
            "hidden_size": self.hidden_size,
            "output_size": self.output_size,
            "weights": [w.tolist() for w in self.weights],
            "biases": [b.tolist() for b in self.biases],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NeuralNetwork":
        if not data:
            return cls()
        network = cls(
            input_size=int(data["input_size"]),
            hidden_size=int(data["hidden_size"]),
            output_size=int(data["output_size"]),
        )
        weights = [np.asarray(w, dtype=float) for w in data["weights"]]
        biases = [np.asarray(b, dtype=float) for b in data["biases"]]
        expected_w = [(network.input_size, network.hidden_size),
                      (network.hidden_size, network.output_size)]
        expected_b = [(1, network.hidden_size), (1, network.output_size)]
        if [x.shape for x in weights] != expected_w or [x.shape for x in biases] != expected_b:
            raise ValueError("Serialized neural-network dimensions are inconsistent")
        if not all(np.all(np.isfinite(x)) for x in weights + biases):
            raise ValueError("Serialized neural network contains non-finite values")
        network.weights, network.biases = weights, biases
        return network
