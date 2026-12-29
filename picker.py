"""Local allowlist editor; no Telegram or filesystem access."""
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option


class Picker(App):
    FILTERS = ('Все', 'Каналы', 'Группы', 'Личные', 'Боты', 'Выбрано')
    TYPES = ((), ('Канал',), ('Группа',), ('Личный','Избранное'), ('Бот',), ())
    AUTO_FOCUS = "#chats"
    CSS = '''
    Screen { background: #1e1e2e; color: #cdd6f4; }
    #count { color: #a6e3a1; text-style: bold; height: auto; }
    Input, OptionList { background: #181825; border: round #585b70; padding: 0; }
    Input:focus, OptionList:focus { border: round #89b4fa; }
    OptionList { height: 1fr; }
    OptionList > .option-list--option-highlighted { background: #45475a; color: #cdd6f4; }
    .tabs { height: 2; }
    .tabs Button { min-width: 1; height: 2; border: none; padding: 0; background: #313244; color: #bac2de; }
    .tabs Button.current { background: #89b4fa; color: #11111b; text-style: bold; }
    #chats { scrollbar-size-vertical: 1; scrollbar-background: #181825; scrollbar-color: #585b70; }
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
        self.category = 0
        self.queries = [''] * len(self.FILTERS)
        self.positions = [0] * len(self.FILTERS)

    def compose(self) -> ComposeResult:
        yield Static(id='count')
        for start in (0, 3):
            with Horizontal(classes='tabs'):
                for i in range(start, start+3):
                    yield Button(self.FILTERS[i], id=f'tab{i}', classes='current' if i==0 else '')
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

    def switch_tab(self, index):
        if self.review: return
        self.queries[self.category] = self.search.value
        self.positions[self.category] = self.chats.highlighted or 0
        self.category = index % len(self.FILTERS)
        for i in range(len(self.FILTERS)):
            self.query_one(f'#tab{i}',Button).set_class(i == self.category,'current')
        with self.search.prevent(Input.Changed):
            self.search.value = self.queries[self.category]
        self.refresh_list(self.positions[self.category])
        self.chats.focus()

    def refresh_list(self, position=0):
        q = self.search.value.strip().casefold()
        delta = self.old ^ self.chosen
        def matches(k):
            if self.review: return k in delta
            if self.category == 5 and k not in self.chosen: return False
            kinds = self.TYPES[self.category]
            if kinds and self.rows[k].partition(' · ')[0] not in kinds: return False
            return q in self.rows[k].casefold() or q in str(k)
        self.visible_ids = [k for k in self.order if matches(k)]
        for bar in self.query('.tabs'): bar.display = not self.review
        self.chats.clear_options()
        self.chats.add_options([Option(self.label(k),id=str(k)) for k in self.visible_ids])
        if self.visible_ids: self.chats.highlighted = min(position, len(self.visible_ids)-1)
        self.search.display = not self.review
        self.query_one('#back',Button).label = 'Назад' if self.review else 'Отмена'
        self.query_one('#ok',Button).label = 'Сохранить' if self.review else 'Далее'
        hint = 'Проверь изменения · Esc назад' if self.review else f'{len(self.visible_ids)} · ← → вкладки · Пробел ✓'
        self.query_one('#hint',Static).update(hint if self.visible_ids else 'Ничего не найдено')
        self.counts()

    def on_input_changed(self):
        if not self.review: self.refresh_list()

    def on_option_list_option_selected(self,event):
        if self.review: return
        k = int(event.option.id)
        self.chosen.symmetric_difference_update({k})
        if self.category == 5:
            self.refresh_list(self.chats.highlighted or 0)
            return
        self.chats.replace_option_prompt(str(k),self.label(k))
        self.counts()

    def on_key(self,event):
        if not self.review and self.focused is self.chats and event.key in ('left','right'):
            event.stop(); event.prevent_default()
            return self.switch_tab(self.category + (1 if event.key=='right' else -1))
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
        if isinstance(self.focused, Button) and self.focused.id.startswith('tab'):
            return self.switch_tab(int(self.focused.id[3:]))
        if self.focused is self.search: return self.chats.focus()
        if self.focused is self.query_one('#back'): return self.action_cancel()
        self.advance()

    def advance(self):
        if self.chosen == self.old: return
        if self.review: return self.exit(set(self.chosen))
        self.review=True; self.refresh_list(); self.chats.focus()

    def on_button_pressed(self,event):
        if event.button.id.startswith('tab'):
            return self.switch_tab(int(event.button.id[3:]))
        if event.button.id=='back': self.action_cancel()
        else: self.advance()
