# История изменений

## После v0.1.0 · в разработке

- В выводе [`tgai version`](https://github.com/saksonovdev/tg-aitool/pull/11) изменены подписи: `tgai-tool` для CLI и `telegram-mcp git-…` для ревизии сервера.
- [Из CLI убраны](https://github.com/saksonovdev/tg-aitool/pull/12) `attach`, `bridge` и ручной `rollback`. Автоматическое восстановление при ошибках обновления сохраняется.
- [Отдельный загрузчик](https://github.com/saksonovdev/tg-aitool/pull/13) выбирает установленную пару перед импортом CLI. Условия миграции — в [ADR-0002](docs/decisions/0002-stable-runtime.md).

## [v0.1.0](https://github.com/saksonovdev/tg-aitool/releases/tag/v0.1.0) · 30.12.2026

- Установка в Termux ARM64, вход в Telegram, выбор разрешённых чатов, `tgai doctor` и `tgai version --verbose`.
- `tgai start`: шесть инструментов чтения, поддержка Markdown в `get_messages`, проверка занятости сессии перед запуском tmux.
- Обновление пары и ручной `tgai rollback`. [Закреплённая ревизия сервера](https://github.com/saksonovdev/tg-aitool/blob/v0.1.0/release.json) — `9eab66007d5e`.
