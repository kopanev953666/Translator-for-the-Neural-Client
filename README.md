# Translator for the Neural Client

*Переводчик для нейроклиента.*

*In English: [see below](#in-english).*

Страница автора на Boosty: [https://boosty.to/kopanev_a](https://boosty.to/kopanev_a)

Голосовой ввод с переводом для Claude Desktop. Нажимаете клавишу, говорите на вашем родном языке — и в поле ввода Claude Desktop появляется английский текст. Отправляете его сами (Enter программа не нажимает).

Можно и не говорить, а набрать текст в маленьком окне — результат тот же.

Коротко, что умеет программа (Windows 10/11 и macOS):

- **Ваш язык → английский в Claude:** голосом или текстом в строке ввода поверх всех окон; перевод встаёт в поле ввода Claude Desktop, отправляете вы сами.
- **Ответы Claude → на ваш язык:** кнопка «💬» (на ней код вашего языка, например RU) переводит ответы Claude самой программой, без токенов Claude, с сохранением оформления (заголовки, списки, таблицы, ссылки, код).
- **Чтение перевода вслух** естественным нейроголосом Microsoft. Если он недоступен (сервис не отвечает), читает голос Google Переводчика, а без интернета — голос Windows: перевод прочитается в любом случае.
- Бесплатно и без ключей сразу после установки; по желанию — Яндекс по своему ключу и распознавание речи (Whisper) и перевод прямо на компьютере, без интернета.
- **Меню и окна программы — на 15 языках:** по умолчанию на вашем языке (том, с которого переводите), его можно сменить в настройках.
- **Не собирает данные и не следит** за вами и компьютером: ни аналитики, ни регистрации (подробнее — в разделе «Конфиденциальность»).

## Зачем эта программа

**Главная причина — расход токенов.** Один и тот же текст на русском языке занимает у Claude примерно в полтора раза больше токенов, чем на английском (в наших замерах — в 1,44–1,58 раза, в среднем на 47 %). На некоторых других языках программы разница ещё больше — до двух раз (таблица ниже).

Claude учитывает объём работы не в словах, а в токенах — небольших фрагментах текста. Токены расходуют лимит подписки, а при работе через API определяют стоимость. Русские слова Claude делит на большее число токенов, чем английские, поэтому одна и та же мысль на русском обходится дороже.

Мы проверили это на самом Claude: три текста на разные темы, на русском и на английском, посчитаны его собственным счётчиком токенов.

| Текст | На русском | На английском | Разница |
|---|---|---|---|
| Просьба исправить ошибку в программе и ответ с объяснением (12 предложений) | 342 | 238 | в 1,44 раза больше |
| Вопрос об отчёте и просьба написать скрипт, с ответом (7 предложений) | 237 | 165 | в 1,44 раза больше |
| Короткая разговорная просьба и ответ (6 предложений) | 174 | 110 | в 1,58 раза больше |
| **Всё вместе** | **753** | **513** | **на 47 % больше** |

Результат одинаков для моделей Opus, Sonnet и Haiku (версия 5.5): они используют один и тот же способ подсчёта токенов. На Opus 5.6 и Sonnet 5.6 числа для русского и английского текстов те же (проверено 22 декабря 2026 года).

**Другие языки.** Программа переводит не только с русского: в Настройках можно выбрать любой из 15 языков. Мы проверили и их: те же три текста переведены на каждый язык и посчитаны счётчиком токенов Claude. В таблице — все три текста вместе, как в строке «Всё вместе» выше.

| Язык | Во сколько раз больше токенов, чем на английском | Переплата |
|---|---|---|
| Китайский | 1,18 | +18 % |
| Русский | 1,47 | +47 % |
| Украинский | 1,53 | +53 % |
| Португальский | 1,57 | +57 % |
| Испанский | 1,58 | +58 % |
| Японский | 1,61 | +61 % |
| Итальянский | 1,69 | +69 % |
| Французский | 1,79 | +79 % |
| Белорусский | 1,83 | +83 % |
| Польский | 1,91 | +91 % |
| Турецкий | 1,93 | +93 % |
| Корейский | 2,01 | +101 % |
| Казахский | 2,08 | +108 % |
| Немецкий | 2,09 | +109 % |

Порядок языков почти одинаков на всех трёх текстах; для отдельного текста число может отличаться на несколько процентов. Замер — 13 декабря 2026 года.

Разница касается и вопросов, и ответов: если Claude отвечает на русском, его ответы тоже требуют примерно в полтора раза больше токенов. При длительной работе это заметная часть лимита — около трети токенов уходит не на саму задачу, а на язык.

**Как программа решает эту задачу**

- Вы говорите или пишете на своём языке — программа переводит текст на английский и вставляет его в Claude. Claude получает запрос на английском и, как правило, отвечает тоже на английском.
- Ответ Claude программа переводит обратно на ваш язык сама — бесплатным переводчиком или Яндексом, **не расходуя токены Claude**.

В результате лимит Claude расходуется на работу, а читать и писать вы продолжаете на своём языке.

## Установка

Windows может предупредить, что издатель неизвестен: у программы нет платной цифровой подписи. Нажмите «Подробнее» → «Выполнить в любом случае».

1. Скачайте **`NeuralClientTranslator-Setup-<версия>.exe`** из раздела [Releases](https://github.com/kopanev953666/Translator-for-the-Neural-Client/releases/latest) и запустите его. Программа ставится в папку пользователя (`%LOCALAPPDATA%\Programs\Translator for the Neural Client`), права администратора не нужны. Python не нужен.
2. Мастер установки говорит на языке Windows (если такого языка в нём нет — по-английски) и первым делом спрашивает, на каком из 15 языков будет программа; названия языков показаны на языке установщика. При обновлении заранее выбран язык, который программа уже использует.
3. Мастер установки предложит ярлык на рабочем столе и сразу запустит программу. Она также появится в меню «Пуск».
4. Чёрного окна не будет — у часов появится серый значок с микрофоном, а внизу экрана — строка ввода.

Обновление — запустите новый установщик поверх: работающую программу он закроет сам, настройки сохранятся. Если у вас стоит версия 1.0.1–1.0.34 (в `C:\Program Files`), установщик закроет программу и предложит удалить прежнюю копию (для этого Windows один раз спросит разрешение).
Удаление — «Параметры Windows» → «Приложения» → Translator for the Neural Client → «Удалить». Настройки и скачанные модели остаются в `%APPDATA%\NeuralClientTranslator`; их можно удалить вручную.

## Установка на Mac

Версия для Mac проверена на macOS 15 (Mac с процессором Intel). На Mac с процессором Apple M1–M4 она должна запускаться через Rosetta, но там ещё не проверялась.

1. Скачайте **`NeuralClientTranslator-<версия>-mac.dmg`** из раздела [Releases](https://github.com/kopanev953666/Translator-for-the-Neural-Client/releases/latest), откройте его и перетащите «Translator for the Neural Client» в папку «Программы» (Applications). Затем извлеките диск установщика (стрелка рядом с ним в боковой панели Finder) и запускайте программу из «Программ» или Launchpad.
2. У программы нет подписи Apple, поэтому при первом запуске macOS скажет, что не может проверить разработчика. Нажмите «Готово», откройте «Системные настройки» → «Конфиденциальность и безопасность», внизу нажмите «Всё равно открыть» и подтвердите паролем Mac.
3. **Универсальный доступ** — без него программа не может вставлять перевод в Claude, переводить ответы и ловить горячие клавиши. При первом запуске macOS сама покажет запрос: «Открыть Системные настройки» → «Конфиденциальность и безопасность» → «Универсальный доступ» → включите «Translator for the Neural Client». Программа сама перезапустится через пару секунд.
4. **Микрофон** — при первой записи macOS спросит разрешение, нажмите «Разрешить».
5. Значок программы — в строке меню вверху справа (в Dock его нет); там же Настройки и выход.

Горячие клавиши на Mac те же, только называются по-маковски: Ctrl = Control, Alt = Option, Win = Command. По умолчанию: Control+Option+Пробел — запись, Control+Option+T — окно ввода текста, Control+Option+R — перевести скопированный текст.

Обновление — с версии 1.0.48 программа сама предлагает новые версии (при запуске и 5 раз в сутки): нажмите «Обновить» — она скачает обновление, заменит себя и откроется снова; разрешения сохраняются. С версии 1.0.47 обновитесь один раз вручную: скачайте новый `.dmg` и перетащите программу в «Программы» с заменой (сначала закройте её: значок в строке меню → «Выход»).
Удаление — перетащите программу из «Программ» в Корзину. Настройки остаются в `~/Library/Application Support/NeuralClientTranslator`.

## Первые шаги

1. Откройте Claude Desktop.
2. Нажмите **Ctrl+Alt+Пробел** и скажите фразу на своём языке.
3. Нажмите **Ctrl+Alt+Пробел** ещё раз. Через пару секунд перевод встанет в поле ввода Claude. Проверьте его и нажмите Enter сами.

В правом нижнем углу экрана ненадолго появится окошко: что вы сказали, перевод и какой переводчик сработал. Ошибки показываются там же, красным.

Сразу после установки всё работает бесплатно и без ключей: речь распознаёт Google, переводит бесплатный переводчик.

## Горячие клавиши

| Клавиши | Что делают |
|---|---|
| Ctrl+Alt+Пробел | начать запись / закончить запись и вставить перевод |
| Ctrl+Alt+T | открыть окно для набора текста |
| Ctrl+Enter (в окне текста) | перевести и вставить |
| Esc (в окне текста) | закрыть окно |
| Ctrl+Alt+R | перевести на ваш язык текст, скопированный в буфер обмена |

Клавиши меняются в Настройках, вкладка «Клавиши»: «Изменить» — и нажмите нужное сочетание или одну клавишу (например, F8); «Убрать» — действие без клавиши. Там же можно назначить клавиши ещё трём действиям: перевести ответ Claude (как кнопка «💬»), читать перевод вслух / остановить, показать / скрыть строку ввода. Пока программа распознаёт и переводит, повторное нажатие ничего не делает — появится «Подождите…». Если забыть остановить запись, она сама закончится через 120 секунд (меняется в настройках).

## Значок в трее

Цвет значка показывает, что происходит: **серый** — ждёт, **красный** — идёт запись, **жёлтый** — распознаёт и переводит.

Щелчок правой кнопкой по значку открывает меню: «Записать», «Ввести текст», «Настройки», «Скрыть строку ввода» / «Показать строку ввода», «Поддержать автора», «Выход».

## Строка ввода на экране

Пока программа работает, внизу экрана висит строка ввода — как поле сообщения в Claude, поверх всех окон. Справа в ней кнопка микрофона.

- **Напишите текст** на своём языке и нажмите **Enter** — перевод появится в поле ввода Claude Desktop. Сообщение не отправляется: Enter в Claude вы жмёте сами. **Shift+Enter** — новая строка.
- **Кнопка «Enter ↵»** (справа, рядом с микрофоном) — то же, что клавиша Enter: перевести и вставить в Claude. Она оранжевая, когда в строке есть текст, и серая, когда строка пустая.
- **Подсказки:** наведите мышь на любую кнопку — над ней появится, что она делает.
- **Микрофон** — начать запись. Пока идёт запись, на кнопке белый квадрат «стоп», а вокруг него движутся оранжевые столбики звука.
- **Ещё раз на кнопку с квадратом** — закончить запись: распознанный текст встанет в строку, можно проверить и поправить, потом Enter.
- **Вставить скопированный текст** — Ctrl+V (работает при любой раскладке клавиатуры) или правый щелчок по строке → «Вставить».
- **Enter во время записи** — сразу закончить запись, распознать, перевести и вставить в Claude.
- Пока программа распознаёт и переводит, на кнопке три прыгающие точки.
- После установки новой версии строка ввода всегда снова включена (даже если раньше вы её скрыли).
- После вставки строка очищается. Если Claude не найден или перевод не удался — текст остаётся в строке.
- **Перетаскивание** — за точки слева (или за пустой край); программа запомнит место.
- Скрыть или вернуть строку — меню значка в трее или галочка в «Настройках».
- **Цветная рамка** — чтобы не путать строку с полем самого Claude: «Настройки» → «Цветная рамка строки ввода», там же цвет (синяя, зелёная, жёлтая, оранжевая, розовая) и толщина; с галочкой «Переливается по кругу» по рамке бежит свет. По умолчанию выключена.

## Перевод ответов Claude на ваш язык

Ответы Claude переводятся самой программой — бесплатным переводчиком (или Яндексом по ключу), токены Claude не тратятся.

- **Кнопка «💬»** в строке ввода (слева от микрофона; на ней код вашего языка, например RU или DE) — перевести последний законченный ответ в открытой сессии Claude. Перевод появляется в окне над строкой с тем же оформлением, что у Claude: заголовки, жирный и курсив, списки, таблицы, ссылки (открываются щелчком), цитаты; код остаётся как есть, моноширинным шрифтом.
- **Пока Claude ещё пишет**, кнопка «💬» переводит то, что он уже написал в текущем ответе (без жирного и ссылок — с экрана они читаются как обычный текст). Нажмите ещё раз, чтобы дополнить: уже переведённые абзацы заново не переводятся. Когда ответ закончен, кнопка переводит его целиком, с оформлением.
- **Плашка «что дальше» под ответом** (итог, вопрос и кнопки ответа, которые Claude показывает в конце работы) тоже переводится и показывается внизу окна перевода рамкой, как в Claude: итог, вопрос жирным, варианты ответа. Рамка всегда на виду, даже когда длинный перевод прокручивается. Кнопки в окне перевода — только подписи, отвечать нужно в Claude.
- **Claude задал вопрос с вариантами ответа** — кнопка «💬» переводит и вопрос, и все варианты (с пояснениями под ними). Карточка показывается в рамке, как в Claude: «Вопрос 1 из 3», каждый вариант в своей рамке. Если вопросов несколько, переводится открытый; после перехода к следующему нажмите «💬» ещё раз. Когда автоперевод включён, нажимать ничего не нужно: каждый вопрос переводится сам.
- **Список задач Claude** (план с галочками) тоже переводится и показывается в рамке: ✓ — готово, ◐ — выполняется.
- **Разговор прокручен вверх** — не страшно: программа сама прокрутит Claude до конца, возьмёт последний ответ и вернёт прокрутку на место (разговор на миг мелькнёт).
- **Сколько ответов за раз** — по умолчанию программа решает сама («Авто»): если последний ответ короткий (одно-два предложения), она берёт и предыдущие, пока они тоже короткие, — до пяти; длинный ответ переводится один. Над каждым ответом — заголовок. Можно выбрать и ровно один, два или три последних ответа: правый щелчок по кнопке «💬» или Настройки → «Кнопка 💬 переводит».
- **Ctrl+Alt+R** — перевести любой скопированный текст (например, кусок ответа).
- **Перевод без интернета** — в Настройках выберите переводчик «На компьютере, без интернета»: программа скачает словари вашей языковой пары (от 130 до 350 МБ, один раз). Текст никуда не уходит; этот же переводчик подстраховывает бесплатные сервисы, когда они отказывают. Точность ниже, чем у Google и Яндекса. Для белорусского и казахского такого перевода нет. Словари — из проекта [Argos Translate](https://www.argosopentech.com/) (модели обучены на данных [OPUS](https://opus.nlpl.eu/), в том числе под лицензиями CC BY).
- **Точный перевод без интернета** (только Windows) — переводчик «На компьютере, точный». Он видит весь отрывок, а не одно предложение, поэтому лучше понимает контекст, и умеет все 15 языков. Нужна хорошая видеокарта; программа один раз скачает около 1,4 ГБ и проверит, работает ли он на вашем компьютере. Он тоже подстраховывает бесплатные сервисы. Это модель [Hy-MT3](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) компании Tencent (лицензия Apache 2.0), её запускает [llama.cpp](https://github.com/ggml-org/llama.cpp) (лицензия MIT).
- **Размер окна перевода** подстраивается под текст: короткий ответ — маленькое окно, длинный — выше, вплоть до всего свободного места над строкой ввода. Полоса прокрутки появляется, только если текст не помещается и туда.
- В окне перевода: «Копировать» (весь перевод; если часть текста выделена мышью — кнопка становится «Копировать выделенное» и копирует только её), «🔊 Читать вслух» / «■ Остановить», «✕» — закрыть. Окно можно перетащить за заголовок, а размер изменить, потянув за край, верхний угол или уголок «◢» справа внизу (размер запоминается до перезапуска программы). Колесо мыши прокручивает перевод из любого места окна, в том числе над таблицей. Правый щелчок по тексту перевода — меню «Копировать выделенное», «Копировать всё», «Выделить всё». Ctrl+C в окне перевода не работает: окно не забирает клавиатуру у Claude, чтобы не мешать вводу.
- **Голос** — естественный голос Microsoft (как «Читать вслух» в браузере Edge), женский или мужской, и скорость — в Настройках. Нужен интернет; текст уходит в Microsoft. Если сервис Microsoft не отвечает 6 секунд, читает голос Google Переводчика (внизу окна будет пометка). Без интернета — голос Windows (он звучит менее естественно). Если голос не сработал, справа внизу появится окно с причиной (например, «сервис не прислал звук за 6 секунд» или «нет связи с сервисом»).
- **Автоперевод** — каждый законченный ответ и каждый вопрос Claude с вариантами ответа переводятся сами. Программа один раз спрашивает разрешения («Разрешить» или «Только по кнопке RU»); пока вы не ответили, ответы сами никуда не отправляются. Передумали — галочка «Переводить каждый ответ Claude автоматически» в Настройках: поставьте или снимите её и нажмите «Сохранить». Вторая галочка — сразу читать перевод вслух.
- **В заголовке окна перевода** видно, какая служба перевела ответ: Google, MyMemory или Яндекс.

Ограничения: окно Claude должно быть видно на экране (не свёрнуто и не закрыто целиком другим окном) — иначе программа попросит его открыть. Если Claude пишет, но текста ещё нет, кнопка «💬» переведёт предыдущий законченный ответ (внизу окна будет пометка). Голосу Windows (запасному) нужен голос вашего языка в системе (русский обычно есть; если нужного нет — Параметры → Время и язык → Речь → Добавить голоса). Программа берёт ответ кнопкой «Копировать» самого Claude и потом возвращает в буфер обмена всё, что там было: текст, картинку, скопированные файлы.

## Настройки

- **Языки** — с какого и на какой переводить. По умолчанию с русского на английский. Если выбрать одинаковые языки, текст вставится без перевода.
- **Язык программы** — на каком языке меню, окна и сообщения программы: любой из 15 языков, по умолчанию — как язык, с которого переводите. После смены языка программа сама перезапускается.
- **Способ распознавания речи:**
  - *Google* — бесплатно, без ключа, работает сразу;
  - *Yandex SpeechKit* — нужен ключ Yandex Cloud (см. ниже);
  - *Whisper* — офлайн, работает без интернета (см. «Офлайн-режим»).
- **Переводчик по умолчанию:** «Авто» (Яндекс, если указан ключ, иначе бесплатный), «Только Яндекс», «Только бесплатный», «На компьютере, без интернета» или «На компьютере, точный» (нужное скачивается при выборе). Если в режиме «Авто» Яндекс не ответил, программа переведёт бесплатным переводчиком и напишет об этом в окошке.
  Бесплатный перевод — это Google, а если Google отказывает (иногда он часами отвечает «слишком много запросов»), программа сама переводит через запасной бесплатный сервис MyMemory. Какой сработал — видно в окошке результата. У MyMemory есть дневной лимит (около 5000 символов); если и он исчерпан, поможет ключ Яндекса.
- **Если онлайн не отвечает** — какой офлайн-переводчик включится вместо онлайн-переводчика: «Авто» (точный, если скачан, иначе лёгкий), «Точный», «Лёгкий» или «Не переключаться». Нужное скачивается при выборе. Какой переводчик сработал, видно в заголовке окна перевода.
- **Ключ Yandex Cloud и ID каталога** — ключ вводится скрытыми символами и хранится зашифрованным средствами Windows.
- **Куда вставлять** — в Claude Desktop или в любое активное окно. В Claude перевод попадает в поле ввода открытой сессии, даже если до этого курсор стоял в дереве файлов или терминале.
- **Запускать вместе с Windows** — программа будет стартовать сама при входе в Windows.
- **Проверять обновления (GitHub): при запуске и 5 раз в сутки** — при старте и потом каждые 4 часа 48 минут, пока программа работает, она спрашивает GitHub о новой версии и, если она есть, предлагает «Обновить»: скачает установщик, сверит его с GitHub и откроет обычную установку (настройки сохранятся). «Позже» — напомнить при следующей проверке, «Пропустить эту версию» — больше не напоминать о ней. Без галочки программа не проверяет обновления сама; кнопка «Проверить сейчас» — проверить вручную.

Всё о переводе — на вкладке «Перевод». Изменения начинают действовать сразу после «Сохранить», перезапуск не нужен (кроме смены языка программы — тогда она перезапускается сама).

## Ключ Yandex Cloud (необязательно)

Ключ нужен, только если вы хотите переводить через Яндекс Переводчик или распознавать речь через Yandex SpeechKit. Это платные сервисы Yandex Cloud (у новых аккаунтов обычно есть стартовый грант).

1. Зайдите на сайт **console.yandex.cloud** под своим Яндекс ID и создайте платёжный аккаунт, если консоль попросит.
2. Откройте свой **каталог** (обычно он называется `default`). Его ID — строка под названием каталога на главной странице; её можно скопировать в поле «Идентификатор каталога».
3. В каталоге откройте раздел **«Сервисные аккаунты»** и создайте сервисный аккаунт. Дайте ему роли **`ai.translate.user`** и **`ai.speechkit-stt.user`**.
4. Откройте созданный сервисный аккаунт, нажмите **«Создать новый ключ» → «Создать API-ключ»** и скопируйте ключ (он показывается только один раз).
5. В программе: значок в трее → **«Настройки»** → вставьте ключ в поле «API-ключ Yandex Cloud», при желании — ID каталога → «Сохранить».

Если ключ не подошёл, программа напишет «Ключ Yandex Cloud не подошёл». Никому не пересылайте ключ.

## Офлайн-режим (Whisper)

В настройках выберите движок **«Whisper — офлайн»** и размер модели:

- *base* — быстрая, около 150 МБ;
- *small* — сбалансированная, около 500 МБ (по умолчанию);
- *medium* — самая точная, около 1,5 ГБ, работает медленнее.

При первом выборе программа сама скачает библиотеку и модель и покажет ход загрузки прямо в окне настроек. Это делается один раз, дальше речь распознаётся без интернета. Если скачать не удалось, останется прежний движок.

Whisper только распознаёт речь. Чтобы и перевод шёл без интернета, выберите переводчик «На компьютере, без интернета» или «На компьютере, точный».

## Конфиденциальность

Программа не собирает никаких данных и не следит ни за вами, ни за компьютером: в ней нет аналитики, телеметрии, рекламы, учётных записей и регистрации. Настройки и журнал хранятся только на вашем компьютере (`%APPDATA%\NeuralClientTranslator`), ключ Яндекса — в зашифрованном виде. Программа ничего не отправляет автору.

В интернет уходит только то, без чего не сделать работу, и только тем службам, которые выполняют её:

- текст для перевода — выбранному переводчику (Google, MyMemory или Яндекс); с переводом на компьютере текст никуда не уходит;
- запись голоса — выбранной службе распознавания (Google или Yandex SpeechKit); с Whisper речь не покидает компьютер;
- текст для чтения вслух — голосу Microsoft или Google Переводчика (голос Windows работает без интернета);
- запрос к GitHub о новой версии — его можно выключить галочкой «Проверять обновления».

Микрофон работает только во время записи, которую вы включили сами. Ответы Claude программа читает с экрана, когда вы нажимаете «💬», а при автопереводе — после каждого законченного ответа и когда Claude задаёт вопрос; текст ответа отправляется выбранному переводчику. Автоперевод работает только после вашего «Разрешить»; разрешение можно отозвать в Настройках. Программа сразу возвращает ваш прежний буфер обмена.

## Поддержать автора

Для личного некоммерческого использования программа бесплатна, все функции доступны без оплаты. Если она помогает, можно перевести любую сумму на Boosty: **[поддержать автора](https://boosty.to/kopanev_a/donate)**. Boosty попросит войти в свой аккаунт.

Та же ссылка есть в меню значка в трее и внизу окна настроек. Через неделю после первого запуска программа один раз напомнит о ней в небольшом окне; окно само закрывается через 20 секунд (пока на нём мышь — ждёт) и больше не появляется.

## Если что-то не так

- **«Claude Desktop не найден — перевод в буфере обмена»** — Claude Desktop не запущен. Перевод не потерян: откройте Claude и нажмите Ctrl+V.
- **«Микрофон не найден или занят»** — проверьте, что микрофон подключён и не занят другой программой, и что в «Параметры Windows → Конфиденциальность → Микрофон» доступ для приложений включён.
- **«Речь не распознана»** — запись была слишком короткой или тихой. Говорите чуть громче и держите запись дольше секунды.
- **«Некорректная комбинация клавиш»** — в настройках введена клавиша, которую программа не знает. Пример правильной записи: `ctrl+alt+space`, `ctrl+shift+f9`.
- **«Поле ввода Claude не найдено — перевод в буфере обмена»** — в Claude открыта страница без поля ввода (например, настройки Claude). Вернитесь в разговор и нажмите Ctrl+V.
- **Пока Claude управляет компьютером**, окна программы (строка ввода, окно перевода) исчезают: Claude сам прячет программы, которым не разрешил управление, — это защита вашей конфиденциальности, а не ошибка. Когда Claude закончит, окна появятся снова. Чтобы они оставались видны, разрешите Claude программу «Translator for the Neural Client», когда он спросит, какими приложениями управлять. Перевод при этом вставляется в Claude как обычно.
- После вставки ваш прежний буфер обмена возвращается сам примерно через секунду.
- Журнал ошибок: `%APPDATA%\NeuralClientTranslator\translator.log`. Там же хранятся настройки (`config.json`) и офлайн-модели (`models`).

## Исходный код

В репозитории лежит исходный код программы (папка `neural_client_translator`). Обычным пользователям он не нужен — достаточно установщика из [Releases](https://github.com/kopanev953666/Translator-for-the-Neural-Client/releases/latest).

Запуск из исходного кода (нужен Python 3.11 или новее):

1. Скачайте репозиторий: зелёная кнопка **Code** → **Download ZIP**, распакуйте.
2. Запустите `install.bat` — он установит нужные библиотеки и создаст ярлык на рабочем столе.
3. Дальше программу можно запускать ярлыком или файлом `run.bat`.

## Лицензия

Программа распространяется по лицензии [PolyForm Strict 1.0.0](LICENSE). Коротко:

- **Можно:** бесплатно пользоваться программой в личных некоммерческих целях (для себя, учёбы, хобби), а также учебным, благотворительным, научным и государственным организациям.
- **Нельзя:** использовать её в коммерческой работе, изменять её, распространять копии (в том числе выкладывать установщик на другие сайты) и делать на её основе свои программы. Делиться можно ссылкой на эту страницу.
- **Для коммерческого использования** нужно отдельное разрешение — напишите автору через [Issues](https://github.com/kopanev953666/Translator-for-the-Neural-Client/issues).

Это краткий пересказ; юридически действует только текст в файле [LICENSE](LICENSE).

## In English

Author's page on Boosty: [https://boosty.to/kopanev_a](https://boosty.to/kopanev_a)

Translator for the Neural Client is a program for Windows 10/11, free for personal, non-commercial use. It lets you work with Claude Desktop in your own language while Claude itself works in English.

- **Your language → English in Claude.** Press a hotkey and speak, or type in a small input bar that stays on top of all windows. The program translates the text into English and puts it into the Claude Desktop input box. You send it yourself: the program never presses Enter.
- **Claude's replies → your language.** The «💬» button translates Claude's replies with the program's own translator, so no Claude tokens are spent. Headings, lists, tables, links and code keep their formatting.
- **Reading aloud.** The translation can be read aloud with a natural Microsoft voice; if that service doesn't answer, Google Translate's voice reads it, and without internet the Windows voice does.
- **Free from the start.** Speech recognition (Google) and translation work without any keys right after installation. Optional: Yandex Translate and Yandex SpeechKit with your own key, offline speech recognition (Whisper) and offline translation.

- **Menus and windows in 15 languages.** By default the program speaks your language (the one you translate from); you can change it in Settings → «Program language». The program restarts itself to switch.
- **No data collection, no tracking.** No analytics, telemetry, ads, accounts or sign-up; see [Privacy](#privacy).

The translation languages are chosen in Settings: 15 languages are available, Russian → English by default.

### Why: token use

Claude counts work in tokens, small pieces of text. Tokens use up your subscription limits, and with the API they set the price. The same text takes more tokens in other languages than in English. We measured this with Claude's own token counter: three texts on different topics, each translated into all 15 languages of the program. The table shows all three texts together.

| Language | Tokens compared with English | Extra |
|---|---|---|
| English | 1.00 | — |
| Chinese | 1.18 | +18% |
| Russian | 1.47 | +47% |
| Ukrainian | 1.53 | +53% |
| Portuguese | 1.57 | +57% |
| Spanish | 1.58 | +58% |
| Japanese | 1.61 | +61% |
| Italian | 1.69 | +69% |
| French | 1.79 | +79% |
| Belarusian | 1.83 | +83% |
| Polish | 1.91 | +91% |
| Turkish | 1.93 | +93% |
| Korean | 2.01 | +101% |
| Kazakh | 2.08 | +108% |
| German | 2.09 | +109% |

The order of the languages is almost the same for each of the three texts; for a single text a number can differ by a few percent. Opus, Sonnet and Haiku (version 5.5) count tokens the same way, so the table holds for all three. Measured on 13 December 2026. Opus 5.6 and Sonnet 5.6 give the same numbers for the Russian and English texts (checked on 22 December 2026; the other languages were not measured again).

The extra cost applies both ways: Claude's replies in your language would cost the same extra. So the program gives Claude English and translates the replies back itself, without spending Claude tokens.

### Installation

1. Download **`NeuralClientTranslator-Setup-<version>.exe`** from [Releases](https://github.com/kopanev953666/Translator-for-the-Neural-Client/releases/latest) and run it. It installs into your user folder (`%LOCALAPPDATA%\Programs\Translator for the Neural Client`); no administrator rights and no Python are needed.
2. The installer speaks your Windows language (English if it doesn't have it) and first asks which of the 15 languages the program should use; the language names are shown in the installer's language. When updating, the language the program already uses is preselected.
3. Windows may warn that the publisher is unknown, because the program has no paid digital signature. Click «More info» (Подробнее) → «Run anyway» (Выполнить в любом случае).
4. The program appears as an icon in the system tray and as an input bar at the bottom of the screen. New versions are offered automatically: the program checks at startup and 5 times a day, and this can be turned off in Settings.

### Installation on Mac

Tested on macOS 15 (Intel Mac). On Apple M1–M4 Macs it should run through Rosetta, but this has not been tested yet.

1. Download **`NeuralClientTranslator-<version>-mac.dmg`** from [Releases](https://github.com/kopanev953666/Translator-for-the-Neural-Client/releases/latest), open it and drag «Translator for the Neural Client» into Applications. Then eject the installer disk and start the program from Applications or Launchpad.
2. The program has no Apple signature, so on the first start macOS says it cannot verify the developer. Click «Done», open System Settings → Privacy & Security, click «Open Anyway» at the bottom and confirm with your Mac password.
3. **Accessibility** is needed to paste into Claude, translate replies and catch hotkeys. macOS asks for it on the first start: «Open System Settings» → Privacy & Security → Accessibility → turn on «Translator for the Neural Client». The program restarts by itself a couple of seconds later.
4. **Microphone** — macOS asks the first time you record; click «Allow».
5. The program's icon is in the menu bar at the top right (not in the Dock).

Hotkeys are the same with Mac names: Ctrl = Control, Alt = Option, Win = Command. Updates: from version 1.0.48 the program offers new versions by itself (at startup and 5 times a day): click «Update» and it downloads the update, replaces itself and opens again; permissions are kept. From 1.0.47, update once by hand: download the new `.dmg` and replace the program in Applications (quit it first).

### First steps

1. Open Claude Desktop.
2. Press **Ctrl+Alt+Space** and say a phrase.
3. Press **Ctrl+Alt+Space** again. In a couple of seconds the translation appears in Claude's input box. Check it and press Enter yourself.

Or type the text in the input bar and press **Enter**: the translation goes into Claude the same way. **Shift+Enter** starts a new line.

If you tend to type into Claude's own box by mistake, turn on **Colored border of the input bar** in Settings: five colors, three widths, and light that runs around the border if you tick **Shimmers around**. It is off by default.

### Hotkeys

| Keys | What they do |
|---|---|
| Ctrl+Alt+Space | start recording / stop recording and paste the translation |
| Ctrl+Alt+T | open a window for typing text |
| Ctrl+Alt+R | translate the text in the clipboard into your language |

Keys can be changed in Settings, tab «Клавиши». There you can also set keys for translating Claude's reply, reading aloud and showing or hiding the input bar.

### Translating Claude's replies

- **The «💬» button** in the input bar (it shows your language code, for example RU or DE) translates the last finished reply in the open Claude session and shows it in a window above the bar.
- **Offline translation:** in Settings choose the on-computer translator («На компьютере, без интернета»). The program downloads the dictionaries for your language pair once (130 to 350 MB) and also uses them when the free services fail. It is less accurate than Google or Yandex and is not available for Belarusian and Kazakh. Dictionaries come from [Argos Translate](https://www.argosopentech.com/) (models trained on [OPUS](https://opus.nlpl.eu/) data, partly CC BY).
- **Accurate offline translation** (Windows only): the «On this computer, accurate» translator. It sees the whole passage instead of one sentence, so it understands context better, and it covers all 15 languages. It needs a good graphics card; the program downloads about 1.4 GB once and checks that it works on your computer. It also steps in when the free services fail. It is Tencent's [Hy-MT3](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF) model (Apache 2.0 license), run by [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT license).
- **If online does not answer:** in Settings choose the default translator and the offline one that takes over when the online one fails: automatic, accurate, light or none. What you choose is downloaded right away.
- **While Claude is still writing**, the button translates what is already written; press it again to add the rest.
- **How many replies:** by default the program decides itself: several short replies (one or two sentences) are translated together, up to five; a long reply is translated alone. Right-click the button to choose one, two or three replies instead.
- **Claude's next-step box** (the recap, question and answer buttons Claude shows when it finishes) is translated too and pinned at the bottom of the translation window in a frame, like in Claude. The buttons there are labels only: answer in Claude.
- **Questions and the task list:** when Claude asks a question with answer options, the button translates the question and every option, framed like in Claude («Question 1 of 3», each option in its own frame). With several questions, the open one is translated; after moving to the next, press the button again. With automatic translation on, there is nothing to press: each question is translated by itself. Claude's task list is translated too, with ✓ for done and ◐ for in progress.
- **Window size:** the translation window fits the text: small for a short reply, taller for a long one, up to all the free space above the input bar. The scroll bar appears only when the text doesn't fit.
- **In the translation window:** «Копировать» (Copy) copies the whole translation, or only the part you selected with the mouse; right-click the text for a copy menu. «🔊 Читать вслух» (Read aloud) and «✕» (Close).
- **Automatic translation:** each finished reply and each question with answer options is translated by itself, and can also be read aloud. The program asks for permission once («Allow» or «Only with the RU button»); until you answer, nothing is sent by itself. Changed your mind? Use the «Translate every Claude reply automatically» box in Settings.
- **The translation window's title** shows which service translated the reply: Google, MyMemory, Yandex or your computer.
- **While Claude controls the computer**, the program's windows disappear: Claude hides apps it was not allowed to control, to protect your privacy; this is not a bug. They come back when Claude is done. To keep them visible, allow «Translator for the Neural Client» when Claude asks which apps it may control.

The Claude window must be visible on screen (not minimized or fully covered by another window). The program takes the reply with Claude's own Copy button and then restores everything that was in your clipboard.

### Privacy

The program collects no data and does not monitor you or your computer: there is no analytics, telemetry, ads, accounts or sign-up, and nothing is sent to the author. Settings and the log stay on your computer (`%APPDATA%\NeuralClientTranslator`); the Yandex key is stored encrypted.

Only what the work needs goes online, and only to the service that does it:

- text to translate — to the translator you chose (Google, MyMemory or Yandex); with offline translation the text stays on your computer;
- your voice recording — to the recognition service you chose (Google or Yandex SpeechKit); with Whisper, speech never leaves your computer;
- text to read aloud — to the Microsoft or Google Translate voice (the Windows voice works offline);
- a version check to GitHub — you can turn it off with the «Check for updates» box.

The microphone records only when you start a recording. Claude's replies are read from the screen when you press «💬» and, with automatic translation, after every finished reply and when Claude asks a question; the reply text is sent to the translator you chose. Automatic translation works only after you click «Allow»; you can withdraw it in Settings. Your clipboard is restored right after.

### Support the author

For personal, non-commercial use the program is free, and all features are available without payment. If it helps you, you can send any amount on Boosty: **[support the author](https://boosty.to/kopanev_a/donate)**. Boosty will ask you to sign in.

### License

The program is licensed under [PolyForm Strict 1.0.0](LICENSE). In short: you may use it for free for personal, non-commercial purposes (and so may educational, charitable, research and government organizations). You may not use it in commercial work, change it, share copies (including uploading the installer elsewhere) or build your own programs on it; share a link to this page instead. For commercial use, ask the author via [Issues](https://github.com/kopanev953666/Translator-for-the-Neural-Client/issues). Only the text in [LICENSE](LICENSE) is legally binding.
