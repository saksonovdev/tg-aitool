import asyncio
from picker import Picker

async def test_picker():
    app=Picker({1:'A',2:'B'}, {1})
    async with app.run_test(size=(36,22)) as pilot:
        await pilot.press('space'); await pilot.pause(); assert app.chosen==set()
        await pilot.click('#chats',offset=(2,2)); await pilot.pause(); assert app.chosen=={2}
        await pilot.press('/','a');await pilot.pause();assert app.visible_ids==[1] and app.chosen=={2}
        await pilot.click('#ok'); await pilot.pause(); assert app.review and len(app.visible_ids)==2
        await pilot.press('escape')
        assert not app.review and app.chosen=={2}
        await pilot.press('enter','enter')
    assert app.return_value==({2},set())
    cancel=Picker({1:'A'},set())
    async with cancel.run_test(size=(32,18)) as pilot:
        await pilot.press('space','escape')
        assert not cancel.is_running
    assert cancel.return_value is None

    back=Picker({1:'A'},set())
    async with back.run_test(size=(32,18)) as pilot:
        await pilot.press('r','w','enter')
        assert back.review
        await pilot.press('escape')
        assert back.is_running and not back.review
        assert back.chosen=={1} and back.writes=={1}
        await pilot.press('escape')
        assert not back.is_running
    assert back.return_value is None

    tabs=Picker({1:'Канал · A',2:'Группа · B',3:'Личный · C',4:'Бот · D',5:'Избранное · E'},set())
    async with tabs.run_test(size=(48,29)) as pilot:
        await pilot.click('#tab1'); assert tabs.visible_ids==[1]
        await pilot.press('space','/','a','enter','right'); assert tabs.visible_ids==[2]
        await pilot.press('space','right'); assert tabs.visible_ids==[3,5]
        await pilot.press('right'); assert tabs.visible_ids==[4]
        await pilot.click('#tab5'); assert tabs.visible_ids==[1,2]
        await pilot.press('space'); assert tabs.visible_ids==[2]
        await pilot.click('#tab1'); assert tabs.search.value=='a' and tabs.visible_ids==[1]
        await pilot.press('enter'); assert tabs.review and tabs.visible_ids==[2]
        await pilot.press('enter')
    assert tabs.return_value==({2},set())

    app=Picker({1:'Канал · Б',2:'Группа · А'},set(),(),[('Работа',{2})],{1:6,2:1})
    async with app.run_test(size=(48,29)) as p:
        await p.click('#chats',offset=(6,1)); await p.pause()
        assert app.writes=={1} and not app.chosen,(app.writes,app.chosen)
        await p.click('#sort'); assert app.visible_ids==[2,1]
        await p.click('#folder'); await p.press('down','enter'); assert app.visible_ids==[2]
        await p.press('space'); assert app.chosen=={2}
        await p.click('#reset'); await p.press('escape'); assert app.writes=={1}
        await p.pause(.4); await p.click('#reset'); await p.press('down','enter'); assert not app.writes and not app.chosen
        await p.press('w','enter','enter')
    assert app.return_value==(set(),{2})

if __name__=='__main__': asyncio.run(test_picker())
