# Taste-skill as design spec for a CustomTkinter app

Status: accepted

The web-only [`taste-skill`](https://github.com/Leonxlnx/taste-skill) is used as a design spec rather than as a runtime dependency: run its `software` dealers, build an HTML mock of both tabs, pass its `gate.mjs`, then port the dealt tokens into `gui.py` with local bundled TTFs and verify the real window by screenshot. We chose this because the skill's Chrome checker cannot validate a Tkinter window, but its rules (one system, equal edges, one primary action, real type, quiet micro-interactions) still improve the UI. The cost is an extra dev-only HTML artifact and a manual visual check of the actual app; Node/Chrome never ship in `YTTranscript/`.
