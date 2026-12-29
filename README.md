# tg-aitool (`tgai`)

Termux CLI for [telegram-mcp](https://github.com/saksonovdev/telegram-mcp). Experimental, not a sandbox. Keep the Telegram session private. Any application or agent with shell access to Termux can access it.

Install both repos side by side (e.g. in `~/devel/projects/gh/saksonovdev/`) as `telegram-mcp` and `tg-aitool`. Each needs `.venv` with the sibling telegram-mcp package and its dependencies installed. Put a symlink to `~/devel/projects/gh/saksonovdev/tg-aitool/tgai` on PATH (Python 3). Requires tmux, nano or EDITOR.

- `tgai login` — interactive Telethon login. Data lives outside Git in ~/.config/tg-aitool.
- `tgai config` — configure explicit signed numeric chat IDs (`{"allowed_chat_ids":[-1001234567890]}`). Empty list prevents startup. Restart after changes.
- `tgai start` — upstream read-only HTTP MCP at http://127.0.0.1:8765/mcp. Restrictions are application-level, not Telegram account scopes.
- `tgai token` — display the confidential Authorization header in your terminal.
- `tgai status`, `tgai attach`, `tgai stop` — manage the MCP tmux session. Status does not check Telegram connectivity.
- `tgai bridge` — optional alternative foreground mode on port 38761; uses AI Read / AI Post folders instead of numeric list. Explicitly added groups/channels and Saved Messages only. Sends plain text only after local confirmation. Not for simultaneous use with MCP. Type stop to exit.

Folder filtering uses chigwell/telegram-mcp. The original prototype is preserved in the fork history (969243a). Tests use mock data, not a live Telegram account.

## Выбор чатов в Termux

Останови MCP перед работой с сессией. `tgai me` проверяет вход. В интерактивном терминале `tgai chats`, `tgai groups`, `tgai channels`, `tgai folders` показывают диалоги, группы, каналы и папки соответственно.

`tgai permissions` открывает поиск fzf. `[+]` — доступ уже есть. Tab отмечает **изменения**, Enter показывает их (без отметок выбирает текущую строку), Esc отменяет. Для сохранения введи `да`. Пустой список запрещает запуск. Меню относится только к обычному MCP (`tgai start`), не к режиму `bridge`.
