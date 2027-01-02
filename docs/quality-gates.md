# Проверка и поставка

Создай ветку и отдельный worktree от проверенного `origin/main`. Зафиксируй критерии по [шаблону](development.md). Не изменяй рабочую копию, пока она обслуживает Telegram. Используй тестовые данные, не копируй в worktree файлы сессии или конфигурацию аккаунта.

## До публикации

Используй Linux с Python 3.14 и tmux, как в [CI](../.github/workflows/check.yml). Для проверки остановки нужен `/proc`. Временные окружения создай вне репозитория. Пример для Bash, из корня CLI:

```sh
(
  set -e
  work=$(mktemp -d)
  printf 'Каталог проверки: %s\n' "$work"
  python3.14 -m venv "$work/venv"
  export PATH="$work/venv/bin:$PATH"
  pin=$(python -c 'from updater import ROOT, pair; print(pair(ROOT)[1])')
  git clone --branch main --single-branch https://github.com/saksonovdev/telegram-mcp.git "$work/server"
  git -C "$work/server" merge-base --is-ancestor "$pin" origin/main
  git -C "$work/server" checkout --detach "$pin"
  python -m pip install -r requirements-ui.txt telethon==1.46.0 mcp==1.30.0 pydantic==2.13.4 "$work/server"
  python -m pip check
  command -v tmux
  bash -n install.sh
  PYTHONPATH="$work/server" bash check.sh
  git diff --check
)
```

Для получения зависимостей и исходников нужна сеть. Сами проверки используют фикстуры, временный HOME и loopback. Убедись, что тесты tmux не пропущены.

Для отдельной проверки профиля замени строку запуска `check.sh` в примере на `PYTHONPATH="$work/server" python -m unittest -v test_mcp_profile`. Укажи в `PYTHONPATH` один каталог с исходниками закреплённого сервера. Устанавливай сервер по пути к этой копии: имя `telegram-mcp` на PyPI занято другим проектом. При смене ревизии сверяй версии `mcp` и `pydantic` с `uv.lock`, а Telethon — с [установщиком](../bootstrap.py).

| Что доказывает пример | Где проверить |
|---|---|
| Чистый CLI без удалённых команд и алиаса `token`, выбор установленной версии | [CLI](../test_cli_trim.py), [загрузчик](../test_launcher.py), [селектор](../test_selector.py) |
| Удаление установки, отказы при чужих файлах, блокировках и остановке MCP | [uninstall](../test_uninstall.py) |
| Подготовка пары, переключение и восстановление | [Установщик](../test_bootstrap.py), [обновление](../test_update.py), [слоты](../test_slots.py) |
| Версия серверного пакета, выбор окружения и переход со старых тегов | [Подготовка слота](../test_stage.py), [миграция](../test_migrate.py) |
| Остановка и диагностика процесса | [tmux](../test_stop.py), [doctor](../test_diagnostics.py) |
| Изменения разрешений, навигация и отмена | [TUI](../test_picker.py), [размер окна и прокрутка](../test_small_screen.py) |
| Параметры `_run`, семь инструментов в v0.2.0, чтение по ID и ссылке, отказ без R и при попытке записи | [FastMCP и FakeTelegram](../test_mcp_profile.py) |
| Архивные сценарии Bridge, отдельно от действующего сервера | [Формат](../test_content.py), [FakeTelegram](../test_read.py), [loopback](../test_bridge_local.py) |
| Локальные ключи и действия с тестовой сессией | [Аккаунт](../test_account.py) |

## После публикации

Проверь удалённый SHA, CI и независимое ревью этого SHA. Не публикуй токены и содержимое личных чатов в отчёте. Только после согласования слей PR. Зелёный CI на Ubuntu не подтверждает поведение Termux или живого Telegram.

Автоматического развёртывания этим workflow нет. [Приёмка на устройстве](iterations/0006-acceptance/README.md) и [выпуск пары](iterations/0004-release/README.md) — отдельные этапы. Для изменения работающего MCP согласуй остановку. При ошибке останови поставку и подготовь revert PR. Данные авторизации сохраняй отдельно от кода.

## Диагностика запуска

`tgai version --verbose` показывает точку входа, выбранный каталог и ревизии CLI и MCP, Python и пути окружений. `tgai doctor` дополнительно проверяет доступность tmux, принадлежность панели, блокировку и HTTP 401 без токена. Не передавать токены, не читать сообщения, не менять сессию. При остановке, неоднозначности или занятой блокировке без сервера сообщать состояние без traceback. Тесты с временным HOME и подменённым HTTP, затем отдельная приёмка в Termux.
