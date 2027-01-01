# История изменений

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
