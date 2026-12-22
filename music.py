"""Music: what to play when he names nothing («включи хорошую музыку», «что-нибудь другое», «семейное, приятное»).
Real hits from music_library.json, closer to his own taste (personal.json "music"); never the same one twice in a row. Nobody invents a song."""
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "music_state.json")
LIB = os.path.join(HERE, "music_library.json")            # made by music_build.py: real hits by mood and language, each one checked on YouTube
MOODS = [
    (r"энергич|танц|бодр|движ|быстр|зажига", "energetic"),
    (r"вес[её]л|позитив|şən|oynaq", "happy"),
    (r"груст|печальн|душевн|kədərli", "sad"),
    (r"романтич|любов|sevgi", "romantic"),
    (r"спокойн|приятн|семейн|уютн|тих|нежн|медленн|релакс|расслаб|работ|уч[её]б|фонов|sakit", "calm"),
]
LANGS = [(r"турец|турци|türk", "tr"), (r"азерб|azərb|azeri", "az"), (r"русск", "ru"), (r"английск|американск|зарубежн|иностранн", "en")]
_MOOD = "|".join(m for m, _ in MOODS + LANGS)
_FILL = re.compile(rf"^(?:{_MOOD}|как|нибудь|любу|хорош|лучш|класс|крут|норм|красив|мо[юяё]|любим|сво|вкус|музы|песн|песен|трек|клип|что|чтоб|послуша|"
                   r"мне|нам|для|дома|семь|отлично|хорошо|давай|ну|так|слуш|клод|кот|брат|пожалуйста|открой|зайди|ютуб|ютюб|хром|браузер|гугл$|ю$|туб|youtube|"
                   r"на$|в$|во$|и$|а$|то$|из$|без|разниц|вс[её]$|равно|ещё$|еще$|друг|нов|включи|поставь|вруби|врубай|запусти|бля|хуй|теперь|сейчас|там$|здесь$|тут$)", re.I)
VERB = re.compile(r"(?<!\w)(?:включи|поставь|вруби|врубай|запусти)(?!\w)", re.I)
OTHER = re.compile(r"(?<!\w)друг(?:ое|ую|ая|ой)(?!\w)|не\s+(?:то|эту|это)(?!\w)|не\s+нрав\w*(?=\W*$|\W+(?:друг|давай|включи|мне|эт\w+\s+(?:песн|музык|трек)))|(?:переключи|смени|поменяй)\s+(?:музыку|песню|трек)|"
                   r"зачем\s+(?:ты\s+)?(?:это\s+)?включ|хуйн|фигн|ерунд|отстой|говно|başqa", re.I)


