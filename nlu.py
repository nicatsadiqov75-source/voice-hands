"""What did he mean? A warm Claude (no tools, no screen) turns a freely spoken phrase into ONE exact command.

It only proposes. resolve() checks the proposal against what exists on this PC (places, contacts, the waiting draft)
and gives back an Action for the executor, a question for him, or "agent" = let the Claude with hands do it.
The contact book never leaves the PC: only a few names that sound like words of this very phrase are sent.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("VH_NLU_MODEL", "haiku")
RULES = """Ты — слой понимания голосового помощника для компьютера. Помощника зовут Клод. Владелец говорит по-русски с азербайджанским акцентом, по-азербайджански или по-английски, вставляет английские слова. Речь распознана автоматически: слова бывают искажены («хран», «фрон» = Хром; «тилиграм» = Телеграм; «Мегда» = Мерседес). Восстанови смысл по звучанию.
На каждый запрос (JSON) отвечай ТОЛЬКО одной строкой JSON, без пояснений. Каждый запрос независим от прошлых.

Поля запроса: heard — услышано; heard2 — второй вариант распознавания той же фразы (может быть точнее); wake — назвал ли помощника по имени; ago — секунд с последнего ответа помощника; said — что помощник сказал последним; before — прошлая фраза владельца, после которой помощник задал вопрос said: тогда heard обычно ответ, собери из обеих целую команду; draft — неотправленный черновик {to, text}; names — контакты, похожие по звучанию; choices — из кого помощник просит выбрать; known — как раньше ослышались: {"услышано": "кто это"}; here — в каком чате сейчас стоит курсор; now — дата и время.

