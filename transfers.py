"""Short-lived, thread-safe network statistics for one foreground operation."""
from collections import deque
from contextlib import contextmanager
from threading import Lock
from time import monotonic


class Transfers:
    def __init__(self, clock=monotonic):
        self.lock = Lock()
        self.clock = clock
        self.started = clock()
        self.samples = deque()
        self.received = 0
        self.active = {}
        self.recent = deque(maxlen=8)
        self.failed = deque(maxlen=16)

    @contextmanager
    def file(self, name, size=None):
        item = dict(name=name, size=size, received=0, state="正在连接",
                    started=self.clock(), samples=deque())
        with self.lock:
            self.active[id(item)] = item
        try:
            yield item
        except BaseException:
            with self.lock:
                self.active.pop(id(item))
                if reason := item.get("reason"):
                    self.failed.appendleft(dict(name=name, received=item["received"], state="失败",
                                                reason=reason))
            raise
        else:
            with self.lock:
                self.active.pop(id(item))
                self.recent.appendleft(dict(name=name, received=item["received"],
                                            state="使用缓存" if item["state"] == "使用缓存" else "已完成"))

    def change(self, item, **fields):
        with self.lock:
            item.update(fields)

    def add(self, item, count):
        with self.lock:
            item["received"] += count
            item["state"] = "下载中"
            self.received += count
            now = self.clock()
            samples = item["samples"]
            if samples and now - samples[-1][0] < .1:
                samples[-1][1] += count
            else:
                samples.append([now, count])
            while samples and now - samples[0][0] >= 2:
                samples.popleft()
            # Keep at most one cumulative sample per 100 ms across all workers.
            if not self.samples or now - self.samples[-1][0] >= .1:
                self.samples.append((now, self.received - count))
            self._trim(now)

    def _trim(self, now):
        while self.samples and now - self.samples[0][0] >= 2:
            self.samples.popleft()

    def snapshot(self):
        with self.lock:
            now = self.clock()
            self._trim(now)
            delta = self.received - self.samples[0][1] if self.samples else 0
            speed = round(delta / max(.35, min(2, now - self.started)))
            active = []
            for item in self.active.values():
                fields = item.copy()
                age = now - fields.pop("started")
                amount = sum(n for t, n in fields.pop("samples") if now - t < 2)
                fields["speed"] = round(amount / max(.35, min(2, age)))
                active.append(fields)
            return dict(speed=speed, received=self.received, active=active, recent=list(self.recent),
                        failed=list(self.failed))
