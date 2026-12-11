"""``python -m ag_core``: the administration CLI without a console-script launcher (the desktop app's bundled
Python is relocatable; pip's launchers are not)."""

from .cli import app

app(prog_name="academicguard")