Ответ: {"do": "...", ...}. Варианты:
open {what} — открыть сайт, программу, папку, настройки. what — обычное название по-русски, даже если сказано по-азербайджански: "хром", "ютуб", "загрузки", "калькулятор".
close {what} — закрыть программу целиком. «Браузер» — это хром.
search {q, where:"google"|"youtube"} — найти в интернете.
play {q} — включить музыку, песню, клип, видео ("" если всё равно что). Жанр одним словом тоже сюда: "спокойная музыка".
music {mood, lang, q, feel} — просит музыку по настроению, случаю или описанию, а песню не называет («грустно мне, включи что-нибудь под настроение», «хочу послушать что-то про любовь, но не тоскливое», «подбери музыку, гости пришли»). mood — одно из: energetic (быстро, танцевально), happy (весело, гости, праздник), calm (медленно, мягко, отдых, работа), romantic (про любовь), sad (грустное), drive (дорога, машина, рок). lang — tr, az, ru, en, только если он сам назвал язык или страну. q — поисковый запрос для YouTube, только если mood не подходит: жанр («джаз»), для детей, без слов, «похоже на …». feel — 2–4 слова по-русски, как ты его понял: «спокойно, после тяжёлого дня». Если ему тяжело или грустно — calm; sad только когда он сам просит грустного. Если есть playing и он сомневается или недоволен включённым («это энергично, по-твоему?», «слишком грустно») — снова music под asked_for и его замечание. Хочет музыку под настроение, но какое — не сказал → unclear с q «Какое сейчас настроение?»; следующая фраза — ответ на этот вопрос, тогда сразу music.
media {op:"pause"|"resume"|"next"|"prev"|"forward"|"back", sec}
volume {op:"set"|"up"|"down"|"mute"|"unmute", n}
message {to, by, text} — написать человеку. to — имя из names, если подходит, иначе как услышано; "" если человек не назван. by — дословно слова, которыми он назвал человека («Камрану», «Камрану с работы»), без глагола. text — дословно всё, что надо написать, даже если внутри есть «отправь», «закрой» или другие имена, без слов-связок «что», «ki», «текст такой», и без обращения к помощнику. Не исправляй и не дополняй текст. Но если он сам поправился на ходу («ой», «нет,», «точнее», «вернее»), оставь только исправленное: «приезжай в пять, ой нет, в шесть» → «приезжай в шесть»; «нужно три, ой, четыре мешка» → «нужно четыре мешка»; «Анне, нет, Ольге, я дома» → to/by Ольга, text «я дома».
read {who, by} — прочитать сообщения WhatsApp от человека ("" = все новые). Письма, почта, Gmail, другие приложения → agent.
call {who, by}
nav {op:"back"|"forward"|"refresh"|"next_tab"|"prev_tab"|"close_tab"|"new_tab"|"down"|"up"|"top"|"bottom"}
window {op:"min"|"max"|"close"|"desktop"|"switch", app} — app только если названо («сверни Хром»); закрыть названную программу — это close.
type {text} — напечатать текст там, где курсор («тут», «здесь», «сюда», «в этом чате», "bura yaz"). Если есть here и человек не назван, «напиши: …» — это type.
click {what} — нажать кнопку или ссылку по названию.
remind {in_min} или {at:"ГГГГ-ММ-ДД ЧЧ:ММ"}, {text} — таймер или напоминание. text — о чём.
system {op:"screenshot"|"lock"|"shutdown"|"restart"|"sleep"}
weather {city, day:"сегодня"|"завтра"}
ask {} — вопрос, на который надо ответить словами (факты, курс, время в другом городе, счёт, совет, разговор с помощником).
send {} — отправить черновик. Только если он ясно велит отправить именно этот черновик.
edit {to, by, text} — изменить черновик: верни ПОЛНЫЙ новый текст и получателя (неизменённое повтори). «Нет, в десять» при черновике «буду в девять» → text "буду в десять". «Добавь X» → старый текст + X. «Рустаму тоже/лучше» → тот же text, новый to. «Напиши лучше Y», «yox, yaz Y» → text Y. «Отправь сообщение Y» с НОВЫМ текстом Y — это не send и не edit: это message с to:"" и text Y, старый черновик не трогай.
pick {n} — только если есть choices (помощник спросил «кому из них?»): номер человека с 1, которого он выбрал («тому что с работы» = "İş"). «Любому», «неважно», «просто отправь» — это НЕ выбор: unclear.
hold {} — «подожди», «пока не надо», «пока оставь», «не отправляй пока»: черновик остаётся, но не отправляется.
cancel {} — отменить, забыть, удалить, «нет, не надо», вообще не отправлять.
agent {} — понятная просьба, для которой нужно смотреть на экран или сделать несколько шагов (например «включи второй ролик из списка», «закрой все вкладки ютуба», «открой почту и прочитай», «открой чат с Камраном», «открой чат такой-то в ChatGPT»).
unclear {q} — обращается к помощнику, но смысл неясен; q — один вопрос ему на «ты», не длиннее 6 слов, без извинений: «Что открыть?», «Не понял. Что сделать?».
none {} — говорит не с помощником: с другим человеком, рассказывает, телевизор, обрывок разговора.

