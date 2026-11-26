"""Prototype Q-learning vehicle assignment inspired by Hong, Hwang, and Jang 2022.

Citation (already in the paper bibliography):
S. Hong, I. Hwang, and Y. J. Jang, "Practical Q-Learning-Based Route-Guidance
and Vehicle Assignment for OHT Systems in Semiconductor Fabs,"
IEEE Trans. Semicond. Manuf., vol. 35, no. 3, pp. 385-396, Aug. 2022,
doi:10.1109/TSM.2022.3168702.

What this file is
-----------------
A documented, runnable prototype of *vehicle assignment* under this SimPy
skeleton. It is not a reproduction of the authors' published factory results
and must not be cited as such.

What was and was not reproduced
-------------------------------
Reproduced in spirit (assignment only):
- Vehicles are scored online from a feature vector and a learned linear Q
  function, then one idle or soon-free vehicle is selected for the current
  request.
- The update is on-policy Q-learning with a delayed reward equal to the
  negative pickup wait of the assigned request, observed when pickup occurs.

Not reproduced (not available from the public paper text we used, or not
portable to this skeleton):
- The authors' route-guidance / live-traffic Q component. This skeleton's
  official travel models already fix a static shortest path (or the same path
  with rail-capacity / ZCU blocking). We do not implement their routing policy.
- Their industrial layout, traffic logs, feature list, reward shaping,
  discount, step size, exploration schedule, and trained weights. Those were
  not available as a public artifact, so the features and hyperparameters
  below are *ours* and are labelled as such.
- Any numerical result from their Tables or Figures. Do not copy or invent
  those numbers.

Hyperparameters in this file are prototype defaults for this skeleton, not
claimed Hong et al. settings.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path


# Prototype defaults (ours, not claimed as Hong et al. 2022 settings).
ALPHA = 0.01
GAMMA = 0.0  # pickup wait is a terminal reward for the assignment action
EPSILON = 0.10
WEIGHT_CLIP = 50.0
ETA_SCALE_S = 60.0  # empty_eta_s is stored as seconds / ETA_SCALE_S
WEIGHTS_VERSION = 2
FEATURE_NAMES = (
    "bias",
    "empty_eta_s",           # (time until the vehicle can reach the origin) / ETA_SCALE_S
    "same_origin_bay",      # 1 if the vehicle's current/free port bay is the origin bay
    "same_home_bay",        # 1 if the vehicle's home bay is the origin bay
    "reserved",             # 1 if the vehicle already has a reserved next job slot used
    "busy_soon_free",       # 1 if not currently idle but free within look-ahead
)


def default_weights() -> list[float]:
    # Hand-started: prefer short empty travel, slight preference for same bay.
    # Training overwrites these. Not a published Hong et al. vector.
    w = [0.0] * len(FEATURE_NAMES)
    w[FEATURE_NAMES.index("bias")] = 0.0
    w[FEATURE_NAMES.index("empty_eta_s")] = -1.0
    w[FEATURE_NAMES.index("same_origin_bay")] = 20.0
    w[FEATURE_NAMES.index("same_home_bay")] = 5.0
    w[FEATURE_NAMES.index("reserved")] = -5.0
    w[FEATURE_NAMES.index("busy_soon_free")] = -10.0
    return w


@dataclass
class HongQLAllocator:
    weights: list[float] = field(default_factory=default_weights)
    alpha: float = ALPHA
    gamma: float = GAMMA
    epsilon: float = EPSILON
    rng: random.Random = field(default_factory=lambda: random.Random(0))
    pending: list[dict] = field(default_factory=list)
    n_updates: int = 0
    trainable: bool = False

    def features(self, sim, veh, req, now: float) -> list[float]:
        eta = sim.eta(veh, req.origin, now)
        wait = (eta - now) if math.isfinite(eta) else 1e6
        wait_scaled = float(wait) / ETA_SCALE_S
        free_bay = sim.ports.get(veh.free_port, {}).get("bay", veh.home)
        idle = veh.currently_idle(now)
        return [
            1.0,
            wait_scaled,
            1.0 if free_bay == req.origin_bay else 0.0,
            1.0 if veh.home == req.origin_bay else 0.0,
            1.0 if veh.reserved > 0 else 0.0,
            0.0 if idle else 1.0,
        ]

    def q_value(self, phi: list[float]) -> float:
        return sum(w * x for w, x in zip(self.weights, phi))

    def choose(self, sim, candidates: list, req, now: float):
        if not candidates:
            return None
        scored = []
        for v in candidates:
            phi = self.features(sim, v, req, now)
            q = self.q_value(phi)
            # Tie-break by name, never hash order.
            scored.append((q, v.name, v, phi))
        scored.sort(key=lambda t: (-t[0], t[1]))
        if self.trainable and self.rng.random() < self.epsilon:
            v = self.rng.choice(candidates)
            phi = self.features(sim, v, req, now)
            chosen, chosen_phi, chosen_q = v, phi, self.q_value(phi)
        else:
            _, _, chosen, chosen_phi = scored[0]
            chosen_q = self.q_value(chosen_phi)
        if self.trainable:
            self.pending.append(
                {
                    "rid": req.rid,
                    "phi": chosen_phi,
                    "q": chosen_q,
                }
            )
        return chosen

    def observe_pickup(self, rid: int, pickup_wait_s: float) -> None:
        if not self.trainable:
            return
        keep = []
        for item in self.pending:
            if item["rid"] != rid:
                keep.append(item)
                continue
            reward = -float(pickup_wait_s) / ETA_SCALE_S
            # Terminal assignment: no bootstrap (gamma may still be 0).
            target = reward
            delta = target - item["q"]
            delta = max(-WEIGHT_CLIP, min(WEIGHT_CLIP, delta))
            for i, x in enumerate(item["phi"]):
                self.weights[i] += self.alpha * delta * x
                self.weights[i] = max(-WEIGHT_CLIP, min(WEIGHT_CLIP, self.weights[i]))
            self.n_updates += 1
        self.pending = keep

    def dump(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "label": "UNOFFICIAL prototype weights for this SimPy skeleton",
            "not_hong2022_published_weights": True,
            "weights_version": WEIGHTS_VERSION,
            "feature_names": list(FEATURE_NAMES),
            "weights": list(self.weights),
            "alpha": self.alpha,
            "gamma": self.gamma,
            "epsilon": self.epsilon,
            "weight_clip": WEIGHT_CLIP,
            "eta_scale_s": ETA_SCALE_S,
            "training_note": "v1 unofficial weights exploded without feature scaling; v2 scales eta and clips updates. Still unofficial.",
            "n_updates": self.n_updates,
            "citation": "Hong, Hwang, and Jang, IEEE TSM 35(3):385-396, 2022, doi:10.1109/TSM.2022.3168702",
            "reproduced": [
                "Linear Q-learning vehicle assignment under this skeleton",
            ],
            "not_reproduced": [
                "Authors' route-guidance policy",
                "Authors' industrial layout and traffic",
                "Authors' feature list, hyperparameters, and trained weights",
                "Any published numerical result from Hong et al. 2022",
            ],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None, rng_seed: int = 0, trainable: bool = False) -> "HongQLAllocator":
        alloc = cls(rng=random.Random(rng_seed), trainable=trainable)
        if path is None or not Path(path).exists():
            return alloc
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        names = payload.get("feature_names") or list(FEATURE_NAMES)
        weights = payload.get("weights")
        if names != list(FEATURE_NAMES) or not weights or len(weights) != len(FEATURE_NAMES):
            return alloc
        alloc.weights = [float(x) for x in weights]
        alloc.n_updates = int(payload.get("n_updates") or 0)
        return alloc
