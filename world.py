"""小屋世界的交易流程，與 AstrBot 接線分開。"""

from datetime import date, timedelta
from .local_time import local_time

from . import bucket, garden, jobs
from .economy import (FESTIVAL_BUYS, FLOWERS, ITEMS, JOBS, STALL, candidates, decision_object, pick_error, wanted,
                      week_start, work_plan)
from .ledger import day_key


class World:
    def __init__(self, ledger, economy, *, phase2_enabled=True):
        self.ledger = ledger
        self.economy = economy
        self.prices = economy["prices"]
        self.phase2_enabled = phase2_enabled
        self.on_event = None  # 外部掛的事件回呼 (kind, code, now)；只在買家具、存夠錢時呼叫
        if phase2_enabled:
            with self.ledger.connect(write=True) as conn:
                garden.migrate_seeds(self.ledger, conn)

    def goal(self, conn, inventory=None, placements=None):
        if inventory is None:
            inventory, placements = self.ledger.holdings(conn)
        available = {code for code, item in ITEMS.items()
                     if item.slot and code not in inventory and item.slot not in placements}
        selected = self.ledger.get(conn, "goal")
        if selected in available:
            return selected
        return min(available, key=lambda code: (self.prices[code], code), default="")

    def _queue(self, conn, kind, code, now=None):
        pending = self.ledger.get(conn, "announcements", [])
        self.ledger.put(conn, "announcements", [*pending, [kind, code, now]])
        if self.on_event:
            try:
                self.on_event(kind, code, now)
            except Exception:  # 事件送不出去不能影響帳本
                pass

    def requeue(self, items):
        """閘門暫時不讓講（睡覺、維護、額度）的公告放回去，下次再試。"""
        if not items:
            return
        with self.ledger.connect(write=True) as conn:
            pending = self.ledger.get(conn, "announcements", [])
            self.ledger.put(conn, "announcements", [*items, *pending])

    def take_announcements(self):
        with self.ledger.connect(write=True) as conn:
            pending = self.ledger.get(conn, "announcements", [])
            if pending:
                self.ledger.put(conn, "announcements", [])
            return pending

    def _track_goal(self, conn, now, goal):
        current = self.ledger.get(conn, "affordable_goal")
        if not goal or self.ledger.balance(conn) < self.prices[goal]:
            if current is not None:
                self.ledger.put(conn, "affordable_goal", None)
            return
        if not current or current["code"] != goal:
            self.ledger.put(conn, "affordable_goal", dict(code=goal, since=now))
        if self.ledger.post(conn, f"goal_reached:{goal}", now, "goal_reached", item=goal):
            self._queue(conn, "goal_reached", goal, now)

    def tick(self, now, life, plan, today_fish, *, plan_hook):
        local = local_time(now)
        day = local.date().isoformat()
        entry = jobs.active_entry(plan, local)
        with self.ledger.connect(write=True) as conn:
            audit_ok = self.ledger.audit_due(conn, now)
            self.ledger.post(conn, f"allowance:{day}", now, "allowance", self.economy["allowance"])
            if plan_hook:
                # 先結束上一班。當前時段的取樣和漁獲屬於新時段。
                jobs.settle_due(self.ledger, conn, self.economy, now)
                jobs.register_shifts(conn, plan, local, self.economy["min_shift"])
                shift = jobs.observe_shift(conn, now, local, entry, life.get("use"))
                jobs.observe_catches(self.ledger, conn, local, entry, life.get("use"), today_fish,
                                     shift, self.economy["fish_prices"], phase2=self.phase2_enabled)
                if self.phase2_enabled:
                    garden.advance(self.ledger, conn, now, self.economy, life)
                    bucket.resolve(self.ledger, conn, now, self.economy, {}, expired=True)
                    if plan.get("day") == day and plan.get("source") == "fallback" and plan.get("items"):
                        bucket.resolve(self.ledger, conn, now, self.economy, {})
                        garden.harvest(self.ledger, conn, now, {}, self.ledger.get(conn, f"harvest_offer:{day}", []))
                jobs.charge_food(self.ledger, conn, self.economy, now, local, entry, life,
                                 phase2=self.phase2_enabled)
                if life.get("use") in FESTIVAL_BUYS:
                    self._buy_festival(conn, now, day, FESTIVAL_BUYS[life["use"]])
            goal = self.goal(conn)
            self._track_goal(conn, now, goal)
            if plan_hook and plan.get("day") == day and plan.get("source") == "fallback" and plan.get("items"):
                self._fallback_buy(conn, now, goal)
            return audit_ok

    def _buy_festival(self, conn, now, day, code):
        """節日買蛋糕、煙火，一天各一次；錢不夠就鄰居一起出，帳本照樣留一筆。"""
        price = self.prices[code]
        if price > self.ledger.balance(conn):
            self.ledger.post(conn, f"{code}:{day}", now, f"festival_{code}", item=code, note="餘額不足，鄰居一起出錢")
        else:
            self.ledger.post(conn, f"{code}:{day}", now, f"festival_{code}", -price, code)

    def _work_caps(self, conn, day, wants, balance):
        """今天最多幾班、這週幾班、想打工的程度；上限記在 job_cap，結算照這個算。"""
        daily, weekly, eager = work_plan(self.economy, len(wants), sum(self.prices[code] for code in wants) - balance)
        told = self.ledger.get(conn, "job_cap") or {}
        if told.get("day") == day:  # 同一天重排：上限只升不降，早上排好的第二班才不會做白工
            daily, weekly = max(daily, told["daily"]), max(weekly, told["weekly"])
        self.ledger.put(conn, "job_cap", dict(day=day, daily=daily, weekly=weekly))
        return daily, weekly, eager

    def auto_work(self, now):
        """內建作息今天排幾班：(日期, 班數, 想打工的程度, 能不能擺攤)。一天只決定一次，重開機不變。"""
        day = day_key(now)
        with self.ledger.connect(write=True) as conn:
            told = self.ledger.get(conn, "auto_work") or {}
            if told.get("day") != day:
                if told:
                    self.ledger.put(conn, f"auto_work:{told['day']}", told)
                told = self.ledger.get(conn, f"auto_work:{day}", {})
            if not told:
                jobs.settle_due(self.ledger, conn, self.economy, now)  # 關機時到期的班先結算，才知道這週剩幾班
                daily, weekly, eager = self._work_caps(conn, day, wanted(*self.ledger.holdings(conn)),
                                                       self.ledger.balance(conn))
                told = dict(day=day, shifts=jobs.shifts_left(conn, day, daily, weekly), eager=eager,
                            stall=jobs.stall_open(conn, self.economy, day))
                self.ledger.put(conn, "auto_work", told)
        return day, told["shifts"], told["eager"], told.get("stall", True)

    def plan_extension(self, day, now):
        if day != day_key(now):
            return {"choices": {}, "prompt": ""}
        with self.ledger.connect(write=True) as conn:
            if self.phase2_enabled:
                garden.migrate_seeds(self.ledger, conn)
                garden.advance(self.ledger, conn, now, self.economy, {})
                bucket.resolve(self.ledger, conn, now, self.economy, {}, expired=True)
            inv, placements = self.ledger.holdings(conn)
            goal = self.goal(conn, inv, placements)
            balance = self.ledger.balance(conn)
            choices = {}
            wants = wanted(inv, placements)
            daily, weekly, eager = self._work_caps(conn, day, wants, balance)
            left = jobs.shifts_left(conn, day, daily, weekly)
            stall = jobs.stall_open(conn, self.economy, day)
            choices.update({(place, obj, use): label for use, (place, obj, label) in JOBS.items()
                            if (stall if use == STALL else left)})
            for code in placements.values():
                item = ITEMS[code]
                if item.activity:
                    use, label = item.activity
                    choices[("xjhome", code, use)] = label
            key = f"candidates:{day}"
            offered = candidates(self.economy, balance, inv, placements, goal,
                                 phase2_day=day if self.phase2_enabled else None)
            self.ledger.put(conn, key, offered)
            target = f"{ITEMS[goal].name}（{goal}，還差 {max(self.prices[goal] - balance, 0)} 元）" if goal else "無"
            menu = "、".join(f"{ITEMS[code].name}（{code}，{self.prices[code]} 元）" for code in offered)
            goals = "、".join(f"{item.name}（{code}）" for code, item in ITEMS.items()
                             if item.slot and item.slot not in placements and code not in inv)
            work = self._work_prompt(left, stall, eager, len(wants))
            prompt = (f"{work}【小屋帳本】存款 {balance} 元。存錢目標：{target}。採買候選：{menu or '無'}。"
                      f"可存的家具：{goals or '無'}。可以不買，也可以不換目標，每週最多換一次。")
            if self.phase2_enabled:
                if any(state and not state["withered"] for state in garden.plots(self.ledger, conn).values()):
                    choices[garden.WATER_CHOICE] = "到前院澆花"
                prompt += self._phase2_prompt(conn, now, inv, placements)
            else:
                prompt += ("若要買候選或更換目標，在行程 JSON 陣列末尾加"
                           '{"buy":"代碼或空字串","goal":"家具代碼或空字串","why":"20 字內"}。')
            return {"choices": choices, "prompt": prompt}

    def _work_prompt(self, left, stall, eager, wants):
        """打工與擺攤的說明：想買的越多，講得越想賺錢。"""
        text = ""
        if left:
            pay = "、".join(f"{JOBS[use][2]} {self.economy['wages'][use]} 元" for use in JOBS if use != STALL)
            text = f"今天可以打工（use 開頭是 job_ 的選項）。薪水照時數算，一小時：{pay}；一班 60～120 分鐘，做完才有薪水。"
            text += (f"妳想買的家具還有 {wants} 樣、錢還不夠，今天很想賺錢：排 {'1～2' if left > 1 else left} 班，每班 90～120 分鐘；"
                     "但別整天都在工作，留兩三段時間做喜歡的事。" if eager == 2
                     else "還有想買的家具：今天排一班，90～120 分鐘。" if eager
                     else f"想打工最多排 {left} 班，想休息也可以不排。")
        if stall:
            text += ("想的話，沒打工的空檔可以去海邊擺攤（job_stall），不算打工的班數，賣貝殼小物，也把水桶裡的魚照原價賣掉"
                     f"{'；先釣魚再擺攤賺更多' if self.phase2_enabled else ''}，下雨不能擺。")
        return text

    def _phase2_prompt(self, conn, now, inventory, placements):
        day = day_key(now)
        counts = bucket.counts(conn, day, self.economy)
        fish = "、".join(f"{name}×{count}" for name, count in counts.items())
        water_bucket = (f"水桶裡有：{fish}（sell 賣 {self.economy['free_sell_percent']}% 價，每日最多"
                        f" {self.economy['free_sell_cap']} 元；keep 帶回魚缸；eat 料理抵點心；"
                        "stall 留到今天擺攤原價賣，今天有排擺攤才選）。" if fish else "")
        mates = len(bucket.tank(conn))
        tank = f"缸友 {mates}/{bucket.capacity(conn, self.economy)}。" if fish or mates else ""
        codes = "、".join(code for code in placements.values() if code in ITEMS)
        move = f"可換家具位置（move 0～2）：{codes}。" if codes else ""
        yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        feedback = self.phase2_feedback(conn, yesterday)
        feedback = f"昨天：{feedback}。" if feedback else ""
        garden_text = garden.prompt(self.ledger, conn, now, self.economy, inventory)
        # 記下這次提示裡給她看的可收成花，決定只套用在這批（等待回應期間新開的花留到下次）
        self.ledger.put(conn, f"harvest_offer:{day}", garden.ready_ids(self.ledger, conn))
        return (f"\n{water_bucket}{tank}{garden_text}{move}{feedback}\n"
                "在行程 JSON 陣列末尾可加一個決定物件 "
                '{"buy":"","goal":"","why":"","fish":{},"plant":{},"flowers":{},"move":{},"clear":[]}。'
                'buy 必須有（可空），其他可省。fish 用魚種當鍵，flowers 用花圃號碼字串當鍵，'
                'plant 填 seed 和 plot，move 填 item 和 pos，clear 填枯萎的 plot 編號陣列。')

    def phase2_feedback(self, conn, day):
        rows = conn.execute("""
            SELECT kind, COUNT(*) AS count, SUM(amount) AS amount,
                   MAX(note='沒特別決定') AS defaulted FROM ledger WHERE day=? AND kind IN
                   ('fish_sell','fish_keep','fish_eat','flower_bloom','flower_wither',
                    'flower_sell','flower_vase','garden_plant','flower_keep','move')
            GROUP BY kind
        """, (day,)).fetchall()
        notes = []
        labels = {"fish_sell": "賣魚得 {amount} 元", "fish_keep": "添了 {count} 尾缸友",
                  "fish_eat": "做了 {count} 份魚料理", "flower_bloom": "開了 {count} 朵花",
                  "flower_wither": "{count} 塊花圃乾枯", "flower_sell": "賣花得 {amount} 元",
                  "flower_vase": "剪花插進花瓶", "garden_plant": "種了花", "flower_keep": "花留在花圃",
                  "move": "挪了家具"}
        for row in rows:
            line = labels[row["kind"]].format(**row)
            notes.append(line + ("（沒特別決定）" if row["defaulted"] else ""))
        return "；".join(notes)

    def _move(self, conn, now, move):
        key = f"move:{day_key(now)}"
        if move == {} or self.ledger.entry(conn, key):
            return
        _, placements = self.ledger.holdings(conn)
        if (not isinstance(move, dict) or move.keys() != {"item", "pos"} or move["item"] not in placements.values()
                or type(move["pos"]) is not int or not 0 <= move["pos"] <= 2):
            self.ledger.reject(conn, now, "move", "invalid_move")
            return
        code, pos = move["item"], move["pos"]
        self.ledger.post(conn, key, now, "move", item=code, note=str(pos))
        self.ledger.put(conn, f"position:{code}", pos)

    def _buy(self, conn, now, code, goal, offered):
        inv, placements = self.ledger.holdings(conn)
        unavailable = {"flower_seeds"} if self.phase2_enabled else FLOWERS
        if code in unavailable:
            return "", "not_candidate"
        reason = pick_error(self.economy, code, offered, self.ledger.balance(conn), inv, placements)
        if reason:
            return "", reason
        key = f"buy:{day_key(now)}"
        if not self.ledger.post(conn, key, now, "buy", -self.prices[code], code):
            return "", "already_bought"
        slot = ITEMS[code].slot
        self.ledger.add_item(conn, code, slot)
        if slot:
            self._queue(conn, "bought", code, now)
            if code == goal:
                self.ledger.put(conn, "goal", "")
        return code, ""

    def _change_goal(self, conn, now, code, goal):
        inv, placements = self.ledger.holdings(conn)
        if code not in ITEMS or not ITEMS[code].slot or code in inv or ITEMS[code].slot in placements:
            return "invalid_goal"
        if code != goal:
            key = f"goal_changed:{week_start(day_key(now))}"
            if not self.ledger.post(conn, key, now, "goal_changed", item=code):
                return "goal_weekly_cap"
            self.ledger.put(conn, "goal", code)
        return ""

    def _fallback_buy(self, conn, now, goal):
        tracked = self.ledger.get(conn, "affordable_goal")
        if (goal and tracked and tracked["code"] == goal
                and now - tracked["since"] > self.economy["fallback_days"] * 86400):
            bought, reason = self._buy(conn, now, goal, goal, [goal])
            self._track_goal(conn, now, self.goal(conn))
            return bought, reason
        return "", "fallback"

    def plan_picked(self, day, raw, source, now):
        if day != day_key(now) or source not in {"ai", "fallback"}:
            return dict(bought="", goal="", reason="invalid_plan")
        with self.ledger.connect(write=True) as conn:
            goal = self.goal(conn)
            self._track_goal(conn, now, goal)
            if self.phase2_enabled:
                garden.migrate_seeds(self.ledger, conn)
                garden.advance(self.ledger, conn, now, self.economy, {})
                bucket.resolve(self.ledger, conn, now, self.economy, {}, expired=True)
            if source == "fallback":
                if self.phase2_enabled:
                    bucket.resolve(self.ledger, conn, now, self.economy, {})
                    garden.harvest(self.ledger, conn, now, {}, self.ledger.get(conn, f"harvest_offer:{day}", []))
                bought, reason = self._fallback_buy(conn, now, goal)
            else:
                bought, buy_error, goal_error = "", "", ""
                try:
                    pick = decision_object(raw)
                    if self.phase2_enabled and pick and "buy" not in pick:
                        raise ValueError("決定物件缺少 buy")
                except (ValueError, RecursionError):
                    pick, buy_error = {}, "invalid_pick"
                code, target = pick.get("buy", ""), pick.get("goal", "")
                if not isinstance(code, str):
                    code, buy_error = "", "invalid_buy"
                if not isinstance(target, str):
                    target, goal_error = "", "invalid_goal"
                if not isinstance(pick.get("why", ""), str):
                    self.ledger.reject(conn, now, "why", "invalid_why")
                if pick.keys() - {"buy", "goal", "why", "fish", "plant", "flowers", "move", "clear"}:
                    self.ledger.reject(conn, now, "decision", "unknown_field")
                if code:
                    entry = self.ledger.entry(conn, f"buy:{day}")
                    if entry:
                        buy_error = "already_bought"
                    else:
                        offered = self.ledger.get(conn, f"candidates:{day}", [])
                        bought, buy_error = self._buy(conn, now, code, goal, offered)
                if target:
                    goal_error = self._change_goal(conn, now, target, self.goal(conn))
                if self.phase2_enabled:
                    bucket.resolve(self.ledger, conn, now, self.economy, pick.get("fish", {}))
                    garden.harvest(self.ledger, conn, now, pick.get("flowers", {}), self.ledger.get(conn, f"harvest_offer:{day}", []))
                    garden.clear(self.ledger, conn, now, pick.get("clear", []))
                    garden.plant(self.ledger, conn, now, pick.get("plant", {}))
                    self._move(conn, now, pick.get("move", {}))
                for field, error in (("buy", buy_error), ("goal", goal_error)):
                    if error and error != "already_bought":
                        self.ledger.reject(conn, now, field, error)
                reason = buy_error or goal_error
            goal = self.goal(conn)
            self._track_goal(conn, now, goal)
            return dict(bought=bought, goal=goal, reason=reason)