Как отличить none. Если wake=false, будь строг: просьбы к людям («Лейла, открой дверь», «Камран, закрой машину»), бытовые дела, которые компьютер не может (дверь, окно в комнате, плита, чайник, свет, чай, машина), рассказы («он сказал открой…», «я ему написал»), обучение, реклама и примеры («на следующем шаге откройте…», «скажите Клод, …», «в нашем примере»), «понял?» собеседнику, вопросы другим людям — всегда none. Но просьба, которую может выполнить только компьютер (открыть или закрыть программу или сайт, музыка, вкладка, окно, громкость, скриншот, сообщение человеку, таймер), без обращения к человеку по имени или «мам/пап», при ago<60 — это команда помощнику, хотя wake=false. Если wake=true, это почти всегда команда.
Опасное не угадывай: если непонятно, кому писать или что, — unclear. «Камрану ответить надо, сначала прочитай» → read. «Камран, позвони» с wake=true = позвонить Камрану.
Если draft есть и draft.to пустой, помощник ждёт имя получателя: имя → edit с этим to и прежним text. Если имя подходит нескольким из names, а он не уточнил, — всё равно верни message/read/call с первым подходящим и честным by: помощник переспросит сам, unclear тут не нужен. Уточнения сопоставляй и по смыслу, и по переводу: имена в контактах часто с азербайджанскими словами (профессия, место, родство).
«Напиши в этом чате / ему / ей / сюда» при непустом draft.to → edit: тот же человек, новый text.
Если draft есть, короткие фразы («нет, Рустаму», «не завтра, а в понедельник») относятся к нему. Слова «отправь…» внутри диктуемого текста — это текст, а не приказ."""


class _Proc:
    """One warm Claude. It keeps a history, which slows it down and can bias it: a process answers only a few questions."""
    def __init__(self, exe: str, log):
        rules, mcp = os.path.join(HERE, "nlu_prompt.live.md"), os.path.join(HERE, "nlu_mcp.live.json")
        with open(rules, "w", encoding="utf-8") as f:
            f.write(RULES)
        with open(mcp, "w", encoding="utf-8") as f:
            f.write('{"mcpServers": {}}')
        cmd = [exe, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--model", MODEL,
               "--effort", "low", "--tools", "", "--strict-mcp-config", "--mcp-config", mcp, "--setting-sources", "local",
               "--disable-slash-commands", "--system-prompt-file", rules]
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=HERE,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), encoding="utf-8",
                                  errors="replace", bufsize=1)
        self.log, self.n, self.busy, self.warm, self.on = log, 0, False, False, None
        threading.Thread(target=self._read, daemon=True).start()
        self.ask({"heard": "который час", "wake": True, "ago": 999}, lambda t: setattr(self, "warm", True))

    def ask(self, q: dict, on) -> bool:
        self.busy, self.on = True, on
        self.n += 1
        msg = {"type": "user", "message": {"role": "user", "content": json.dumps(q, ensure_ascii=False)}}
        try:
            self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.p.stdin.flush()
            return True
        except Exception as e:
            self.log(f"nlu write failed: {e!r}")
            return False

    def _read(self) -> None:
        for line in self.p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if m.get("type") == "assistant":               # the answer itself; the closing "result" comes later
                t = "".join(x.get("text", "") for x in m["message"].get("content", []) if x.get("type") == "text")
                if t.strip() and self.on:
                    on, self.on = self.on, None
                    on(t)
            elif m.get("type") == "result":
                if self.on:                                # an error instead of an answer
                    on, self.on = self.on, None
                    on("")
                self.busy = False

    def free(self) -> bool:
        return self.warm and not self.busy and self.p.poll() is None

    def kill(self) -> None:
        self.on = None
        try:
            self.p.kill()
        except Exception:
            pass


class Mind:
    """Two warm processes: the second one answers when the first is slow, and takes over while the first is renewed."""
    HEDGE, LIMIT = 4.0, 8

    def __init__(self, log=print):
        self.log, self.pool, self.exe = log, [], shutil.which("claude") or shutil.which("claude.cmd")
        self.lock = threading.Lock()

    def warm(self) -> None:
        if not self.exe:
            return self.log("nlu OFF: no claude")

        def run():
            t = time.time()
            self._fill()
            while time.time() - t < 60 and not any(p.free() for p in self.pool):
                time.sleep(0.1)
            self.log(f"nlu {'ready' if any(p.free() for p in self.pool) else 'OFF'} ({time.time() - t:.1f}s)")
        threading.Thread(target=run, daemon=True).start()

    def _fill(self) -> None:
        for p in list(self.pool):
            if p.p.poll() is not None or p.n > self.LIMIT and not p.busy and sum(x.free() for x in self.pool) > 1:
                p.kill()
                self.pool.remove(p)
        while len(self.pool) < 2:
            self.pool.append(_Proc(self.exe, self.log))

    def ask(self, q: dict, timeout: float = 11) -> dict | None:
        """One question, one JSON answer; None when Claude is silent, broken or too slow."""
        if not self.exe:
            return None
        with self.lock:
            self._fill()
            got, ev, used, t0 = [], threading.Event(), [], time.time()

            def on(t):
                m = re.search(r"\{.*\}", t or "", re.S)
                try:
                    d = json.loads(m.group(0)) if m else None
                except ValueError:
                    d = None
                if isinstance(d, dict) and isinstance(d.get("do"), str):
                    got.append(d)
                    ev.set()
                else:
                    self.log(f"nlu bad answer: {(t or '')[:120]}")
            while time.time() - t0 < timeout and not got:
                due = not used or time.time() - t0 > self.HEDGE and len(used) < 2
                p = min((p for p in self.pool if p.free() and p not in used), key=lambda p: p.n, default=None) if due else None
                if p:
                    used.append(p)
                    p.ask(q, on)
                ev.wait(0.05)
            for p in used:
                if p.busy and not got:
                    p.kill()                               # a late answer must never meet the next question
                p.on = None
            if not got:
                self.log("nlu timeout")
            threading.Thread(target=self._fill, daemon=True).start()
            return got[0] if got else None

    def close(self) -> None:
        for p in self.pool:
            p.kill()


def here() -> str:
    """Which chat the cursor is in. Only the app's name leaves the PC, never the window title."""
    import ctypes
    u, b = ctypes.windll.user32, ctypes.create_unicode_buffer(300)
    u.GetWindowTextW(u.GetForegroundWindow(), b, 300)
    m = re.search(r"whatsapp|telegram|chatgpt|codex|claude|instagram", b.value, re.I)
    return m.group(0).capitalize() if m else ""


