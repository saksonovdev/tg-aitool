# tg-aitool: справка и разработка

| Задача | С чего начать |
|---|---|
| Подключить Telegram | [Установка и RikkaHub](../README.md#подключение-rikkahub) · [Диагностика](../README.md#диагностика) |
| Проверить доступ в RikkaHub | [Шесть инструментов чтения](contracts.md) · [Пример чтения поста](contracts.md#чтение-поста-по-id) |
| Сверить и обновить пару | [Версии](../CHANGELOG.md) · [С v0.1.0 и v0.1.1 на v0.1.2](../README.md#переход-на-v012) · [С v0.1.2 на v0.1.3](../README.md#привязка-к-аккаунту) |
| Проверить кандидата v0.1.3 | [Установка по SHA, проверки на телефоне и форма отчёта](iterations/0006-acceptance/v0.1.3.md) |
| Разобраться в архитектуре | [Сервер и CLI](decisions/0001-mcp-server.md) · [Выбор установленной версии](decisions/0002-stable-runtime.md) |
| Воспроизвести проблему | [Меню и остановка](iterations/0003-cli-tui-stability/README.md) · [Проверки на устройстве](iterations/0006-acceptance/README.md) |
| Подготовить выпуск | [Установка](iterations/0005-bootstrap/README.md) · [Совместимость пары](iterations/0004-release/README.md) · [План](../ROADMAP.md) |

## Куда направить задачу

Установка, вход, выбор чатов, запуск и обновления относятся к [tg-aitool](https://github.com/saksonovdev/tg-aitool/issues). Формат ответа, права на сервере и новые инструменты — к [telegram-mcp](https://github.com/saksonovdev/telegram-mcp/issues). Для ошибки на стыке опиши один случай и свяжи задачи ссылкой. Используй вымышленные сообщения.

Перед изменениями: [AGENTS.md](../AGENTS.md) → [порядок работы и шаблон PR](development.md) → [проверки](quality-gates.md).
