"""Debounce screen-recognition frames to avoid blinking and transient false states."""
from __future__ import annotations

from collections import deque


class FrameStabilizer:
    """Confirm a position when it appears in at least N of the last M frames.

    A single miss or one-frame misclassification does not switch the confirmed
    position. The caller keeps its last trusted arrow during short glitches and
    hides it only after ``tolerated_misses`` consecutive failed captures.
    """

    def __init__(
        self,
        confirm_frames: int = 2,
        tolerated_misses: int = 2,
        window_size: int = 3,
    ):
        if confirm_frames < 1:
            raise ValueError("confirm_frames must be >= 1")
        if tolerated_misses < 0:
            raise ValueError("tolerated_misses must be >= 0")
        if window_size < confirm_frames:
            raise ValueError("window_size must be >= confirm_frames")
        self.confirm_frames = int(confirm_frames)
        self.tolerated_misses = int(tolerated_misses)
        self.window_size = int(window_size)
        self.history: deque[str | None] = deque(maxlen=self.window_size)
        self.candidate_key: str | None = None
        self.hits = 0
        self.misses = 0

    def observe(self, key: str | None) -> str:
        """Return pending, confirmed, transient, or lost for this observation."""
        self.history.append(key)
        if key is None:
            self.misses += 1
            self.hits = 0
            return "transient" if self.misses <= self.tolerated_misses else "lost"

        self.misses = 0
        self.candidate_key = key
        self.hits = sum(item == key for item in self.history)
        counts: dict[str, int] = {}
        for item in self.history:
            if item is not None:
                counts[item] = counts.get(item, 0) + 1
        highest = max(counts.values(), default=0)
        # Require a strict plurality so alternating false positions cannot both
        # become confirmed in the same window.
        is_unique_leader = counts.get(key, 0) == highest and sum(
            count == highest for candidate, count in counts.items() if candidate != key
        ) == 0
        return "confirmed" if self.hits >= self.confirm_frames and is_unique_leader else "pending"

    def reset(self) -> None:
        self.history.clear()
        self.candidate_key = None
        self.hits = 0
        self.misses = 0
