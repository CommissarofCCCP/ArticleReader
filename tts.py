import asyncio
import os
import tempfile
import threading
import time
from typing import Optional, Callable

import ctypes
import edge_tts


def _mci_send(cmd: str) -> tuple[int, str]:
    buf = ctypes.create_unicode_buffer(256)
    err = ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, 0)
    return err, buf.value


class _MCIPlayer:
    def __init__(self):
        self.alias: Optional[str] = None

    def open(self, path: str, alias: str) -> bool:
        self.close()
        err, _ = _mci_send(f'open "{path}" alias {alias}')
        if err != 0:
            err, _ = _mci_send(f'open "{path}" type mpegvideo alias {alias}')
        self.alias = alias if err == 0 else None
        if self.alias:
            _mci_send(f"set {self.alias} time format milliseconds")
        return self.alias is not None

    def play(self):
        if not self.alias:
            return False
        err, _ = _mci_send(f"play {self.alias}")
        return err == 0

    def stop(self):
        if self.alias:
            _mci_send(f"stop {self.alias}")

    def mode(self) -> str:
        if not self.alias:
            return ""
        _, res = _mci_send(f"status {self.alias} mode")
        return (res or "").strip().lower()

    def close(self):
        if self.alias:
            _mci_send(f"close {self.alias}")
            self.alias = None


class TTSPlayer:
    """
    使用 edge-tts 在线合成中文语音（默认 zh-CN-XiaoxiaoNeural），输出临时 MP3，
    通过 Windows MCI 播放（可停止）。
    """
    def __init__(self, rate: int = 0, volume: float = 0.0, voice_name_substr: Optional[str] = None):
        self._rate_pct = 0   # -50..+50
        self._vol_pct = 0    # -50..+50
        self._voice = voice_name_substr or "zh-CN-XiaoxiaoNeural"

        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._player: Optional[_MCIPlayer] = None
        self._on_complete_callback: Optional[Callable] = None

        if isinstance(rate, int):
            self.set_rate(rate)
        if isinstance(volume, (int, float)):
            self.set_volume(volume)

    @property
    def _rate_str(self) -> str:
        v = max(-50, min(50, int(self._rate_pct)))
        return f"{v:+d}%"

    @property
    def _vol_str(self) -> str:
        v = max(-50, min(50, int(self._vol_pct)))
        return f"{v:+d}%"

    def set_voice(self, voice: str):
        """设置发音人，示例：zh-CN-XiaoxiaoNeural、zh-CN-YunxiNeural 等。"""
        if voice and isinstance(voice, str):
            self._voice = voice.strip()

    async def _synthesize(self, text: str, outpath: str):
        communicate = edge_tts.Communicate(
            text=text,
            voice=self._voice,
            rate=self._rate_str,
            volume=self._vol_str,
        )
        await communicate.save(outpath)

    def speak(self, text: str, on_complete: Optional[Callable] = None):
        """
        朗读文本，可选提供朗读完成后的回调函数
        
        Args:
            text: 要朗读的文本
            on_complete: 朗读完成后的回调函数（可选）
        """
        if not text:
            return

        # 避免死锁：先在未持锁状态下停止，再创建新线程
        self.stop()
        
        # 保存回调
        self._on_complete_callback = on_complete

        def run():
            outpath: Optional[str] = None
            player = _MCIPlayer()
            try:
                self._stop_event.clear()
                with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as f:
                    outpath = f.name
                asyncio.run(self._synthesize(text, outpath))
                if self._stop_event.is_set():
                    return

                alias = f"tts_{int(time.time()*1000)}"
                if not player.open(outpath, alias):
                    return
                with self._lock:
                    self._player = player
                if not player.play():
                    return

                # 播放直到结束或被停止
                completed_normally = True
                while not self._stop_event.is_set():
                    mode = player.mode()
                    if mode in ("stopped", "stop", "not ready"):
                        break
                    time.sleep(0.1)
                    
                # 如果是被外部停止的，不算正常完成
                if self._stop_event.is_set():
                    completed_normally = False
            except Exception:
                completed_normally = False
            finally:
                try:
                    player.stop()
                except Exception:
                    pass
                try:
                    player.close()
                except Exception:
                    pass
                with self._lock:
                    self._player = None
                if outpath and os.path.exists(outpath):
                    try:
                        os.remove(outpath)
                    except Exception:
                        pass
                
                # 如果正常完成且有回调，执行回调
                callback = self._on_complete_callback
                if completed_normally and callback:
                    try:
                        callback()
                    except Exception:
                        pass

        t = threading.Thread(target=run, daemon=True)
        with self._lock:
            self._thread = t
        t.start()

    def stop(self):
        """停止当前朗读"""
        self._stop_event.set()
        with self._lock:
            if self._player:
                try:
                    self._player.stop()
                    self._player.close()
                except Exception:
                    pass
            self._player = None
            self._thread = None
        # 清除回调，避免意外触发
        self._on_complete_callback = None

    def set_rate(self, rate: int):
        try:
            self._rate_pct = int(rate)
        except Exception:
            self._rate_pct = 0

    def set_volume(self, volume: float):
        try:
            self._vol_pct = int(volume)
        except Exception:
            self._vol_pct = 0