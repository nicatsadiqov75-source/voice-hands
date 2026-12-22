"""One confirmed message on its way out.

After «отправь» it waits a moment. «Стоп» wins or the sending wins, never both: the state changes once, under a lock.
If he starts speaking during that moment, the message waits until his phrase has been understood, however long it takes
to recognise. The recipient and the text are copied at the confirmation, so nothing said later can change them."""
import threading
import time


class Outgoing:
    def __init__(self, draft: dict, wait: float, send, give_up, begun=lambda: 0, finished=lambda: 0, limit: float = 20.0):
        self.draft = dict(draft)                           # a frozen copy: exactly what he confirmed
        self._send, self._give_up = send, give_up
        self._begun, self._finished = begun, finished
        self._wait, self._limit = wait, limit
        self._lock = threading.Lock()
        self.state = "wait"                                # wait → sending | cancelled, once

    def start(self) -> "Outgoing":
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def _to(self, state: str) -> bool:
        with self._lock:
            if self.state != "wait":
                return False
            self.state = state
            return True

    def cancel(self) -> bool:
        """True = it has not gone and will not go."""
        return self._to("cancelled")

    def _run(self) -> None:
        time.sleep(self._wait)
        heard = self._begun()                              # phrases that began before the time was up: hear them out first
        end = time.time() + self._limit
        while self.state == "wait" and self._finished() < heard:
            if time.time() > end:
                if self._to("cancelled"):
                    self._give_up(self.draft)
                return
            time.sleep(0.03)
        if self._to("sending"):
            self._send(self.draft)
