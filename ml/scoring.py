"""Shared, smooth, monotonic Isolation Forest score-mapping helpers.

Maps raw scikit-learn IsolationForest.decision_function(X) values into an
intuitive 0-100 Anomaly Index (higher = more anomalous) WITHOUT changing the
underlying model or its binary anomaly threshold (decision_function < 0.0).

Mathematical definition (two-branch continuous logistic anchored at d = 0.0):
  - At d = 0.0 (preserved binary anomaly threshold): anomaly_index = 50.0 exact.
    Thus: decision_function < 0.0  <==>  anomaly_index > 50.0
          decision_function >= 0.0 <==>  anomaly_index <= 50.0
  - For normal side (d >= 0.0):
      tau_pos = max(p95_healthy, 1e-4) / ln(9)
      so d = +p95_healthy maps smoothly to 10.0.
  - For anomalous side (d < 0.0):
      tau_neg = max(p95_healthy - p01_anomaly, 1e-4) / ln(3)
      so d = -(p95_healthy - p01_anomaly) maps smoothly to 75.0
      (matching the existing 'critical' / High Anomaly tier boundary).

Properties:
  - Strictly monotonically decreasing in decision_function everywhere.
  - Strictly bounded in (0.0, 100.0) with no hard clipping at healthy_p01.
  - Continuous at d = 0.0 (both branches equal 50.0).
  - Unsupervised relative anomaly index only — NOT a calibrated failure probability.
"""
from __future__ import annotations

import numpy as np

_LN_9 = float(np.log(9.0))
_LN_3 = float(np.log(3.0))


def _logistic_params(p95_healthy: float, p01_anomaly: float) -> tuple[float, float]:
    span = max(float(p95_healthy) - float(p01_anomaly), 1e-4)
    tau_pos = max(float(p95_healthy), 1e-4) / _LN_9
    tau_neg = span / _LN_3
    return tau_pos, tau_neg


def isolation_forest_anomaly_index(
    decision_scores: np.ndarray | float,
    p95_healthy: float,
    p01_anomaly: float,
) -> np.ndarray | float:
    """Map raw Isolation Forest decision_function score(s) to (0, 100) Anomaly Index."""
    tau_pos, tau_neg = _logistic_params(p95_healthy, p01_anomaly)
    is_scalar = np.ndim(decision_scores) == 0
    d = np.asarray(decision_scores, dtype=np.float64)
    # Clip exponent argument strictly for floating-point overflow safety only
    z = np.where(d >= 0.0, d / tau_pos, d / tau_neg)
    z_safe = np.clip(z, -50.0, 50.0)
    idx = 100.0 / (1.0 + np.exp(z_safe))
    if is_scalar:
        return float(idx)
    return idx


def anomaly_index_to_normalized(anomaly_index: float) -> float:
    """Standardize Anomaly Index (0-100) to normalized DB unit (0.0-1.0)."""
    return round(float(np.clip(anomaly_index / 100.0, 0.0, 1.0)), 4)
