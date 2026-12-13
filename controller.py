import time
import threading
from collections import deque

APPROACHES = ["north", "east", "south", "west"]
PCU_WEIGHTS = {"car": 1.0, "motorcycle": 0.5, "bus": 3.0, "truck": 3.0}


class TrafficController:
    """Four-approach adaptive signal simulation. Never connect to public-road signals."""

    def __init__(self):
        self._lock = threading.RLock()
        self.reset()

    def reset(self):
        with getattr(self, "_lock", threading.RLock()):
            self.mode = "adaptive"
            self.counts = {a: {k: 0 for k in PCU_WEIGHTS} for a in APPROACHES}
            self.densities = {a: 0.0 for a in APPROACHES}
            self.green_times = {a: 30 for a in APPROACHES}
            self.phase_index = 0
            self.phase_started = time.monotonic()
            self.phase_duration = 30
            self.emergency = None
            self.events = deque(maxlen=100)

    def set_mode(self, mode):
        if mode not in ("adaptive", "fixed"):
            raise ValueError("Mode must be adaptive or fixed")
        with self._lock:
            self.mode = mode
            self.phase_started = time.monotonic()
            self.phase_duration = self._duration_for_current()

    def update_direction_counts(self, direction_counts):
        """Update per-camera counts and smooth PCU density to reduce frame jitter."""
        with self._lock:
            for approach in APPROACHES:
                raw = direction_counts.get(approach, {})
                clean = {kind: max(0, int(raw.get(kind, 0))) for kind in PCU_WEIGHTS}
                self.counts[approach] = clean
                pcu = sum(clean[k] * PCU_WEIGHTS[k] for k in PCU_WEIGHTS)
                # Smooth changes between adjacent video frames.
                self.densities[approach] = round(
                    0.65 * self.densities[approach] + 0.35 * pcu, 2
                )
            if self.mode == "adaptive":
                self._calculate_green_times()

    def _calculate_green_times(self):
        minimum, maximum, cycle_budget = 10, 45, 120
        total = sum(self.densities.values())
        if total <= 0:
            self.green_times = {a: 30 for a in APPROACHES}
            return

        # Minimum green is guaranteed; remaining cycle budget is distributed
        # according to measured PCU demand, with a per-approach upper bound.
        allocation = {a: float(minimum) for a in APPROACHES}
        remaining = cycle_budget - minimum * len(APPROACHES)
        active = {a for a in APPROACHES if self.densities[a] > 0}
        while remaining > 0.01 and active:
            active_weight = sum(self.densities[a] for a in active)
            if active_weight <= 0:
                break
            capped = set()
            proposed = {a: remaining * self.densities[a] / active_weight for a in active}
            for a, share in proposed.items():
                room = maximum - allocation[a]
                if share >= room:
                    allocation[a] += room
                    remaining -= room
                    capped.add(a)
            if not capped:
                for a, share in proposed.items():
                    allocation[a] += share
                remaining = 0
            else:
                active -= capped
        self.green_times = {a: int(round(allocation[a])) for a in APPROACHES}

    def _duration_for_current(self):
        approach = APPROACHES[self.phase_index]
        return 20 if self.mode == "fixed" else self.green_times[approach]

    def _next_adaptive_approach(self):
        # Choose the largest waiting demand, breaking ties in cyclic road order.
        candidates = APPROACHES[self.phase_index + 1:] + APPROACHES[:self.phase_index]
        return max(candidates, key=lambda a: self.densities[a])

    def request_emergency(self, approach):
        if approach not in APPROACHES:
            raise ValueError("Invalid approach")
        with self._lock:
            self.emergency = approach
            self.phase_index = APPROACHES.index(approach)
            self.phase_started = time.monotonic()
            self.phase_duration = 12

    def tick(self):
        with self._lock:
            now = time.monotonic()
            if self.emergency:
                if now - self.phase_started >= self.phase_duration:
                    self.emergency = None
                    self.phase_index = (self.phase_index + 1) % len(APPROACHES)
                    self.phase_started = now
                    self.phase_duration = self._duration_for_current()
                return

            duration = self._duration_for_current()
            self.phase_duration = duration
            if now - self.phase_started >= duration:
                if self.mode == "adaptive":
                    self.phase_index = APPROACHES.index(self._next_adaptive_approach())
                else:
                    self.phase_index = (self.phase_index + 1) % len(APPROACHES)
                self.phase_started = now
                self.phase_duration = self._duration_for_current()

    def current_states(self):
        return self.get_status()["signals"]

    def get_status(self):
        self.tick()
        with self._lock:
            active = self.emergency or APPROACHES[self.phase_index]
            signals = {a: ("GREEN" if a == active else "RED") for a in APPROACHES}
            remaining = max(0, int(self.phase_duration - (time.monotonic() - self.phase_started)))
            return {
                "mode": self.mode,
                "active": active,
                "signals": signals,
                "densities": dict(self.densities),
                "green_times": dict(self.green_times),
                "counts_by_direction": {a: dict(v) for a, v in self.counts.items()},
                "emergency": self.emergency,
                "phase_remaining": remaining,
            }
