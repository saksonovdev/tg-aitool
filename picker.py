"""Local allowlist editor; no Telegram or filesystem access."""
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option


class Picker(App):
    AUTO_FOCUS = "#chats"
    CSS = '''
    Screen { background: #1e1e2e; color: #cdd6f4; }
    #count { color: #a6e3a1; text-style: bold; height: auto; }
    Input, OptionList { background: #181825; border: round #585b70; padding: 0; }
    Input:focus, OptionList:focus { border: round #89b4fa; }
    OptionList { height: 1fr; }
    OptionList > .option-list--option-highlighted { background: #45475a; color: #cdd6f4; }
    #hint { height: auto; color: #bac2de; }
    Horizontal { height: 3; }
    Button { width: 1fr; min-width: 8; }
    #ok { background: #a6e3a1; color: #11111b; }
    '''
    BINDINGS = [Binding('escape','cancel',priority=True),
                Binding('enter','enter_key',priority=True),
                Binding('slash','search')]

    def __init__(self, rows, old):
        super().__init__()
        self.rows = rows
        self.order = sorted(rows, key=lambda k: k not in old)
        self.old = set(old)
        self.chosen = set(old)
        self.review = False
        self.visible_ids = []

    def compose(self) -> ComposeResult:
        yield Static(id='count')
        yield Input(placeholder='Поиск по имени или ID',id='search')
        yield OptionList(id='chats')
        yield Static(id='hint')
        with Horizontal():
            yield Button('Отмена',id='back')
            yield Button('Далее',id='ok')

    def on_mount(self):
        self.chats = self.query_one(OptionList)
        self.search = self.query_one(Input)
        self.refresh_list()
        self.chats.focus()

    def label(self, k):
        yes = k in self.chosen
        mark = ('+ Дать: ' if yes else '− Убрать: ') if self.review else ('[✓] ' if yes else '[ ] ')
        text = Text(mark, style='bold #a6e3a1' if yes else ('#f38ba8' if self.review else '#a6adc8'))
        text.append(self.rows[k],style='#cdd6f4')
        if self.review: text.append(f' ({k})',style='#bac2de')
        return text

    def counts(self):
        changes = len(self.chosen ^ self.old)
        self.query_one('#count',Static).update(f'Чтение: {len(self.chosen)}/{len(self.rows)} · Изменений: {changes}')
        self.query_one('#ok',Button).disabled = not changes

    def refresh_list(self):
        q = self.search.value.strip().casefold()
        self.visible_ids = [k for k in self.order if (k in (self.old ^ self.chosen) if self.review else q in self.rows[k].casefold() or q in str(k))]
        self.chats.clear_options()
        self.chats.add_options([Option(self.label(k),id=str(k)) for k in self.visible_ids])
        if self.visible_ids: self.chats.highlighted = 0
        self.search.display = not self.review
        self.query_one('#back',Button).label = 'Назад' if self.review else 'Отмена'
        self.query_one('#ok',Button).label = 'Сохранить' if self.review else 'Далее'
        hint = 'Проверь изменения · Esc назад' if self.review else 'Тап / пробел: ✓ · / поиск · Enter далее · Esc отмена'
        self.query_one('#hint',Static).update(hint if self.visible_ids else 'Ничего не найдено')
        self.counts()

    def on_input_changed(self):
        if not self.review: self.refresh_list()

    def on_option_list_option_selected(self,event):
        if self.review: return
        k = int(event.option.id)
        self.chosen.symmetric_difference_update({k})
        self.chats.replace_option_prompt(str(k),self.label(k))
        self.counts()

    def on_key(self,event):
        if self.focused is self.chats and event.key=='space':
            event.stop(); event.prevent_default(); self.chats.action_select()
        elif self.focused is self.search and event.key=='down':
            event.stop(); event.prevent_default(); self.chats.focus()

    def action_search(self):
        if not self.review: self.search.focus()

    def action_cancel(self):
        if not self.review: return self.exit(None)
        self.review=False; self.refresh_list(); self.chats.focus()

    def action_enter_key(self):
        if self.focused is self.search: return self.chats.focus()
        if self.focused is self.query_one('#back'): return self.action_cancel()
        self.advance()

    def advance(self):
        if self.chosen == self.old: return
        if self.review: return self.exit(set(self.chosen))
        self.review=True; self.refresh_list(); self.chats.focus()

    def on_button_pressed(self,event):
        if event.button.id=='back': self.action_cancel()
        else: self.advance()
