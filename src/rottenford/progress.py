"""Progress of a run in the terminal: one bar per model, what was spent and the time left."""

from __future__ import annotations

import shutil
import sys
import threading
import time
from collections import Counter
from types import TracebackType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .collect import Outcome

WIDTH = 24
MOST_LINES = 12


class Progress:
    """Redraws in place on a terminal. Anywhere else, such as a log, prints a plain line now and then."""

    def __init__(self, totals: Counter[str], cap: float | None, paid: float) -> None:
        self.totals, self.cap, self.paid = totals, cap, paid
        self.done: Counter[str] = Counter()
        self.failed: Counter[str] = Counter()
        self.usd, self.note = 0.0, ""
        self.live = sys.stderr.isatty()
        self._started, self._drawn, self._height = time.monotonic(), 0.0, 0
        self._over = threading.Event()
        self._lock = threading.Lock()
        self._clock = threading.Thread(target=self._tick, daemon=True)

    def __enter__(self) -> Progress:
        if self.live:
            self._draw()
            self._clock.start()
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._over.set()
        if self.live:
            self._clock.join()
            self._draw()

    def update(self, outcome: Outcome, model: str, ok: bool) -> None:
        with self._lock:
            self.done[model] += 1
            self.failed[model] += not ok
            self.usd = outcome.usd
        count, total = self.done.total(), self.totals.total()
        if not self.live and (count % 100 == 0 or count == total):
            print(f"{count}/{total} done, {self.failed.total()} failed, ${self.usd:.4f}", file=sys.stderr, flush=True)

    def say(self, note: str) -> None:
        """A message below the bars. Printing it directly would break the drawing."""
        self.note = note
        if not self.live:
            print(note, file=sys.stderr, flush=True)

    def _tick(self) -> None:
        while not self._over.wait(0.2):
            self._draw()

    def _draw(self) -> None:
        lines = self.lines(time.monotonic() - self._started)
        room = shutil.get_terminal_size().columns - 1
        # Up to the first line, then each line rewritten and the rest of it cleared.
        up = f"\x1b[{self._height}A" if self._height else ""
        print(up + "".join(f"\r{line[:room]}\x1b[K\n" for line in lines), end="", file=sys.stderr, flush=True)
        self._height = len(lines)

    def lines(self, seconds: float) -> list[str]:
        with self._lock:
            done, failed, usd = Counter(self.done), Counter(self.failed), self.usd
        totals = self.totals
        if len(totals) > MOST_LINES:
            totals = Counter({f"{len(totals)} models": totals.total()})
            done, failed = Counter({m: done.total() for m in totals}), Counter({m: failed.total() for m in totals})
        name, size = min(32, max(map(len, totals), default=0)), len(str(max(totals.values(), default=0)))
        out = []
        for model, total in totals.items():
            full = WIDTH * done[model] // total
            line = f"  {model[:32]:<{name}}  {'█' * full}{'░' * (WIDTH - full)}  {done[model]:>{size}}/{total}"
            out.append(line + (f"  {failed[model]} failed" if failed[model] else ""))
        money = f"${self.paid + usd:.4f}" + (f" of ${self.cap:.2f}" if self.cap is not None else "")
        return [*out, f"  {money}{self._left(done.total(), seconds)}", *([f"  {self.note}"] if self.note else [])]

    def _left(self, done: int, seconds: float) -> str:
        remaining = self.totals.total() - done
        if not remaining or done < 5:  # Too early to say.
            return ""
        left = seconds / done * remaining
        return f"  about {left:.0f} s left" if left < 90 else f"  about {left / 60:.0f} min left"
