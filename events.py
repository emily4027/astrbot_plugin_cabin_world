"""小屋事件紀錄：jsonl 追加、只留最近 N 筆，id 單調遞增（重開機不重複、不重送）。

data 只放代碼與數字，不放群友資料。
"""

import json
import os
from pathlib import Path
import time

KINDS = ("sleep", "wake", "bought", "saved", "shift_start", "shift_end", "caught_fish")


def _atomic_write(path, text):
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class EventLog:
    def __init__(self, directory, keep=500, clock=time.time):
        self.path = Path(directory) / "events.jsonl"
        self.state_path = Path(directory) / "events_state.json"
        self.keep, self._clock = keep, clock
        self._rows = self._load()
        self._next = (self._rows[-1]["id"] if self._rows else 0) + 1
        self.state = self._load_state()

    def _load(self):
        rows = []
        try:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return rows
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue  # 壞行略過（例：寫到一半斷電）
            if (isinstance(row, dict) and type(row.get("id")) is int and isinstance(row.get("kind"), str)
                    and (not rows or row["id"] > rows[-1]["id"])):
                rows.append(row)
        return rows[-self.keep:]

    def _load_state(self):
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_state(self):
        _atomic_write(self.state_path, json.dumps(self.state, ensure_ascii=False))

    def append(self, kind, data=None, t=None):
        row = dict(id=self._next, t=self._clock() if t is None else t, kind=kind, data=dict(data or {}))
        self._next += 1
        self._rows.append(row)
        with self.path.open("ab+") as handle:  # 二進位：尾端截在多位元組字元中間也不會解碼失敗
            handle.seek(0, os.SEEK_END)
            if handle.tell():  # 上次寫到一半斷電、最後一行沒換行：先補換行，免得吃掉這筆
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    handle.write(b"\n")
            handle.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
        if len(self._rows) > self.keep + 100:  # 超過一點才整理，不用每次都重寫
            self._rows = self._rows[-self.keep:]
            _atomic_write(self.path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self._rows))
        return row["id"]

    @property
    def last_id(self):
        return self._next - 1

    def since(self, cursor=0, limit=50):
        cursor = cursor if type(cursor) is int and cursor >= 0 else 0
        limit = min(max(limit if type(limit) is int else 50, 1), 200)
        if cursor > self.last_id:  # 訂閱者的游標比我們新（資料被清過）：重設到現在，不卡住
            return dict(cursor=self.last_id, events=[])
        rows = [row for row in self._rows if row["id"] > cursor][:limit]
        return dict(cursor=rows[-1]["id"] if rows else cursor, events=[dict(row) for row in rows])
