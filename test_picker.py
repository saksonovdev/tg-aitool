import asyncio
from picker import Picker

async def test_picker():
    app=Picker({1:'A',2:'B'}, {1})
    async with app.run_test(size=(36,22)) as pilot:
        await pilot.press('space'); await pilot.pause(); assert app.chosen==set()
        await pilot.click('#chats',offset=(4,2)); await pilot.pause(); assert app.chosen=={2}
        await pilot.press('/','a');await pilot.pause();assert app.visible_ids==[1] and app.chosen=={2}
        await pilot.click('#ok'); await pilot.pause(); assert app.review and len(app.visible_ids)==2
        await pilot.press('escape');assert not app.review
        await pilot.press('enter','enter')
    assert app.return_value=={2}
    cancel=Picker({1:'A'},set())
    async with cancel.run_test(size=(32,18)) as pilot:
        await pilot.press('space','escape')
    assert cancel.return_value is None

if __name__=='__main__': asyncio.run(test_picker())
