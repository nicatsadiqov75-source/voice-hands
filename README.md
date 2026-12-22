# Voice Hands

**Голосом управлять компьютером на Windows: без кнопок, на подписке Claude.**
**Hands-free voice control of a Windows PC with Claude. Russian 🇷🇺 · Azerbaijani 🇦🇿 · English 🇬🇧**

[Русский](#русский) · [English](#english) · [Azərbaycanca](#azərbaycanca) · [Установка / Install](INSTALL.md)

> ⭐ Нравится — поставь звезду · Like it? Star the repo.  
> 🚀 **Pro** (установщик в один клик, наборы команд, автообновление): нужен? Поставь 👍 [здесь](https://github.com/nicatsadiqov75-source/voice-hands/issues/1) · Want a one-click **Pro** pack? 👍 [here](https://github.com/nicatsadiqov75-source/voice-hands/issues/1)

---

## Русский

Говоришь «Клод, …» или «Брат, …» и что сделать. Компьютер делает это сам, кнопку нажимать не нужно.

> «Клод, открой ютуб» · «Брат, включи что-нибудь под настроение» · «Клод, напиши Камрану, что опоздаю на десять минут» · «Клод, прочитай новые письма» · «Останови музыку»

### Что умеет

| | |
|---|---|
| **Мгновенно (0,1–0,4 с), без ИИ** | сайты и программы, YouTube, пауза и перемотка, громкость, яркость, окна, скриншот, таймеры и напоминания, погода, курс валют, калькулятор, заметки, список покупок, время в других городах, заряд, диск, интернет |
| **Сложное делает Claude** | видит экран, нажимает, печатает, читает почту и чаты, выполняет задачи из нескольких шагов. Первый шаг начинается сразу, пока Claude думает над остальным |
| **Сообщения WhatsApp** | помнит всю записную книжку, понимает «напиши Камрану Иш» и «последние цифры 4567». Сначала читает черновик вслух, отправляет только после «отправь». Можно поправить голосом: «стой, не пятнадцать, а двадцать», «тот же текст, но Рашаду», «прочитай черновик», «пока не отправляй» |
| **Музыка под настроение** | «включи что-нибудь весёлое / спокойное / в дорогу / на турецком». Если не сказал, спросит настроение. Берёт настоящие хиты из проверенной библиотеки и не повторяется. «Другое», «не то», «останови», «тише» работают даже поверх громкой песни |
| **Знает твой голос** | сам запоминает голос владельца по первым командам. Телевизор, гости и видео его не запустят. «Забудь мой голос» — начать заново |
| **Слышит лучше** | второй распознаватель перепроверяет сомнительные фразы и названия. Ошибку можно поправить голосом: «не Вюрсель, а Vercel», он запомнит |
| **Память и обучение** | помнит прошлые разговоры и факты о тебе. Команду, которую ты повторяешь, учит и потом делает мгновенно. «Не то» — забыть |
| **Главный — ты** | взял мышь или клавиатуру — он останавливается, «продолжай» — продолжает. F9 или «стоп» — экстренная остановка |
| **Азербайджанский и английский** | язык определяется сам, отвечает на том же языке («Klod», «Qardaş», «Hey Claude») |
| **Подключения** | кнопка «Подключения» на панели: дать помощнику MCP-серверы и коннекторы Claude Code (Gmail, Notion, Figma…), MCP из Codex, свои MCP-серверы, скиллы и плагины |
| **Видит и рисует** | видит экран картинкой (игры, фото, холсты); «покажи, куда нажать» — рисует круги, стрелки и подписи поверх экрана, ничего не нажимая; «убери пометки» |
| **Камера** | «посмотри на меня», «что у меня в руках», «нарисуй меня в Paint» — рисует мышью сам |
| **Как Skydive, но бесплатно** | клавиша Ctrl+Alt+Space — говори без «Клод»; стоп F9 или Esc два раза; видимая скорость мыши (fast/balanced/deliberate); скрытые приложения, которые он не видит |
| **Настройки без JSON** | кнопка «Настройки»: имя, голоса, профили Chrome, свои сайты, режимы, имена в WhatsApp, время утренней сводки |
| **Утренняя сводка** | «Доброе утро» / «что у меня сегодня»: погода, курс, WhatsApp, напоминания, а с подключёнными Gmail и Календарём — встречи и важные письма |
| **Почта и календарь голосом** | «поставь встречу с Рашадом завтра в три», «что пришло на почту», «напиши письмо…» (письмо — только черновиком) |
| **Режимы одной фразой** | «включи рабочий режим»: открыть нужное, не беспокоить, спокойная музыка — состав задаётся в Настройках |
| **Знакомство и обновления** | при первом запуске короткое обучение голосом; «Клод, обновись» — скачать новую версию с GitHub; ночной самотест |
| **Самопроверка** | через 45 секунд после запуска сам говорит, если что-то не работает: микрофон, Claude Code, интернет, голос |

Распознавание речи (GigaAM v4), голос (Silero), отпечаток голоса и вторая проверка (Whisper, ставится вместе с азербайджанским пакетом) работают на твоём компьютере. В интернет уходят только запросы к Claude, погода, курс, поиск музыки и (если включён азербайджанский) озвучка азербайджанских ответов.

### Установка коротко

Нужно: Windows 10/11 · Python 3.12 · Node.js · [Claude Code](https://claude.com/claude-code) с входом в подписку Claude.

1. Скачай проект: зелёная кнопка **Code → Download ZIP** вверху страницы, распакуй.
2. Запусти `install.bat`.
3. Открой `personal.json` и впиши своё имя, профили Chrome и свои сайты.
4. Запусти `start.bat`, подожди ~30 секунд и скажи: «Клод, открой ютуб».

Подробно, с голосом, WhatsApp и телефоном: **[INSTALL.md](INSTALL.md)**.

### Важно

- Это личный проект, а не готовый продукт. Команды на русском, азербайджанском и английском (английский и азербайджанский — с языковым пакетом из `install.bat`).
- Помощник управляет твоим компьютером. Сообщения уходят только после твоего «отправь», но следи за тем, что он делает.
- Твои данные (контакты, голос, разговоры, `personal.json`) остаются только на твоём компьютере и в репозиторий не попадают (`.gitignore`).

---

## English

Say a wake word (“Claude”, “Hey Claude”, «Клод», «Брат») and a command; the PC does it. No push-to-talk. Commands in **English**, Russian or Azerbaijani (English and Azerbaijani need the language pack offered by `install.bat`).

**Features**
- **Instant local skills (0.1–0.4 s, no LLM):** apps and sites, YouTube, media keys, volume, brightness, windows, screenshots, timers and reminders, weather, currency rates, calculator, notes, shopping list, world clock, battery, disk, network.
- **Claude Code does the rest** (Haiku, on your Claude subscription, no API key). An MCP server of “hands” (UI Automation + OCR) lets it see the screen, click, type, read mail and chats. The first safe step of a multi-step request starts immediately.
- **WhatsApp messages** through a local WhatsApp bridge: it learns your whole address book, finds people by name, surname or the last digits of a number, reads the draft aloud and sends only after you say “send”. You can fix the draft by voice.
- **Music by mood:** asks how you feel and plays a real hit from a checked library (178 songs: Turkish, Azerbaijani, Russian, English), never the same one twice. “Stop”, “quieter” and “something else” work over loud music.
- **Voice lock:** learns the owner's voice from the first commands; TV, guests and videos cannot trigger it.
- **Connections window:** give the assistant your Claude Code MCP servers and claude.ai connectors (Gmail, Notion, Figma…), Codex MCP servers, your own MCP servers, and Claude Code skills and plugins. Button “Подключения” on the panel or say “open connections”.
- **Sees and draws:** a picture of the screen for games/photos/canvases; “show me where to click” draws circles, arrows and notes on top of the screen without clicking; **webcam** (“look at me”, “draw me in Paint” — it draws with the mouse); a **listen key** (Ctrl+Alt+Space), **Esc Esc** to stop, visible **mouse speed**, and **hidden apps** it never sees.
- **Settings window** (no JSON editing), **morning brief** with calendar and mail (via connectors), **mail & calendar by voice** (emails only as drafts), **one-phrase modes**, a **first-run voice tour**, **“Claude, update yourself”** from GitHub, a **nightly self-test**, and protection against starting two copies.
- **Start-up self-check:** 45 s after start it tells you plainly if the microphone, Claude Code, the internet or the voice is not working.
- **Better hearing:** a second recogniser (Whisper) re-checks doubtful phrases; “not X, but Y” teaches it a word.
- **Memory and learning:** remembers past conversations and facts about you, turns repeated requests into instant macros.
- **You stay in charge:** touch the mouse or keyboard and it pauses. F9 is an emergency stop.

Speech recognition (GigaAM v4), speech output (Silero), voiceprint (WeSpeaker) and Whisper run locally.

**Install:** Windows 10/11, Python 3.12, Node.js and Claude Code (`npm i -g @anthropic-ai/claude-code`, then log in with `claude`). Run `install.bat`, edit `personal.json`, run `start.bat`. Details: [INSTALL.md](INSTALL.md).

---

## Azərbaycanca

«Klod, …» və ya «Qardaş, …» deyib əmri söyləyirsən, kompüter özü edir. Düymə basmağa ehtiyac yoxdur.

- **Dərhal, süni intellektsiz:** sayt və proqramlar, YouTube, səs, parlaqlıq, pəncərələr, ekran şəkli, taymer, xatırlatma, hava, valyuta məzənnəsi, kalkulyator, qeydlər.
- **Çətin işləri Claude edir:** ekranı görür, düymələri basır, yazır, poçtu və çatları oxuyur.
- **WhatsApp:** bütün kontaktlarını tanıyır, qaralamanı səsli oxuyur, yalnız «göndər» deyəndən sonra göndərir.
- **Əhvala görə musiqi:** əhvalını soruşur və yoxlanılmış kitabxanadan əsl hit qoşur.
- **Sənin səsini tanıyır:** televizor və qonaqlar onu işə sala bilməz.
- **Sən idarə edirsən:** siçana və ya klaviaturaya toxunsan, dayanır.
- **İngilis dili də:** «Hey Claude, open YouTube».
- **Qoşulmalar:** paneldəki «Подключения» düyməsi — Claude Code-un MCP serverləri, connector-ları, skill və plugin-ləri.

**Quraşdırma:** Windows 10/11, Python 3.12, Node.js, Claude Code. Sonra `install.bat` → `personal.json` faylını doldur → `start.bat`. Ətraflı: [INSTALL.md](INSTALL.md).

---

MIT License.
