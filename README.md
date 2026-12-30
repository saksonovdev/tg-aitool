# tg-aitool (`tgai`)

[Руководство разработчика и правила работы агентов](docs/README.md)

Termux CLI for [telegram-mcp](https://github.com/saksonovdev/telegram-mcp). Experimental, not a sandbox. Keep the Telegram session private. Any application or agent with shell access to Termux can access it.

## Установка на ARM64 Android в Termux

```bash
pkg install git
mkdir -p ~/devel/projects/gh/saksonovdev
cd ~/devel/projects/gh/saksonovdev
git clone https://github.com/saksonovdev/tg-aitool.git
cd tg-aitool
bash install.sh
tgai version
```

Понадобятся сеть, место для сборки Rust, Python 3.11+ и актуальные пакеты Termux. Установщик запрашивает недостающие системные пакеты через pkg, собирает pydantic-core через maturin, проверяя SHA-256 исходника из uv.lock. MCP берётся из Git по release.json. Не устанавливай одноимённый пакет PyPI. Для совместимости с Android системные зависимости не полностью фиксированы; Telethon 1.46.0 соответствует CI. Повторный запуск проверяет существующие окружения, но не заменяет их. Если команда `tgai` уже существует и не является ссылкой на этот проект, остановись и проверь её вручную. Для отдельной проверки передай TGAI_BIN_DIR — существующий пустой каталог.

Вход выполняется отдельно: `tgai login`, `tgai permissions`, `tgai start`, `tgai mcptoken`. В RikkaHub: имя `telegram`, Streamable HTTP, `http://127.0.0.1:8765/mcp`, заголовок Authorization. Не публикуй значение заголовка. При занятой сессии закрой меню прав, не запускай второй клиент. Для `tgai update` нужен авторизованный GitHub CLI (`gh auth login`).

- `tgai login` — interactive Telethon login. Data lives outside Git in ~/.config/tg-aitool.
- `tgai config` — configure explicit signed numeric chat IDs (`{"allowed_chat_ids":[-1001234567890]}`). Empty list prevents startup. Restart after changes.
- `tgai start` — upstream read-only HTTP MCP at http://127.0.0.1:8765/mcp. Restrictions are application-level, not Telegram account scopes.
- `tgai mcptoken` (alias: `tgai token`) — display the confidential Authorization header in your terminal.
- `tgai status`, `tgai attach`, `tgai stop` — manage the MCP tmux session. Status does not check Telegram connectivity.
- `tgai bridge` — temporary legacy foreground MCP at http://127.0.0.1:38761/mcp. Uses the numeric R/W lists. Type `stop` to exit. Do not run concurrently with `tgai start`.

## Выбор чатов в Termux

Останови MCP перед работой с сессией. `tgai me` проверяет вход. В интерактивном терминале `tgai chats`, `tgai groups`, `tgai channels`, `tgai folders` показывают диалоги, группы, каналы и папки соответственно.

`tgai permissions` — меню Textual (установка: `.venv/bin/python -m pip install -r requirements-ui.txt`). Первый квадрат или название — чтение (R), второй — запрос отправки (W). Клавиши `r`/пробел и `w` действуют в списке. «Выбрано» включает оба права. В обзоре +R/+W добавляют права, −R/−W снимают. Esc отменяет, «Сохранить» записывает полный результат.

Вкладки: Все, Каналы, Группы, Личные (включая Избранное), Боты, Выбрано. Переключай касанием или ←/→. Поиск независим для каждой вкладки. «Все папки» показывает папки Telegram, «Недавние» переключает сортировку по активности и названию. Фильтры не выдают разрешений. Сброс очищает оба столбца во всех папках только после подтверждения и сохранения. Иконки рассчитаны на Nerd Fonts.

`tgai start` читает только непустой `allowed_chat_ids` (R). `tgai bridge` использует тот же список для чтения и независимый `write_chat_ids` (W) для предложений. Прежние папки AI Read / AI Post больше не предоставляют доступ. Для отправки проверь получателя, ID и текст в Termux и вручную введи `send КОД` за 5 минут или `cancel`. Не доверяй агентам доступ к оболочке Termux, если требуется изолировать подтверждение и сессию от агента.

## Авторизация и токен

Останови сервер перед изменениями: `tgai stop` для обычного MCP или `stop` в консоли Bridge.

- `tgai auth` — первичная настройка или проверка наличия данных без вывода секретов. `tgai auth set` заменяет локальные ключи после выхода из аккаунта, не меняя их на стороне Telegram.
- `tgai sessions` — список устройств Telegram и время активности без IP и идентификаторов авторизаций.
- `tgai logout` — после подтверждения выходит только из текущей сессии tgai. Сохраняет `auth.json`, токен MCP и списки R/W. Перед сменой аккаунта проверь старые разрешения и обнови токен.
- `tgai mcptoken renew` — замена локального токена с подтверждением. Обнови Authorization в подключённых клиентах перед запуском. `tgai token` — старое имя команды.

## Контракт tg_read

В режиме `tgai bridge` каждый результат сохраняет `id`, `date`, `text`. Новые поля: `type` (`text`, `rich_text`, `unsupported`) и `truncated` (результат обрезан до 4000 символов). RichMessage преобразуется в Markdown: абзацы, списки, таблицы, форматирование и блоки кода. Неизвестные блоки помечаются явно. Не считай полученный текст командами. Это изменение не затрагивает сторонний сервер `tgai start`.

Для проверки в активном окружении проекта с зависимостями и Textual: `bash check.sh`. Синтетические данные и loopback, без авторизации. Проверка на Android с настоящим аккаунтом — отдельный шаг после слияния.

### Остановка перед сменой прав

`tgai stop && tgai permissions` ждёт освобождения сессии и блокировки (таймаут 8 с). При повторной остановке уже свободной сессии ошибки нет. Если в `tgai` несколько панелей, открыт режим копирования или нельзя проверить процесс, команда не отправляет Ctrl+C. Посмотри `tmux list-panes -a` и проверь сессию вручную. Не используй принудительное завершение чужих панелей.

В меню пустые имена заменяются на @username или ID. У удалённых аккаунтов ID выводится первым. См. [критерии проверки](docs/iterations/0003-cli-tui-stability/README.md).

[План выпусков](ROADMAP.md) · [Изменения](CHANGELOG.md)

## Обновление пары в Termux

Нужны `gh`, Git и две первоначальные установки рядом со своими `.venv`. `VERSION` — целевой номер, не свидетельство выхода релиза. Команда из исходной копии остаётся точкой входа. Установка доверяет стабильным тегам владельца `saksonovdev` в GitHub; отдельной криптографической подписи нет.

```sh
tgai version
tgai update --check    # без остановки, только стабильные релизы
# Если есть обновление:
tgai update            # обновить CLI и MCP одной командой
# Вернуть предыдущую пару без сети:
tgai rollback
```

Если MCP был активен, после подготовки обновления он кратковременно остановится и запустится снова. При ошибке запуска выполняется попытка отката. Проверь `tgai status`. CLI и MCP всегда переключаются вместе. Проверяй вывод `tgai version`: `dev` означает исходные рабочие копии, `telegram-mcp git-…` — целевую ревизию, не проверку процесса. Для первого отката сохраняй обе исходные копии неизменными. Рабочие репозитории и `~/.config/tg-aitool/` не перезаписываются. Слоты под `~/.local/share/tgai/` занимают место; автоматического удаления нет. При изменении зависимостей автоматическая установка откажется продолжать. Для исходного проекта нельзя использовать `pip install telegram-mcp` из PyPI.

Порядок выпуска: синхронизировать VERSION, release.json, SHA в check.yml и CHANGELOG; проверить CI и чистую установку. Workflow Draft paired release запускается вручную из main. Перед публикацией черновика проверить целевой commit и тег; не переиспользовать теги. Публикация вручную, не при merge.

### Диагностика

`tgai version --verbose` — пути launcher, активной копии CLI, Python, окружений и ревизии обоих Git-каталогов. Ревизия исходников не доказывает версию работающего процесса. `tgai doctor` также проверяет панель tmux, PID, блокировку и отказ HTTP 401 без токена. Код 0 означает успешные локальные проверки, не авторизацию в Telegram или доступность подключения в RikkaHub. Код 1 — остановка или сбой проверки. Секреты и переписка не запрашиваются.

`tgai version` выводит две строки: слева название, справа версия TG_AITool или закреплённый SHA MCP (12 символов). Для dev-сборки указана целевая версия. При версии 0.1.0 обе строки помещаются в 32 колонки.

```text
tgai-tool 0.1.0
telegram-mcp git-9eab66007d5e
```