def _load() -> dict:
    try:
        with open(FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    import safefile
    with open(FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    safefile.swap(FILE + ".tmp", FILE)


def wish(text: str) -> str | None:
    """He wants music but named none: → his words about it («хорошую», «семейное, приятное», «другое»). None = not about that."""
    t = text.strip()
    words = re.findall(r"\w+", t.lower())
    if not words or re.search(r"(?<!\w)(?:не\s+включай|выключи|останови|громк|звук|видео|фильм|сериал)", t, re.I):
        return None
    ago = time.time() - _load().get("t", 0)
    if VERB.search(t) and re.search(r"музык|песн|песен|послуша|что-?\s?нибудь|трек", t, re.I) and all(_FILL.match(w) for w in words):
        return t
    if ago < 600 and len(words) <= 16 and OTHER.search(t) and not re.search(r"что\s+(?:это\s+)?за\s+(?:песн|музык|трек)\w*\W*$|напиши|отправ|göndər|yaz|adam|kimə|человек|контакт|открой|закрой|вкладк|окно|сайт", t, re.I) \
            and (len(words) <= 6 or re.search(r"включ|музык|песн", t, re.I)):
        named = VERB.search(t) and not all(_FILL.match(w) or OTHER.search(w) for w in words)
        return None if named else t
    if ago < 90 and len(words) <= 5 and re.search(_MOOD, t, re.I) and all(_FILL.match(w) for w in words):
        return t                                           # «Семейное, приятное» right after the song has started
    return None


DESCR = re.compile(r"настроени|(?<!\w)(?:под|про|чтоб\w*|для|похож\w*|вроде|типа|как\s+будто)(?!\w)|грустн|тоскл|устал|скуч|весел|злюсь|плохо\s+мне|хорошо\s+мне|"
                   r"хочу|хочется|подбери|посоветуй|əhval|istəyirəm", re.I)


def describes(text: str) -> bool:
    """He says in his own words what he would like to hear: Claude understands the mood, the code chooses the song."""
    t = text.strip()
    if wish(t) or not DESCR.search(t) or re.search(r"(?<!\w)(?:напиши|отправь|открой|не\s+включай|выключи|останови)", t, re.I):
        return False
    return bool(re.search(r"музык|песн|песен|послуша|musiqi|mahnı", t, re.I) or VERB.search(t) and re.search(r"что-?\s?(?:нибудь|то)|настроени", t, re.I))


def fresh(sec: int = 600) -> bool:
    """A song was put on just now: what he says may be about it."""
    return time.time() - _load().get("t", 0) < sec


def about() -> dict:
    """What Claude may know to understand him: what is playing and what he asked for."""
    st = _load()
    if time.time() - st.get("t", 0) < 900 and st.get("title"):
        return {"playing": st["title"][:80], "asked_for": " ".join(x for x in (st.get("mood"), st.get("lang"), st.get("feel")) if x)}
    return {}


def search(q: str) -> list[dict]:
    """YouTube results in their order: id, title, who, seconds, views."""
    r = urllib.request.Request("https://www.youtube.com/results?hl=en&search_query=" + urllib.parse.quote(q),
                               headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en", "Cookie": "CONSENT=YES+1"})
    page = urllib.request.urlopen(r, timeout=6).read().decode("utf-8", "replace")
    m = re.search(r"ytInitialData\s*=\s*(\{.+?\});</script>", page, re.S)
    out: list[dict] = []

    def walk(x):
        if isinstance(x, dict):
            v = x.get("videoRenderer")
            if v and v.get("videoId") and v.get("lengthText"):              # no length = live
                sec = 0
                for p in v["lengthText"].get("simpleText", "0").split(":"):
                    sec = sec * 60 + int(p)
                out.append({"id": v["videoId"], "title": "".join(r["text"] for r in v["title"]["runs"]), "sec": sec,
                            "who": (v.get("ownerText", {}).get("runs") or [{}])[0].get("text", ""),
                            "views": int(re.sub(r"\D", "", v.get("viewCountText", {}).get("simpleText", "")) or 0)})
            for y in x.values():
                walk(y)
        elif isinstance(x, list):
            for y in x:
                walk(y)
    walk(json.loads(m.group(1)) if m else {})
    return out


def _library() -> list[dict]:
    try:
        with open(LIB, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _alive(v: dict) -> bool:
    """The clip has not been removed from YouTube."""
    try:
        urllib.request.urlopen("https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + v["id"], timeout=3).read()
        return True
    except urllib.error.HTTPError as e:
        return e.code not in (400, 401, 403, 404)
    except Exception:
        return True


def _singer(song: str) -> str:
    return " ".join(song.split()[:2])


def pick(words: str = "", mood: str = "", lang: str = "", q: str = "", feel: str = "") -> dict | None:
    """One well-known song for these words, not played lately. mood/lang/q come from Claude when he described what he wants."""
    import personal
    st = _load()
    ago, playing = time.time() - st.get("t", 0), st.get("id")
    other = bool(OTHER.search(words))
    if playing and other and ago < 600:
        st.setdefault("bad", []).append(playing)
    elif playing and 150 < ago < 6 * 3600 and st.get("song"):
        k = _singer(st["song"])
        st.setdefault("likes", {})[k] = st.get("likes", {}).get(k, 0) + 1            # he listened to it
    mood = mood or next((k for rx, k in MOODS if re.search(rx, words, re.I)), "")
    lang = lang or next((k for rx, k in LANGS if re.search(rx, words, re.I)), "")
    if other and not mood and not lang and not q:          # «что-нибудь другое» stays in what he asked for
        mood, lang, q, feel = (st.get(k, "") for k in ("mood", "lang", "q", "feel"))
    seen = st.get("recent", [])
    bad = set(st.get("bad", []))
    if q:                                                  # something special: a genre, for children, like this band
        try:
            got = [v for v in search(q) if 90 <= v["sec"] <= 3 * 3600 and v["views"] >= 300_000 and v["id"] not in bad and v["id"] not in seen]
        except Exception:
            got = []
        if got:
            v = random.choice(got[:5])
            st.update(mood=mood, lang=lang, q=q, feel=feel, song="")
            note(v, st)
            return v
    taste = [re.sub(r"\s+şarkıları$", "", x) for x in personal.get("music", None) or []]
    lib = {v["id"]: v for v in reversed(_library()) if (not mood or v["mood"] == mood) and (not lang or v["lang"] == lang)}
    if not lib and mood:
        lib = {v["id"]: v for v in _library() if v["mood"] == mood} if not lang else {v["id"]: v for v in _library() if v["lang"] == lang}
    mine = [v["lang"] for v in _library() if any(v["song"].startswith(x) for x in taste)]
    home = max(set(mine), key=mine.count) if mine else ""
    likes = st.get("likes", {})

    def weight(v):
        w = 1 + 2 * min(3, likes.get(_singer(v["song"]), 0))
        if home and not lang:
            w *= 5 if v["lang"] == home else 1 if mood else 0.2
        if not mood and any(v["song"].startswith(x) for x in taste):
            w *= 3
        return w * (0.15 if st.get("song") and _singer(v["song"]) == _singer(st["song"]) else 1)      # not the same singer again
    left = [v for v in lib.values() if v["id"] not in bad]
    new = [v for v in left if v["id"] not in seen] or [v for v in left if v["id"] not in seen[-5:]] or left
    for _ in range(4):
        if not new:
            break
        v = random.choices(new, [weight(x) for x in new])[0]
        if _alive(v):
            st.update(mood=mood, lang=lang, q="", feel=feel, song=v["song"])
            note(v, st)
            return v
        new.remove(v)
    return None


def _same(asked: str, v: dict, share: float = 0.6) -> bool:
    """The found clip is really that song: most words he would recognise are in its title or channel."""
    flat = lambda x: x.lower().translate(str.maketrans("ığşçöüəâîİ", "igscoueaii"))
    have = flat(v["title"] + " " + v["who"]).replace("ё", "е")
    w = [x for x in re.findall(r"\w{2,}", flat(asked).replace("ё", "е"))]
    return bool(w) and sum(x in have for x in w) >= share * len(w)


def note(v: dict, st: dict | None = None) -> None:
    st = _load() if st is None else st
    st.update(t=time.time(), id=v["id"], title=v["title"], recent=(st.get("recent", []) + [v["id"]])[-60:], bad=st.get("bad", [])[-300:])
    _save(st)


def named(query: str) -> dict | None:
    """The song, singer or clip he named: YouTube's own first answer, without Shorts."""
    try:
        v = next((v for v in search(query) if v["sec"] >= 75), None)
    except Exception:
        return None
    if v:
        st = _load()
        st.update(q="", mood="", lang="", feel="", song="")
        note(v, st)
    return v


def show(v: dict) -> str:
    """Open it in the YouTube tab that is already there, so that two songs never sound together."""
    import catalog
    import hands
    import uiautomation as auto
    url = f"https://www.youtube.com/watch?v={v['id']}"
    with auto.UIAutomationInitializerInThread():
        w = None
        try:
            w = catalog._chrome_tab(["- youtube"])
        except Exception:
            pass
        name = (w.Name or "").lower() if w is not None else ""
        if "- youtube" in name and "studio" not in name:
            old = ""
            try:
                old = auto.GetClipboardText()
            except Exception:
                pass
            auto.SetClipboardText(url)
            auto.SendKeys("{Ctrl}l", waitTime=0.1)
            auto.SendKeys("{Ctrl}v", waitTime=0.1)
            auto.SendKeys("{Enter}", waitTime=0.2)
            if old:
                auto.SetClipboardText(old)
        else:
            hands._chrome_open(url)
    return "Включил: " + re.sub(r"\s*[\(\[|#].*$", "", v["title"]).strip(" -–—")[:70]
