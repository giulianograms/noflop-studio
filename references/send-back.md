# Send it back and compare it with our model

The video is finished when NoFlop has seen it. The storyboard was a plan. Only the finished video shows if the plan worked.

1. Load the plan again with `get_production_plan`. If the storyboard changed since you started, stop and ask which version counts.
2. Send the file without being reminded, if the person agreed to it for this project. With a terminal: `get_upload_address`, the one command it gives you, then `confirm_upload`. In a chat: attach the file and use `upload_video` or `upload_from_claude`. Nothing works? Give them the upload page from the plan.
3. The answer says what to do next. If it names a price in credits, say it and wait for a yes. Never pay twice for the same file.
4. `get_fixes` says if the video is ready, and what to fix first with the time in the video. Tell the person in plain words, the most important thing first.
5. Fix it. Change only what the fix is about, render only the shots it touches, then captions, sound and `check.py` again.
6. Save it under a new name and send it again. Repeat until it says the video is ready or the person is happy.

Nobody can promise views, so don't. Say what got better and what is still open.

When it is ready, give the person the path of the file and the link to their project. They publish it themselves.