def known(*texts: str) -> dict:
    """Misheard forms he has already explained: {"zoom": "Özüm"}."""
    import wa
    import waskills
    al = waskills._aliases()
    out = {}
    for w in re.findall(r"[^\W\d_]{2,}", " ".join(t or "" for t in texts)):
        a = al.get("~" + waskills._key(wa._norm(w))) or al.get(waskills._key(wa._norm(w)))
        if a:
            out[w] = a[1]
    return out


def names_for(*texts: str, limit: int = 7) -> list[str]:
    """Contacts whose names sound like some word of the phrase."""
    import contacts
    import wa
    if not wa.available():
        return []
    words = []
    for t in texts:
        for w in re.findall(r"[^\W\d_]{3,}", t or ""):
            w = wa._norm(w)
            if w not in words and w not in _COMMON:
                words.append(w)
    out: list[tuple[float, str]] = []
    for w in words[:14]:
        hits, sure = contacts.by_name(w)
        for i, (p, _n) in enumerate(hits[:4]):
            n = p["names"][0]
            sc = (2 if sure else 1) + (0.5 if p["last"] else 0) - i * 0.1
            if n not in [x[1] for x in out]:
                out.append((sc, n))
    out.sort(reverse=True)
    return [n for _, n in out[:limit]]


_COMMON = set("""клод брат напиши напишите отправь открой закрой включи выключи сделай поставь прочитай позвони набери найди покажи
что как где кто мне меня тебе ему ней это эту этот там тут здесь уже ещё еще пожалуйста давай сейчас потом завтра сегодня вчера
сообщение сообщения последние контакт контакту номер whatsapp ватсап привет салам salam yaz aç bağla göndər ki zəng oxu son mənə üçün
буду скоро дома домой приду хорошо спасибо музыку песню видео окно страницу вкладку экран громкость звук нет да лучше""".split())

_NAV = {"back": "назад", "forward": "вперёд", "refresh": "обнови страницу", "next_tab": "следующая вкладка",
        "prev_tab": "предыдущая вкладка", "close_tab": "закрой вкладку", "new_tab": "новая вкладка", "down": "прокрути вниз",
        "up": "прокрути вверх", "top": "в начало", "bottom": "в конец"}
_WIN = {"min": "сверни окно", "max": "разверни окно", "close": "закрой окно", "desktop": "рабочий стол", "switch": "переключи окно"}
_MED = {"pause": "пауза", "resume": "продолжи", "next": "следующий трек", "prev": "предыдущий трек"}
_SYS = {"screenshot": "скриншот", "lock": "заблокируй компьютер", 
        "restart": "перезагрузи компьютер", "sleep": "спящий режим"}


GREETING = re.compile(r"\W*(?:салам\w*|привет\w*|здравствуй\w*|спасибо|пока|salam\w*|sağ\s*ol|təşəkkür\w*)\W*", re.I)


