# История изменений

## v0.2.0 · в разработке

- В ветке [чтения по ссылке](https://github.com/saksonovdev/tg-aitool/issues/38) `tgai start` открывает седьмой инструмент — [`get_message_by_url`](docs/contracts.md#чтение-поста-по-ссылке). Нужен R на весь канал или супергруппу. Сервер возвращает один пост в Markdown. Отправка по-прежнему отключена.
- Закреплён [`fd31663a53ff`](https://github.com/saksonovdev/telegram-mcp/commit/fd31663a53ffb2d59e91f6ba0d0a4cf4bc803436) (3.5.96). Зависимости и формат настроек кандидата v0.1.3 сохранены. [Проверка на телефоне](docs/iterations/0006-acceptance/v0.2.0.md) отложена до завершения доработок.
- В `main` на момент ответвления и в [последнем выпуске v0.1.2](https://github.com/saksonovdev/tg-aitool/releases/tag/v0.1.2) доступны шесть инструментов. `tgai update` до публикации стабильной v0.2.0 эту ветку не установит.
- Из CLI и шаблона нового загрузчика удалены остаточные ветки `attach`, `bridge`, `rollback` и скрытый алиас `token`; остался только `mcptoken`. Эти имена получают общий ответ неизвестной команды с кодом 1. [Список команд](docs/contracts.md#команды-cli-в-v020).
- Добавлена команда [`tgai uninstall [--purge]`](README.md#удаление-установки): подтверждённое удаление команды, сессии, токена, слотов и окружений; `--purge` отдельно удаляет исходные копии `tg-aitool` и `telegram-mcp`. [Проверки удаления](docs/contracts.md#удаление-установки-в-v020).

## v0.1.3 · кандидат

**Первое обновление с v0.1.2 после публикации:** останови MCP через `tgai stop` до подтверждения `tgai update`. Проверь версию, заново выбери чаты в `tgai permissions`, выполни `tgai start` и `tgai doctor`. Замени заголовок `Authorization` в RikkaHub. [Порядок перехода](README.md#привязка-к-аккаунту).

Сервер остаётся на [`c78fdeb83889`](https://github.com/saksonovdev/telegram-mcp/commit/c78fdeb8388912708ba5ebd4954f1caf40ff831b) (3.5.96). В `tgai start` по-прежнему шесть инструментов чтения. Отправка и чтение по ссылке отключены.

### Аккаунт и права

- [Права и токен MCP привязаны к аккаунту Telegram](https://github.com/saksonovdev/tg-aitool/issues/18). При повторном входе в тот же подтверждённый аккаунт выбор сохраняется. При смене аккаунта запуск блокируется до нового выбора и замены токена.
- После [снятия последнего R](https://github.com/saksonovdev/tg-aitool/issues/25) `tgai permissions` сохраняет выбор и объясняет, как вернуть чтение. Подсказка запуска появляется только при наличии R. Отметка W сохраняется без права отправки.
- [Меню прав на низком экране](https://github.com/saksonovdev/tg-aitool/issues/23) показывает список и кнопки от 28×14. При нехватке места оно блокирует выбор и сохранение. После прокрутки первое нажатие на клавишу выбора возвращает скрытое выделение на экран.
- При [ошибке в `config.json`](https://github.com/saksonovdev/tg-aitool/issues/24) `tgai start` и `tgai permissions` подсказывают, как исправить файл, до подключения к Telegram. Проверяются оба списка прав.
- [`tgai permissions`](https://github.com/saksonovdev/tg-aitool/issues/20) отменяет сохранение при конфликте, в том числе если `config.json` удалили во время выбора чатов.
- [`tgai config`](https://github.com/saksonovdev/tg-aitool/issues/19) открывает редактор только после проверки остановки MCP и удерживает блокировку сессии до закрытия редактора. Сервер читает права под этой же блокировкой.

### Запуск и обновление

- [`tgai start`](https://github.com/saksonovdev/tg-aitool/issues/21) проверяет порт, процесс, блокировку и HTTP 401 без токена. При обновлении и восстановлении пары применяется та же проверка готовности.
- [`tgai status`](https://github.com/saksonovdev/tg-aitool/issues/22) различает активную сессию `tgai`, подтверждённую остановку и ошибку проверки tmux. При ошибке проверка завершается с ненулевым кодом.
- Добавлен [прямой переход с v0.1.0 и v0.1.1 на v0.1.2](README.md#переход-на-v012) из отдельной копии через `migrate.py`. Опубликованные теги и встроенные в них команды не изменились.
- `tgai update` берёт окружения из выбранной пары. Если меняется только версия самого `telegram-mcp`, обновлятор пересобирает его без скачивания зависимостей и сверяет установленную версию. Изменения сторонних зависимостей по-прежнему требуют отдельной миграции.
- [CI проверяет профиль `tgai start`](https://github.com/saksonovdev/tg-aitool/issues/26) на ревизии `telegram-mcp` из `release.json`: шесть инструментов чтения, RichMessage в Markdown, пропущенные ID и отказ без R. Проверка выполняется без подключения к Telegram.

## [v0.1.2](https://github.com/saksonovdev/tg-aitool/releases/tag/v0.1.2) · 01.01.2027

- Сервер синхронизирован с upstream `3.5.96`: включены 51 исправление upstream `3.5.74–3.5.96` и сохранены `rich_format="markdown"`, проверка доступа и тесты форка. Закреплён [`c78fdeb83889`](https://github.com/saksonovdev/telegram-mcp/commit/c78fdeb8388912708ba5ebd4954f1caf40ff831b).
- В `pyproject.toml` и `uv.lock` сервера изменилась версия пакета (`3.5.73 → 3.5.96`). Автоматическое обновление с v0.1.0 или v0.1.1 остановится на проверке зависимостей и потребует ручной миграции; чистая установка v0.1.2 выполняется по README.

## [v0.1.1](https://github.com/saksonovdev/tg-aitool/releases/tag/v0.1.1) · 01.01.2027

- В выводе [`tgai version`](https://github.com/saksonovdev/tg-aitool/pull/11) изменены подписи: `tgai-tool` для CLI и `telegram-mcp git-…` для ревизии сервера.
- [Из CLI убраны](https://github.com/saksonovdev/tg-aitool/pull/12) `attach`, `bridge` и ручной `rollback`. Автоматическое восстановление при ошибках обновления сохраняется.
- [Отдельный загрузчик](https://github.com/saksonovdev/tg-aitool/pull/13) выбирает установленную пару перед импортом CLI. Условия миграции — в [ADR-0002](docs/decisions/0002-stable-runtime.md).
- Разделены версии, инструкции и [чек-лист приёмки](docs/iterations/0006-acceptance/README.md); добавлена форма отчёта в [PR #14](https://github.com/saksonovdev/tg-aitool/pull/14).
- Сервер закреплён на [`204a481d5d64`](https://github.com/saksonovdev/telegram-mcp/commit/204a481d5d64226687929708cb8a98c5c04f03b9). В [telegram-mcp #8](https://github.com/saksonovdev/telegram-mcp/pull/8) исправлены большие страницы `get_messages`.

## [v0.1.0](https://github.com/saksonovdev/tg-aitool/releases/tag/v0.1.0) · 30.12.2026

- Установка в Termux ARM64, вход в Telegram, выбор разрешённых чатов, `tgai doctor` и `tgai version --verbose`.
- `tgai start`: шесть инструментов чтения, поддержка Markdown в `get_messages`, проверка занятости сессии перед запуском tmux.
- Обновление пары и ручной `tgai rollback`. [Закреплённая ревизия сервера](https://github.com/saksonovdev/tg-aitool/blob/v0.1.0/release.json) — `9eab66007d5e`.
