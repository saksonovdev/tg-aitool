"""Local allowlist editor; no Telegram or filesystem access."""
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option


class ChatList(OptionList):
    def on_resize(self):
        self.call_later(self.scroll_to_highlight)

    def option_visible(self, index):
        # Scrolling with a finger or wheel can leave the highlight off screen.
        # Use the same rendered option metadata as a tap.
        area = self.scrollable_content_region.intersection(self.screen.region)
        return bool(area) and any(
            self.screen.get_style_at(area.x, y).meta.get('option') == index
            for y in range(area.y, area.bottom)
        )

    async def _on_click(self, event):
        event.prevent_default()
        index = event.style.meta.get('option')
        if index is not None:
            self.highlighted = index
            point = event.get_content_offset(self)
            self.app.pick(index, bool(point and 4 <= point.x < 7))


class Picker(App):
    ICONS = {'Канал': ('\uf0a1','#89b4fa'), 'Группа': ('\uf0c0','#cba6f7'),
             'Личный': ('\uf007','#a6e3a1'), 'Бот': ('\uf121','#fab387'),
             'Избранное': ('\uf005','#f9e2af')}

    FILTERS = ('Все', 'Каналы', 'Группы', 'Личные', 'Боты', 'Выбрано')
    TYPES = ((), ('Канал',), ('Группа',), ('Личный','Избранное'), ('Бот',), ())
    AUTO_FOCUS = "#chats"
    MIN_WIDTH, MIN_HEIGHT = 28, 14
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
    .tabs Button, .tabs Button:hover, .tabs Button:focus, .tabs Button.-active {
        background-tint: transparent; tint: transparent; text-style: none;
    }
    .tabs Button:focus { text-style: underline; }
    .tabs Button.current:focus { text-style: bold underline; }
    #chats { scrollbar-size-vertical: 1; scrollbar-background: #181825; scrollbar-color: #585b70; }
    #chats.-editing { text-wrap: nowrap; text-overflow: ellipsis; }
    #tools { height: 2; }
    #tools Button { height: 2; border: none; padding: 0; min-width: 7; background: #45475a; }
    #reset { color: #f38ba8; }
    #folder { width: 2fr; }
    #tools #sort { min-width: 10; }
    #hint { height: auto; color: #bac2de; }
    Horizontal { height: 3; }
    Button { width: 1fr; min-width: 8; }
    #ok { background: #a6e3a1; color: #11111b; }
    Screen.-compact .tabs, Screen.-compact .tabs Button,
    Screen.-compact #tools, Screen.-compact #tools Button { height: 1; }
    Screen.-compact Input { height: 1; border-top: none; border-bottom: none; }
    Screen.-compact #actions, Screen.-compact #actions Button { height: 2; border: none; }
    #size-warning { display: none; height: 1fr; content-align: center middle; }
    Screen.-too-small #editor { display: none; }
    Screen.-too-small #size-warning { display: block; }
    '''
    BINDINGS = [Binding('escape','cancel',priority=True),
                Binding('enter','enter_key',priority=True),
                Binding('slash','search')]

    def __init__(self, rows, old, writes=(), folders=(), dates=None):
        super().__init__()
        self.rows = rows
        self.kind_order = 0
        self.dates = dates or {}
        self.order = sorted(rows,key=lambda k:-self.dates.get(k,0))
        self.writes = set(writes)
        self.before = set(writes)
        self.folders = [('Все папки',None), *folders]
        self.folder = 0
        self.mode = ''
        self.old = set(old)
        self.chosen = set(old)
        self.review = False
        self.visible_ids = []
        self.category = 0
        self.queries = [''] * len(self.FILTERS)
        self.positions = [0] * len(self.FILTERS)

    def compose(self) -> ComposeResult:
        yield Static(f'Нужно {self.MIN_WIDTH}×{self.MIN_HEIGHT}\nУвеличь окно\nEsc — назад', id='size-warning')
        with Vertical(id='editor'):
            yield from self.controls()

    def controls(self) -> ComposeResult:
        yield Static(id='count')
        for start in (0, 3):
            with Horizontal(classes='tabs'):
                for i in range(start, start+3):
                    yield Button(self.FILTERS[i], id=f'tab{i}', classes='current' if i==0 else '')
        yield Input(placeholder='Поиск по имени или ID',id='search')
        with Horizontal(id='tools'):
            yield Button('Все папки',id='folder')
            yield Button('Недавние',id='sort')
            yield Button('Сброс',id='reset')
        yield ChatList(id='chats')
        yield Static(id='hint')
        with Horizontal(id='actions'):
            yield Button('Отмена',id='back')
            yield Button('Далее',id='ok')

    def on_mount(self):
        for button in self.query('.tabs Button'):
            button.active_effect_duration = 0
        self.chats = self.query_one(OptionList)
        self.search = self.query_one(Input)
        self.refresh_list()
        self.chats.focus()

    def on_resize(self, event):
        self.screen.set_class(event.size.height < 21, '-compact')
        small = not self.has_room(event.size)
        if small == self.screen.has_class('-too-small'):
            return
        self.screen.set_class(small, '-too-small')
        if small:
            self.resume_search = isinstance(self.focused, Input)
        else:
            # Hiding the editor clears focus. Keep typing in the same query
            # without selecting all text or interpreting r/w as permissions.
            target = self.search if self.resume_search else self.chats
            self.call_after_refresh(self.screen.set_focus, target, from_app_focus=True)

    def label(self, k):
        text = Text()
        for col, selected, original, color in [('R',self.chosen,self.old,'#a6e3a1'),('W',self.writes,self.before,'#fab387')]:
            on = k in selected
            if self.review:
                if on != (k in original):
                    text.append(('+' if on else '−')+col+' ',style=color if on else '#f38ba8')
            else:
                text.append('['+(col if on else ' ')+'] ',style='bold '+color if on else '#9399b2')
        kind,sep,name=self.rows[k].partition(' · ')
        icon,color=self.ICONS.get(kind,('?','#cdd6f4'))
        text.append(icon+' ',style=color)
        text.append((name if sep else kind).strip() or f'ID {k}',style=color)
        if self.review: text.append(f' ({k})',style='#bac2de')
        return text

    def changed(self):
        return (self.chosen ^ self.old) | (self.writes ^ self.before)

    def counts(self):
        changes = len(self.changed())
        self.query_one('#count',Static).update(f'R {len(self.chosen)} · W {len(self.writes)} · Изменено: {changes}')
        self.query_one('#ok',Button).disabled = not changes

    def toolbar(self, action):
        if self.review or self.mode: return
        if action=='sort':
            self.kind_order = (self.kind_order+1)%2
            self.query_one('#sort',Button).label = 'А–Я' if self.kind_order else 'Недавние'
            self.order = sorted(self.rows,key=lambda k:self.rows[k].split(' · ',1)[-1].casefold()) if self.kind_order else sorted(self.rows,key=lambda k:-self.dates.get(k,0))
            self.refresh_list()
        else:
            self.mode=action
            self.refresh_list()
        self.chats.focus()

    def switch_tab(self, index):
        if self.review or self.mode: return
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
        delta = self.changed()
        # Textual converts Rich Text to Content; wrapping is a widget style.
        self.chats.set_class(not self.review and not self.mode, '-editing')
        for bar in self.query('.tabs, #tools'): bar.display = not (self.review or self.mode)
        if self.mode:
            self.search.display=False
            self.chats.clear_options()
            labels = [f'{title} ({len(ids & self.rows.keys()) if ids is not None else len(self.rows)})' for title,ids in self.folders] if self.mode=='folder' else ['Отмена','Снять R и W во ВСЕХ чатах']
            self.chats.add_options([Option(Text(label)) for label in labels]); self.chats.highlighted=0
            self.query_one('#hint',Static).update('Выбери папку' if self.mode=='folder' else 'Сброс всех прав? Затем проверь изменения.')
            self.query_one('#back',Button).label='Назад';self.query_one('#ok',Button).label='Выбрать';self.query_one('#ok',Button).disabled=False
            return
        members=self.folders[self.folder][1]
        self.query_one('#folder',Button).label=Text(self.folders[self.folder][0][:16])
        def matches(k):
            if self.review: return k in delta
            if members is not None and k not in members: return False
            if self.category == 5 and k not in self.chosen and k not in self.writes: return False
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
        hint = 'Проверь изменения · Esc назад' if self.review else f'1-й R: читать · 2-й W: без отправки · {len(self.visible_ids)}'
        self.query_one('#hint',Static).update(hint if self.visible_ids else 'Ничего не найдено')
        self.counts()

    def on_input_changed(self):
        if not self.review: self.refresh_list()

    def on_option_list_option_selected(self,event):
        self.pick(event.option_index)

    def has_room(self, size):
        return size.width >= self.MIN_WIDTH and size.height >= self.MIN_HEIGHT

    def pick(self,index,write=False):
        if self.review or index is None or not self.has_room(self.size): return
        if not self.chats.option_visible(index):
            self.chats.scroll_to_highlight()
            return
        if self.mode:
            if self.mode=='folder': self.folder=index
            elif index==1: self.chosen.clear(); self.writes.clear()
            self.mode='';self.refresh_list();self.chats.focus();return
        if index>=len(self.visible_ids): return
        k=self.visible_ids[index]
        (self.writes if write else self.chosen).symmetric_difference_update({k})
        if self.category == 5 and k not in self.chosen and k not in self.writes:
            self.refresh_list(self.chats.highlighted or 0)
            return
        self.chats.replace_option_prompt(str(k),self.label(k))
        self.counts()

    def on_key(self,event):
        if not self.review and not self.mode and self.focused is self.chats and event.key in ('w','r'):
            event.stop();event.prevent_default();return self.pick(self.chats.highlighted,event.key=='w')
        if not self.mode and not self.review and self.focused is self.chats and event.key in ('left','right'):
            event.stop(); event.prevent_default()
            return self.switch_tab(self.category + (1 if event.key=='right' else -1))
        if self.focused is self.chats and event.key=='space':
            event.stop(); event.prevent_default(); self.pick(self.chats.highlighted)
        elif self.focused is self.search and event.key=='down':
            event.stop(); event.prevent_default(); self.chats.focus()

    def action_search(self):
        if not self.review and not self.mode: self.search.focus()

    def action_cancel(self):
        if self.mode:
            self.mode=''; self.refresh_list(); self.chats.focus();return
        if not self.review: return self.exit(None)
        self.review=False; self.refresh_list(); self.chats.focus()

    def action_enter_key(self):
        if not self.has_room(self.size): return
        if isinstance(self.focused,Button) and self.focused.id in ('folder','sort','reset'): return self.toolbar(self.focused.id)
        if isinstance(self.focused, Button) and self.focused.id.startswith('tab'):
            return self.switch_tab(int(self.focused.id[3:]))
        if self.focused is self.search: return self.chats.focus()
        if self.focused is self.query_one('#back'): return self.action_cancel()
        self.advance()

    def advance(self):
        if not self.has_room(self.size) or not self.chats.scrollable_content_region.intersection(self.screen.region):
            return
        if self.mode: return self.pick(self.chats.highlighted)
        if not self.changed(): return
        if self.review: return self.exit((set(self.chosen),set(self.writes)))
        self.review=True; self.refresh_list(); self.chats.focus()

    def on_button_pressed(self,event):
        if event.button.id in ('folder','sort','reset'): return self.toolbar(event.button.id)
        if event.button.id.startswith('tab'):
            return self.switch_tab(int(event.button.id[3:]))
        if event.button.id=='back': self.action_cancel()
        else: self.advance()