def person(d: dict, key: str = "to") -> str:
    """The contact Claude chose, if that name really sounds like what he said. Otherwise his own words, so that the
    contact search decides or asks. Claude never picks a person for him: not a stranger, not one of two namesakes."""
    import azlang
    import contacts
    import wa
    import waskills
    to, by = str(d.get(key) or "").strip(), str(d.get("by") or "").strip()
    if not to or not wa.available() or re.search(r"\d{3}", by):
        return to
    by = re.sub(r"^(?:(?:контакту?|человеку|моей|моему|моя|мой|именно|получатель|только|məhz|yalnız|alıcı)\s+)+", "", by, flags=re.I)
    b = wa._norm(by).split()
    if not b:
        return ""                                          # he named nobody
    al = waskills._aliases()
    for k in (waskills._key(wa._norm(by)), waskills._key(b[0])):
        if al.get(k) or al.get("~" + k):
            return by if k != waskills._key(b[0]) else b[0]   # he has told us before who this is
    how, people = contacts.who(by)
    if how == "sure":
        return people[0][0]["names"][0]                    # the sound decides, whatever Claude chose
    if how == "ask":
        if len(b) > 1 and contacts.like(b[0], wa._norm(to).split()[0]) >= 0.87 and len(people) > 1 \
                and to in [n for p, _ in people for n in p["names"]]:
            return to                                      # «Камрану с работы»: he said which one, in his own words
        d["cands"] = people                                # «X — правильно?» / «X или Y?»
        return to if to in [n for p, _ in people for n in p["names"]] else people[0][1]
    return by


# «приезжай в семь, ой нет, в восемь», «Лейле, нет, Айгюн, …»: he corrects himself in the middle of the phrase
FIX = re.compile(r"\w[\s,.…-]+(?:ой(?!\w)|(?<=[,.…-]\s)(?:нет|yox)\s*,|(?:точнее|вернее|то есть нет|düzü)(?!\w))", re.I)


def about_him(text: str) -> str:
    """«Камрану, который не из зала, документы готовы»: the clause says who he means, it is not the message."""
    return re.sub(r"^[\s,]*котор(?:ый|ая|ому|ой|ого|ую)\s+(?:не\s+)?(?:из|с|со|на|в)\s+\w+\s*,\s*(?=\w)", "", text, flags=re.I)


def verbatim(text: str, *heard: str) -> str:
    return about_him(_verbatim(text, *heard))


def _verbatim(text: str, *heard: str) -> str:
    """His words in his order: Claude tidies «инструмент привези» into «привези инструмент», drops «что» and repeats.
    The words are found again in what was heard and taken from there as they are."""
    norm = lambda x: x.lower().replace("ё", "е")
    want = [norm(x) for x in re.findall(r"\w+", text)]
    if not want:
        return text
    if any(" ".join(want) == " ".join(norm(x) for x in re.findall(r"\w+", h or "")) for h in heard):
        return text
    for h in heard:                                        # he corrected himself: the dropped words are dropped on purpose
        if FIX.search(h or "") and _in_order(want, [norm(x) for x in re.findall(r"\w+", h)]):
            return text
    best = None
    for h in heard:
        toks = list(re.finditer(r"\w+", h or ""))
        w = [norm(t.group(0)) for t in toks]
        for i in range(len(w)):
            for j in range(i + len(want), min(len(w), i + len(want) + 2) + 1):      # at most two words were dropped
                part = w[i:j]
                left = list(part)
                if any(x not in left or left.remove(x) for x in want):
                    continue
                if len(part) > len(want) and (part[0] != want[0] or part[-1] != want[-1]):
                    continue                               # extra words only inside the message, never around it
                if len(part) == len(want) or _in_order(want, part):
                    if best is None or j - i < best[3]:
                        best = (h, toks, i, j - i)
    if best is None:
        return text
    h, toks, i, n = best
    w, j = [norm(t.group(0)) for t in toks], i + n
    while j < len(w) and w[j] == w[j - 1]:                 # «большое большое», «да да нет»: repeats are his too
        j += 1
    while i > 0 and w[i - 1] == w[i]:
        i -= 1
    return h[toks[i].start():toks[j - 1].end()] + (re.search(r"[?!]*$", text).group(0) if j < len(w) else re.search(r"[?!]*", h[toks[j - 1].end():]).group(0))


def _in_order(a: list, b: list) -> bool:
    it = iter(b)
    return all(x in it for x in a)


