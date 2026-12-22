# Установка Voice Hands / Install

[Русский](#русский) · [English](#english)

---

## Русский

Всё ставится на твой компьютер. Займёт 15–30 минут, большая часть — скачивание (~2 ГБ, с азербайджанским ~4 ГБ).

### 1. Что нужно заранее

| Что | Где взять | Зачем |
|---|---|---|
| Windows 10 или 11 | — | помощник управляет окнами Windows |
| Python 3.12 | [python.org](https://www.python.org/downloads/) — при установке поставь галочку **Add Python to PATH** | на нём работает помощник |
| Node.js (LTS) | [nodejs.org](https://nodejs.org) | нужен для Claude Code |
| Claude Code + подписка Claude (Pro или Max) | в командной строке: `npm install -g @anthropic-ai/claude-code`, затем `claude` и войти в свой аккаунт | «мозг» помощника. Отдельный API-ключ не нужен |
| Микрофон | любой, лучше гарнитура или настольный | — |
| Google Chrome | [google.com/chrome](https://www.google.com/chrome/) | все сайты открываются в Chrome |

Видеокарта NVIDIA не обязательна. С ней азербайджанский и вторая проверка слуха работают быстрее.

### 2. Скачать и поставить

1. На странице проекта нажми зелёную кнопку **Code → Download ZIP** и распакуй, например, в `Documents\voice-hands`. (Или `git clone`.)
2. Дважды нажми `install.bat`. Он:
   - создаст отдельную среду Python в папке `.venv` (твой системный Python не трогается);
   - поставит библиотеки из `requirements.txt`;
   - спросит про азербайджанский язык (Whisper, ~2 ГБ). Этот же пакет включает вторую проверку слуха, поэтому лучше нажать `Y`, даже если говоришь только по-русски. Без него всё тоже работает, просто слышит чуть хуже;
   - скачает русский голос Silero (145 МБ) и модель отпечатка голоса (25 МБ) в папку `models`;
   - создаст твои личные файлы `personal.json` и `knowledge.md` из примеров;
   - запишет список твоих программ в `apps.json`, чтобы «открой ворд» работало сразу.
3. Модель распознавания речи GigaAM (~250 МБ) скачается сама при первом запуске.

### 3. Настроить под себя: `personal.json`

Открой `personal.json` в Блокноте. Главное:

```json
{
  "owner": "Алекс",
  "chrome_profiles": { "main": "Default", "work": "Profile 1" },
  "places": {
    "мой сайт|my site": ["https://example.com", ["Example"]]
  },
  "music": ["Ahmet Kaya", "Sezen Aksu"]
}
```

- `owner` — как тебя зовут.
- `chrome_profiles` — профили Chrome. Имя папки профиля видно на странице `chrome://version` (строка «Путь к профилю», последняя часть: `Default`, `Profile 1`…).
- `places` — твои сайты: «открой мой сайт» откроет этот адрес. Через `|` — разные названия одного места.
- `music` — любимые исполнители. Музыка «под настроение» будет чаще выбирать их и их язык.
- `whatsapp_aliases` — «жена», «шеф» → имя контакта.
- `notify_from` — от кого сообщения читать вслух.
- `voice_lock: false` — выключить отпечаток голоса (будет слушать любой голос).

В `knowledge.md` можно написать справочник для Claude: папки, проекты, правила («сообщения только черновиком»).

### 4. Запуск

Дважды нажми `start.bat`. Окна не будет: помощник работает в фоне, в углу экрана появляется маленькая панель с тем, что он услышал и ответил. Через ~30 секунд скажи:

> «Клод, открой ютуб»

Выключить: нажми на панели кнопку **✕** (Закрыть). Сторож, который перезапускает помощника после сбоя, тогда тоже завершится. Остановить текущее действие: **F9** или «стоп». Автозапуск с Windows: положи ярлык на `start.bat` в папку `shell:startup` (Win+R → `shell:startup`).

### 5. Голос

**Твой голос (кого слушать).** Ничего записывать не нужно. Первые 15 команд, которые начинаются с «Клод, …» и длятся дольше секунды, он запоминает как образец твоего голоса. После этого команды другим голосом (телевизор, гости, видео) игнорируются. Если он начал не узнавать тебя (простыл, новый микрофон), скажи «Клод, забудь мой голос» — он выучит заново.

**Его голос (как он говорит).** Русские голоса Silero, локально: `aidar` (мужской, по умолчанию), `eugene`, `baya`, `xenia`, `kseniya`. Поменять голосом: «Клод, голос Бая» / «голос Айдар» / «голос Евгений» / «голос Ксения». Или впиши имя голоса в файл `speaker.txt`.
«Молчи» — он перестаёт говорить вслух и только пишет на панели, «говори» — снова говорит.

**Азербайджанский голос** — Microsoft Edge TTS (через интернет). Голос задаётся в `personal.json`: `"voice_az": "az-AZ-BabekNeural"` (мужской) или `"az-AZ-BanuNeural"` (женский).

**Слово-пробуждение.** «Клод», «Брат», «Claude», «Klod», «Qardaş». После его вопроса (ответ заканчивается на «?») можно отвечать без «Клод».

**Если плохо слышит**
- Говори после слова-пробуждения без паузы: «Клод, открой почту».
- Проверь в Windows: Параметры → Система → Звук → Ввод — выбран нужный микрофон, громкость 70–90%.
- Неправильно услышанное слово исправь голосом: «не Вюрсель, а Vercel» — он запомнит.
- Свои слова и названия можно добавить в `personal.json`: `"hearing_words": ["Vercel", "Figma"]`.

### 5б. Английский язык

Нужен языковой пакет (в `install.bat` ответь **Y**). Скажи: «Hey Claude, open YouTube», «Claude, what time is it?», «Claude, set a timer for five minutes». Простые команды выполняются сразу, остальное делает Claude и отвечает по-английски. Английский голос меняется в `personal.json`: `"voice_en": "en-US-AndrewMultilingualNeural"` (любой голос Edge).

### 5в. Подключения: MCP, коннекторы, скиллы

Кнопка **«Подключения»** на панели (или скажи «открой подключения» / “open connections”) открывает окно:
- **MCP-серверы и коннекторы Claude Code.** Нажми «Найти всё в Claude Code»: появятся твои MCP-серверы и коннекторы claude.ai (Gmail, Notion, Figma и другие). Отметь те, которыми может пользоваться помощник.
- **MCP-серверы Codex** из `~/.codex/config.toml`.
- **Свои MCP-серверы:** имя и команда (`npx -y …`) или URL.
- **Скиллы и плагины Claude Code:** один переключатель.

«Сохранить» перезапускает Claude помощника с новыми подключениями. Выбор хранится в `connectors.json` (в репозиторий не попадает), секреты не копируются.

### 5г. Настройки, режимы, сводка, обновления

- **Настройки** — кнопка на панели (или «настройки помощника»): всё из `personal.json` в окне, без JSON.
- **Режимы:** в Настройках строка вида `рабочий: почту, ватсап, не беспокой, включи спокойную музыку`, потом скажи «включи рабочий режим».
- **Утренняя сводка:** «доброе утро» или «что у меня сегодня». Если в Подключениях отмечены Gmail/Календарь, добавит встречи и важные письма.
- **Почта и календарь:** «поставь встречу…», «что пришло на почту», «напиши письмо…» — письма только черновиком в почте.
- **Знакомство:** при первом запуске помощник сам предложит три команды. «Пропусти знакомство» / «начни знакомство».
- **Обновление:** «Клод, обновись» скачивает последнюю версию с GitHub; личные файлы не трогаются.
- **Ночной самотест** в 03:30; если что-то сломалось, скажет в утренней сводке.
- Второй запуск `start.bat` ничего не делает, если помощник уже работает.

### 5д. Глаза, камера, рисование

- «Покажи, куда нажать» / «объясни, что на экране» — рисует пометки поверх экрана. «Убери пометки» — стирает.
- «Посмотри на меня», «нарисуй меня в Paint» — нужна веб-камера (`opencv-python-headless` ставится из requirements.txt).
- Ctrl+Alt+Space — нажми и говори без «Клод» (клавиша меняется в Настройках). Стоп: F9 или Esc два раза.
- В Настройках: скорость мыши и «скрытые приложения» — окна, которые помощник не видит (на снимках они чёрные).

### 6. WhatsApp (по желанию)

Без этого всё остальное работает. Чтобы он читал и отправлял сообщения без кликов, нужен локальный мост [whatsapp-mcp](https://github.com/lharries/whatsapp-mcp):

1. Поставь [Go](https://go.dev/dl/) и (для Windows) компилятор C — по инструкции моста (CGO для SQLite).
2. Скачай мост в `%USERPROFILE%\tools\whatsapp-mcp`, зайди в `whatsapp-bridge` и запусти `go run main.go`.
3. Отсканируй QR-код телефоном: WhatsApp → Связанные устройства.
4. Мост должен работать, пока работает помощник. Когда мост подключён, помощник сам читает все контакты (в журнале появится `contacts: bridge connected, N people known`).

Если мост лежит в другой папке — укажи в `personal.json`: `"whatsapp_store": "D:\\whatsapp-mcp\\whatsapp-bridge\\store"`.

Как он пишет: «Клод, напиши Камрану: буду в восемь» → он читает черновик вслух → ты говоришь «отправь». Можно «стой», «измени текст на …», «не Камрану, а Рашаду», «прочитай черновик», «пока не отправляй», «удали черновик».

### 7. Телефон Android (по желанию)

«Позвони …» с телефона через ADB по Wi‑Fi: поставь [platform-tools](https://developer.android.com/tools/releases/platform-tools), включи на телефоне отладку по Wi‑Fi и впиши в `personal.json`: `"adb": "C:\\platform-tools\\adb.exe"`, `"phone_ip": "192.168.0.10"`.

### 8. Что где хранится

Всё личное лежит только в папке помощника и в Git не попадает (`.gitignore`): `personal.json`, `knowledge.md`, `contacts.json`, `voiceprint.npy` (отпечаток голоса), `journal.db` и `dialog.jsonl` (разговоры), `*.log`. Удалишь папку — удалится всё.

### 9. Проблемы

| Что | Что сделать |
|---|---|
| `install.bat`: «Python is needed» | поставь Python 3.12 с галочкой Add Python to PATH и открой `install.bat` заново |
| «Claude Code is needed» | `npm install -g @anthropic-ai/claude-code`, потом `claude` и вход |
| Ничего не происходит после «Клод, …» | открой `voice-hands.log`: есть ли строки `voice ready`, `nlu ready`. Если нет `nlu ready` — проверь, что `claude` в командной строке работает и ты вошёл |
| Отвечает «это не твой голос» | «Клод, забудь мой голос» или `"voice_lock": false` |
| Медленно отвечает на сложное | простое выполняется локально мгновенно; Claude нужно 1–3 секунды |

---

## English

Everything runs on your PC. Takes 15–30 minutes, mostly downloads (~2 GB, ~4 GB with Azerbaijani).

**1. Prerequisites:** Windows 10/11; [Python 3.12](https://www.python.org/downloads/) (tick **Add Python to PATH**); [Node.js](https://nodejs.org); Claude Code with a Claude Pro/Max subscription (`npm install -g @anthropic-ai/claude-code`, then run `claude` and log in, no API key needed); a microphone; Google Chrome. An NVIDIA GPU is optional (faster Azerbaijani and Whisper re-check).

**2. Install:** **Code → Download ZIP**, unzip, double-click `install.bat`. It creates a private `.venv`, installs `requirements.txt`, optionally Azerbaijani (Whisper, ~2 GB; the same package powers the Whisper re-check, so `Y` is recommended), downloads the Silero Russian voice and the speaker-ID model into `models`, creates `personal.json` and `knowledge.md` from the examples, and lists your apps in `apps.json`. The GigaAM speech model (~250 MB) downloads on first start.

**3. Personalise `personal.json`:** `owner` (your name), `chrome_profiles` (folder names from `chrome://version`), `places` (your sites, `|` separates synonyms), `music` (favourite artists for “music by mood”), `whatsapp_aliases`, `notify_from`, `voice_lock`. `knowledge.md` is a free-form cheat sheet for Claude.

**4. Run:** double-click `start.bat`. It runs in the background with a small on-screen panel; its ✕ button quits, F9 stops the current action. After ~30 s say «Клод, открой ютуб». To autostart, put a shortcut to `start.bat` in `shell:startup`.

**5. Voice:**
- *Your voice:* no recording session. The first 15 wake-word commands longer than 1 s become your voiceprint; then other voices (TV, guests) are ignored. «Клод, забудь мой голос» resets it.
- *Its voice:* local Silero Russian voices `aidar` (default), `eugene`, `baya`, `xenia`, `kseniya`; switch with «Клод, голос Бая» or by writing the name into `speaker.txt`. «Молчи» / «говори» mutes / unmutes speech. Azerbaijani answers use Edge TTS (online), set `"voice_az"` (e.g. `az-AZ-BabekNeural`).
- *Wake words:* «Клод», «Брат», “Claude”, «Klod», «Qardaş». After a question from it you can answer without the wake word.
- *Hearing:* pick the right microphone in Windows sound settings (input level 70–90%); correct a misheard word by voice (“не X, а Y”); add your own terms to `"hearing_words"`.

**5b. English:** needs the language pack (answer **Y** in `install.bat`). Say “Hey Claude, open YouTube”, “Claude, what time is it?”, “Claude, set a timer for five minutes”. Simple commands run instantly; everything else goes to Claude, which answers in English. Change the English voice with `"voice_en"` in `personal.json` (any Edge voice).

**5c. Connections (MCP, connectors, skills):** the **«Подключения»** button on the panel (or say “open connections”) opens a window. Click “Найти всё в Claude Code” to list your Claude Code MCP servers and claude.ai connectors (Gmail, Notion, Figma…), tick the ones the assistant may use; add Codex MCP servers, your own MCP servers (a command or a URL), and switch on Claude Code skills and plugins. “Сохранить” restarts the assistant's Claude with them. Choices live in git-ignored `connectors.json`; no secrets are copied.

**5d. Settings, modes, brief, updates:** the **«Настройки»** button edits `personal.json` in a window. Modes: a line like `work: mail, whatsapp, do not disturb, calm music`, then say “start work mode”. Morning brief: “good morning” / “what do I have today” — with Gmail/Calendar ticked in Connections it adds meetings and important mail. Mail & calendar by voice (emails are only drafted). A first-run voice tour (“skip the tour” / “start the tour”). “Claude, update yourself” downloads the latest version from GitHub and keeps your personal files. A nightly self-test at 03:30. Starting `start.bat` twice does nothing if it already runs.

**6. WhatsApp (optional):** run the local [whatsapp-mcp](https://github.com/lharries/whatsapp-mcp) bridge (`go run main.go` in `whatsapp-bridge`, scan the QR code under Linked devices). Default store path is `%USERPROFILE%\tools\whatsapp-mcp\whatsapp-bridge\store`; override with `"whatsapp_store"`. It drafts, reads the draft aloud and sends only after «отправь».

**7. Android phone (optional):** ADB over Wi‑Fi; set `"adb"` and `"phone_ip"` in `personal.json`.

**8. Privacy:** personal files (`personal.json`, `knowledge.md`, `contacts.json`, `voiceprint.npy`, `journal.db`, `dialog.jsonl`, logs) stay in the folder and are git-ignored. Only Claude requests, weather, currency, music search and Azerbaijani TTS go online.

**9. Troubleshooting:** 45 s after start the assistant says what is broken (self-check); run `python selfcheck.py` to see it in a terminal. Also check `voice-hands.log` for `voice ready` and `nlu ready`; if `nlu ready` is missing, make sure `claude` works in a terminal and you are logged in.
