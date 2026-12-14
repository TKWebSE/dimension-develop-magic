"""監視の ON/OFF。別スレッドで一定間隔ごとに Orchestrator.tick を呼ぶ。

OFF にすると新規の起動を止める。実行中の AI は完了まで続く(停止操作は別に分ける: docs/requirements.md)。
"""
import threading

from .orchestrator import Orchestrator

# GitHub の呼び出し回数が上限に達したときの待ち時間(秒)。
RATE_LIMIT_WAIT = 300.0
# 3 つの工程がすべて作業中のときの、念のための待ち時間(秒)。作業が終われば、これより早く起こされる。
SATURATED_WAIT = 300.0


class Monitor:
    """ON のあいだ、interval 秒ごとに Project を確認する。"""

    def __init__(self, orchestrator: Orchestrator, interval: float = 120.0):
        self._o, self._interval = orchestrator, interval
        self._stop = threading.Event()
        self._wake = threading.Event()   # 「今すぐ確認」や作業の完了で、待ちを切り上げる
        self._o.on_finish = self.check_now   # 作業が終わったら、待たずにすぐ次を確認する
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """監視を始める。すでに動いていれば何もしない(二重起動しない)。"""
        self._stop.clear()   # 停止待ちの途中で ON に戻したときも、そのまま続ける
        if self.running:
            return
        self._thread = threading.Thread(target=self._loop, name="monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """新規の起動を止める。実行中の作業は終わるまで続く。"""
        self._stop.set()
        self._wake.set()

    def check_now(self) -> None:
        """待たずに、すぐ確認する(監視が ON のときだけ効く)。"""
        self._wake.set()

    def stop_running(self) -> bool:
        """実行中の AI を止める(監視の ON/OFF とは別の操作)。"""
        return self._o.stop_running()

    def reopen(self, key: str) -> bool:
        """Blocked の Issue を実装待ちへ戻し、すぐ確認する。"""
        ok = self._o.reopen(key)
        if ok:
            self._wake.set()
        return ok

    def _loop(self) -> None:
        try:
            self._o.recover()
        except Exception as e:  # noqa: BLE001
            self._o.log(f"復旧の確認に失敗しました: {e}")
        while not self._stop.is_set():
            wait = self._interval
            if getattr(self._o, "saturated", lambda: False)():
                # 3 つの工程がすべて作業中。確認しても始められないので、確認を省く(作業が終われば起こされる)
                self._wake.wait(max(self._interval, SATURATED_WAIT))
                self._wake.clear()
                continue
            try:
                self._o.tick()
            except Exception as e:  # noqa: BLE001 - 一時的な通信失敗などで止まらない
                self._o.log(f"確認に失敗しました: {e}")
                if "rate limit" in str(e).lower():
                    # GitHub の呼び出し回数が上限。叩き続けると回復が遅れるので、間隔をあけて待つ
                    wait = max(self._interval, RATE_LIMIT_WAIT)
            else:
                # 作業が無いときは間隔を長くする(Orchestrator が決める)
                wait = getattr(self._o, "next_wait", lambda: self._interval)()
            self._wake.wait(wait)
            self._wake.clear()