_KEEP = re.compile(r"без изменени|\bслов[оа]\b|исключ|начина|как есть|не меня|остав|целиком|остаю|остал|поряд|внутри|является|это текст|не исправ|dəyişmə|olduğu kimi|içində|ilk söz", re.I)
_VAGUE = re.compile(r"^(?:кое-?что|что-?(?:нибудь|то)|сообщени\w*|текст|письмо|ему|ей|в\s+(?:whats\s?app|ватсап\w*|вацап\w*|вотсап\w*)|nəsə|mesaj)\W*$", re.I)


def dictated(text: str) -> tuple[dict, str] | None:
    """«напиши Ке нану сервис не меняй пока ничего» / «Kənan servisə yaz, maşın hazırdır» → (person, the message).
    The name is found by sound; everything after it is the message, word for word, whatever it says. None = not certain."""
    import contacts
    import wa
    if not wa.available():
        return None
    t = re.sub(r"^\W*(?:(?:клод|нет|а|ну|э|тогда|лучше|передумал|yox)\b[\s,.]*)+", "", text.strip(), flags=re.I)
    if FIX.search(t):
        return None                                        # which words he took back is a question of meaning
    junk = r"(?:(?:контакту?|моей|моему|пожалуйста|сообщение|(?:в|на)\s+(?:whats\s?app\w*|ватсап\w*|вацап\w*|вотсап\w*))[\s,]+)*"
    m = re.match(rf"^напиши[\s,]+{junk}(?P<r>\S.*)$", t, re.I)
    if m:
        toks, after = list(re.finditer(r"[\w-]+", m.group("r"))), m.group("r")
        tries = [(after[:toks[k - 1].end()], after[toks[k - 1].end():]) for k in range(1, min(4, len(toks)) + 1)]
    else:
        m = re.match(rf"^(?P<n>[\w-]+(?:\s+[\w-]+){{0,3}}?)[\s,]+{junk}(?:напиши|yaz)(?:\s+ki)?\b(?P<r>.*)$", t, re.I)
        if not m:
            return None
        tries, after = [(m.group("n"), m.group("r"))], ""
    best = None
    for name, rest in tries:
        if not name[:1].isupper() or re.search(r"[,.:;]", name) and contacts.who(re.split(r"[,.:;]", name)[0])[0] == "sure":
            continue
        s = contacts.rank(name)[0][0] if contacts.people() else 0
        full = best is not None and contacts.who(best[1])[0] == "ask" and contacts.who(name)[0] == "sure" and contacts.complete(name, contacts.who(name)[1][0][0])
        if best is None or full or s > best[0] + 0.03:             # one more word must make the name clearly better: «Эльнару | я дома»
            best = (s, name, rest)
            if contacts.who(name)[0] == "sure":            # the name is complete; only his own second name may follow
                break
    if best is None:
        return None
    _, name, rest = best
    how, ppl = contacts.who(name)
    plain = not after or re.match(r"[\s,]*текст\s", rest, re.I) or how == "sure" and contacts.complete(name, ppl[0][0])
    if how == "sure" and not plain:                        # «X напиши …», «X текст …»: the border was said aloud
        cut, doubt = contacts.surname_end(rest, ppl[0][0]), contacts.surname_end(rest, ppl[0][0], 0.5)
        if cut != doubt or cut and len(re.findall(r"\w+", rest[cut:])) < 2:
            return None                                    # «Мураду | такси приехало» or «Мураду такси | приехало»?
        rest = rest[cut:]                                  # «Эл нуру | кия | машина готова»
    body = re.sub(rf"^[\s,.:;—-]*{junk}(?:(?:что|ki|текст(?:\s+такой)?|такой\s+текст)(?!\w)[\s,:]*)?", "", about_him(rest), flags=re.I).strip(" ,;")
    if how != "sure" or not re.search(r"\w", body) or _VAGUE.match(body) or not plain and contacts.maybe_surname(name, body, ppl[0][0]):
        return None
    return ppl[0][0], body


