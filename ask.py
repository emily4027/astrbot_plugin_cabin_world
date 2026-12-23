"""聽懂「你現在在哪邊」「你在幹嘛」這種平常問法。純函式，不呼叫模型。

寧可漏掉也不要認錯：整句拆開後，問句那一段要「從頭到尾」都是在問她現在，才算數。
例：「你在哪學的」「你在幹嘛一直貼圖」「小明在哪」「你昨天在哪」都不算。
"""

import re
import unicodedata

WHERE, DOING, HOME, TOWN = "where", "doing", "home", "town"
MAX_LENGTH = 40  # 比這長的多半在講別的事
_SAME = str.maketrans("妳您干么里裏边兒儿现这请问话说吗罗过参观镇东鱼让带给图间还觉个们阿诶啰喽对诉着长样无时内", "你你幹麼裡裡邊裡裡現這請問話說嗎囉過參觀鎮東魚讓帶給圖間還覺個們啊誒囉嘍對訴著長樣無時內")
_TAIL = r"(?:呀|啊|呢|喔|哦|噢|啦|吧|了|嘛|耶|欸|捏|咧|囉|內|勒)*"
_NOW = r"(?:現在|目前|此刻|這時候|這個時間)?"
_YOU = f"{_NOW}你{_NOW}"  # 一定要有「你」或她的名字：「現在在哪」多半在問包裹、檔案
_BE = r"(?:人)?(?:正|還|又|都)?(?:在|待在|跑到|跑去|跑|去)"
_LEAD = r"(?:(?:欸|誒|嘿|嗨|喂|安安|哈囉|那|所以|話說|請問|對了|偷偷問|想問|問一下|我想知道|告訴我|跟我說|說說)(?:一下)?)*"
_SPOT = r"(?:哪裡去|哪去|哪裡|哪邊|哪個地方|哪|什麼地方)"
_THING = r"(?:幹嘛|幹麻|幹麼|幹嗎|幹什麼|幹啥|做什麼|做啥|做些什麼|忙什麼|忙啥|忙些什麼|玩什麼)"
_STATE = r"(?:在家|在外面|在上班|在打工|在忙|在睡覺|在海邊|在鎮上)"
_LOOK = r"(?:(?:我|讓我|給我|帶我|可以|可不可以|能不能|能|想|要|來|去|再)*(?:看看|看一下|看|參觀一下|參觀|逛逛))"
_ASK = {
    WHERE: re.compile(f"{_LEAD}{_YOU}{_BE}{_SPOT}(?:{_THING})?{_TAIL}|{_LEAD}{_YOU}人(?:在哪裡|在哪|呢){_TAIL}"),
    DOING: re.compile(f"{_LEAD}{_YOU}(?:是)?(?:正|還|又)?在{_THING}{_TAIL}"
                      f"|{_LEAD}{_YOU}(?:有|還|是不是|有沒有)?{_STATE}嗎{_TAIL}|{_LEAD}{_YOU}(?:在不在家|睡了嗎|睡著了嗎){_TAIL}"),
    HOME: re.compile(f"{_LEAD}{_LOOK}你(?:的|家的|現在的)?(?:小屋|房間|家){_NOW}(?:長怎樣|長什麼樣子)?(?:嗎)?{_TAIL}"),
    TOWN: re.compile(f"{_LEAD}{_LOOK}(?:你們(?:的|那邊的)?)?(?:鎮上|小鎮)(?:的)?(?:地圖)?(?:嗎)?{_TAIL}|{_LEAD}小鎮(?:的)?地圖給我看(?:看|一下)?{_TAIL}"),
}
# 跟問句一起出現也無妨的招呼；問句以外還有別的內容，就只回答、不貼圖（可能是在抱怨）
_HELLO = re.compile(r"(?:欸|誒|嘿|嗨|哈囉|哈嘍|喂|早|早安|午安|晚安|安安|你好|嗨嗨|哈|呵|嘻|好奇|我好奇|在嗎|你在嗎|哈哈|嘿嘿|嗯|痾|呃|想你了|我想你了|好無聊|我好無聊"
                    r"|好奇問一下|我回來了)*" + _TAIL)


def plain(text):
    """換成同一種寫法；拿掉表情符號、顏文字、平台自訂表情。"""
    text = re.sub(r"<a?:\w+:\d+>|:[a-z0-9_]+:|[(（][^\u4e00-\u9fff()（）]*[)）]", " ", text.translate(_SAME).replace("什么", "什麼"))
    return "".join(ch for ch in text if unicodedata.category(ch) not in ("So", "Sk", "Cs", "Cf", "Mn"))


def _clauses(text, names):
    for name in sorted({plain(str(name)).strip() for name in names} - {""}, key=len, reverse=True):
        head = rf"(?:(?<!\w)|(?<=[欸誒嘿嗨喂安囉])){re.escape(name)}"
        text = re.sub(rf"{head}[\s，,、~～]*(?=(?:現在|目前)?(?:正|還)?(?:在(?!嗎)|人|跑|去))", "你", text)  # 「大肥魚在哪」＝問她
        text = re.sub(rf"{head}(?={_NOW}你|我|給|讓|帶|看|想|可以|可不可以|能|那|所以|話說|請問|欸|誒|嘿|嗨|在嗎|小鎮|\W|$)", "，", text)
    return [part for part in (re.sub(r"[~～^_…]+", "", part) for part in re.split(r"[，,。.！!？?、；;：:\s]+", text)) if part]


def understand(text, names=()):
    """回 (在問什麼, 可不可以貼圖)；不是在問她現在就回 ("", False)。"""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_LENGTH or text.lstrip().startswith("/"):
        return "", False
    if re.search(r"https?://|「|『|\"|“|<@|\[|^\s*>", text):  # 轉貼、引用別人的話、另外 @ 了別人：不是在問她
        return "", False
    clean = plain(text)
    parts = _clauses(clean, names)
    kinds = [next((kind for kind, ask in _ASK.items() if ask.fullmatch(part)), "") for part in parts]
    first = next((index for index, kind in enumerate(kinds) if kind), None)
    if first is None or any(not _HELLO.fullmatch(part) for part in parts[:first]):
        return "", False  # 問句前面還有別的：可能在叫別人（「小明，你在幹嘛」）或轉述（「他說：你在哪」）
    kind = next(want for want in (HOME, TOWN, WHERE, DOING) if want in kinds)
    more = any(not kinds[index] and not _HELLO.fullmatch(part) for index, part in enumerate(parts))
    # 「你在幹嘛！」「你在幹嘛啦」多半是在唸她：照樣回答，但不貼圖
    scolding = kind in (WHERE, DOING) and not re.search(r"[?？]", clean) and bool(re.search(r"[!！]|啦", clean))
    return kind, not more and not scolding