_NOT_NAME = re.compile(r"\bвместо|\bтекст|\bдруг(?:ой|ому|ого)|отправ|пиши|шли|добав|замен|исправ|измен|убер|стоп|отмен|подожд|пока|потом|завтра|сегодня|час|минут|открой|закрой|"
                       r"позвон|прочита|повтор|göndər|yaz|ləğv|saxla|sabah|bu gün|\d", re.I)


def retold(text: str) -> tuple[bool, str, str] | None:
    """«Именно Натиг Кохум, текст салам как дела» → (no, the name, the new text as he said it)."""
    m = re.match(r"^(.+?)[\s,]+(?:(?:новый|другой|yeni|замени|поменяй|смени)\s+)?(?:текст|сообщение|mətn|mesaj)[\s,:]+(?:(?:целиком\s+)?на\s+)?(\S.*)$", text.strip(), re.I)
    if not m:
        return None
    t = re.sub(r"^(?:тот\s+же|такой|eyni)[\s,:]+(?=\w)", "", m.group(2), flags=re.I).strip(" .,;")
    if _KEEP.search(t) or re.match(r"(?:сообщени\w*$|тот|целиком|на|добав|замен|dəyiş|eyni|içində)", t, re.I):
        return None
    n = renamed(re.sub(r"(?:поменяй|смени|замени)\s+получателя\s+на\s+", "", m.group(1), flags=re.I))
    return (*n, t) if n and t else None


def renamed(text: str) -> tuple[bool, str] | None:
    """A reply that is nothing but a name: «Терлан», «Нет, Вю гар кафель», «Мурад таксы, да» → (said no?, the name)."""
    import wa
    t = text.strip(" .!?,")
    no = bool(re.match(r"^(?:нет|не|yox)\b", t, re.I))
    t = re.sub(r"^\w+\s+yox,\s*", "", t, flags=re.I)        # «Kənan yox, Kəmal servis»
    t = re.sub(r"^(?:(?:клод|нет|да|ну|ой|а|всё-таки|все-таки|это|именно|только|получатель|yox|hə|bəli|məhz|yalnız|alıcı)\b[\s,.]*)+", "", t, flags=re.I)
    if len(t.split()) > 1 and not re.search(r"[а-яё]", t, re.I):
        t = re.sub(r"d[ıiuü]r$", "", t)                    # «Alıcı Vəfa həkimdir»
    head, _, rest = t.partition(",")
    if rest and _KEEP.search(rest) and not re.search(r"замени|поменяй|смени", rest, re.I):                        # «Камиль Бетон, весь текст оставь целиком»
        t = re.sub(r"d[ıiuü]r$", "", head.strip())
    t = re.sub(r"[\s,.]+(?:да|правильно|верно|hə|лучше|пожалуйста|давай|тоже)$", "", t, flags=re.I)
    t = re.sub(r"[\s,]+(?:а\s+)?не\s+\S+(?:\s+\S+)?$", "", t, flags=re.I).strip(" .,!?")
    q = wa._norm(t)
    if not q or len(q.split()) > 4 or _NOT_NAME.search(t) or all(w in _COMMON for w in q.split()) or not t[:1].isupper():
        return None
    return no, t


def spoken(d: dict, *texts: str) -> None:
    """Claude named a person but not the word he said: find that word in the phrase itself."""
    import azlang
    import contacts
    import wa
    to = str(d.get("to") or d.get("who") or "").strip()
    if not to or "by" in d:                                # «by» present but empty = he named nobody
        return
    first = wa._norm(to).split()[:1]
    words = [w for t in texts for w in re.findall(r"[^\W\d_]{3,}", t or "")]
    if first and words:
        sc, w = max((max(azlang.agree(x, first[0]) for x in (wa._norm(w), contacts.stem(wa._norm(w)))), w) for w in words)
        if sc >= 0.6:
            d["by"] = w


def resolve(d: dict):
    """Claude's proposal → ("act", Action) | ("ask", question) | ("draft", to, text) | (word,)"""
    import router
    A = router.Action
    s = lambda k: str(d.get(k) or "").strip()
    do = d["do"]

    def phrase(p):
        a = router.parse(p) if p else None
        return ("act", a) if a else ("agent",)
    if do == "pick":
        return "pick", int(d.get("n") or 0)
    if do in ("none", "send", "cancel", "hold", "ask", "agent"):
        return (do,)
    if do == "unclear":
        return "ask", s("q") or "Не понял. Скажи ещё раз?"
    if do == "message" and not s("text") and GREETING.fullmatch(s("by") or s("to")):
        return "draft", "", s("by") or s("to")             # «отправь сообщение Салам»: a text, not a person
    if do in ("message", "edit"):
        return ("edit" if do == "edit" else "draft", person(d), s("text"), d.get("unsure", False), s("by"))
    if do == "open":
        w = s("what")
        if not w:
            return "ask", "Что открыть?"
        a = router.parse("открой " + w)
        return ("act", a) if a else ("agent",)
    if do == "close":
        a = router.parse("закрой " + s("what"))
        return ("act", a) if a and a.kind != "compose" else ("act", A("close_app", app=s("what").lower()))
    if do == "search":
        return ("act", A("search", app="youtube" if s("where") == "youtube" else "google", text=s("q"))) if s("q") else ("ask", "Что найти?")
    if do == "play":
        import music
        if not s("q") or music.wish("включи музыку " + s("q")):
            return "act", A("x_music", text=s("q"))
        return "act", A("play", app="youtube", text=s("q"))
    if do == "music":
        ok = {"mood": ("energetic", "happy", "calm", "romantic", "sad", "drive"), "lang": ("tr", "az", "ru", "en")}
        a = {k: s(k) for k, v in ok.items() if s(k) in v} | {k: s(k)[:80] for k in ("q", "feel") if s(k)}
        if len(a) > 1 and a.get("q") and not re.sub(r"(?i)\W|\w*(?:музык|musiqi|mahnı|şarkı|песн|music|song|azərbaycan|азербайджан|türk|турец|русск|спокойн|весёл|весел|грустн|хит)\w*", "", a["q"]):
            a.pop("q")                                     # nothing special in it: the checked library knows better
        return "act", A("x_music", text=json.dumps(a, ensure_ascii=False) if a else "")
    if do == "media":
        op = s("op")
        if op in ("forward", "back"):
            return phrase(f"перемотай на {int(d.get('sec') or 10)} секунд {'вперёд' if op == 'forward' else 'назад'}")
        return phrase(_MED.get(op, ""))
    if do == "volume":
        op = s("op")
        if op == "set":
            return "act", A("volume", text=str(max(0, min(100, int(d.get("n") or 0)))))
        return "act", A("volume", text={"up": "+10", "down": "-10", "mute": "mute", "unmute": "unmute"}.get(op, "-10"))
    if do == "read":
        return "act", A("x_wa", text="read" if s("who") else "new", target=person(d, "who"))
    if do == "call":
        return ("act", A("x_ph_call", text=person(d, "who"))) if s("who") else ("ask", "Кому позвонить?")
    if do == "nav":
        return phrase(_NAV.get(s("op"), ""))
    if do == "window" and s("app") and s("op") == "close":
        return resolve({"do": "close", "what": s("app")})
    if do == "window" and s("app"):
        return ("agent",)                                  # not the window in front: find it first
    if do == "window":
        return phrase(_WIN.get(s("op"), ""))
    if do == "system":
        if s("op") == "shutdown":
            return "act", A("x_shutdown", text="0")
        return phrase(_SYS.get(s("op"), ""))
    if do == "type":
        return ("act", A("x_dictate", text=s("text"))) if s("text") else ("ask", "Что напечатать?")
    if do == "click":
        return "act", A("click", text=s("what"))
    if do == "weather":
        return phrase(f"какая погода {s('day') or 'сегодня'}" + (f" в {s('city')}" if s("city") else ""))
    if do == "remind":
        if d.get("in_min"):
            return "act", A("x_remind", text=s("text") or "Таймер", target=str(int(float(d["in_min"]) * 60)))
        try:
            at = time.mktime(time.strptime(s("at"), "%Y-%m-%d %H:%M"))
        except ValueError:
            return "ask", "На какое время напомнить?"
        if at < time.time():
            return "ask", "Это время уже прошло. На когда напомнить?"
        return "act", A("x_remind", text=s("text") or "Напоминание", target=f"@{at:.0f}")
    return ("agent",)
