"""Writes the speak instruction into the user's global CLAUDE.md.

Everything lives between two markers so that re-running the installer replaces
only our block and never touches the rest of the user's rules.
"""

import pathlib
import re
import time

BEGIN = "<!-- speak:begin -->"
END = "<!-- speak:end -->"

BLOCK = '''# speak
- **speak** - local Kokoro TTS, no network. `speak "text"` or `echo text | speak`.
  Flags: `-v` voice (default `af_heart`), `-s` speed, `-o out.wav` to write a file
  instead of playing. Takes ~6s to start talking. Pauses whatever else is playing
  for the duration and resumes it after; `SPEAK_NO_DUCK=1` leaves other audio alone.

At the end of every response, call `speak` once with a one-sentence spoken summary
of that response:

    speak "Fixed the price parser and added a test for the empty list case."

- One plain sentence, under about 25 words. It is read aloud, so no paths, code,
  flags, or symbols that do not survive being spoken.
- Make it the last tool call of the turn, after the work is done. Never speak the
  whole response.
- When the response ends in a question for the user, summarise the question instead
  so they know input is needed.
- Skip it if the user asks for quiet.'''

# A "# speak" heading, up to the next top-level heading or end of text. This is how
# a hand-written section from before the installer existed gets adopted rather than
# duplicated.
_LEGACY = re.compile(r"^# speak\b.*?(?=^# |\Z)", re.MULTILINE | re.DOTALL)


def render():
    """The block as it should appear in the file, markers included."""
    return "%s\n%s\n%s" % (BEGIN, BLOCK, END)


def apply(text):
    """Return `text` with our block inserted, replaced, or adopted. Pure."""
    block = render()

    start = text.find(BEGIN)
    end = text.find(END)
    if start != -1 and end != -1 and end > start:
        return text[:start] + block + text[end + len(END):]

    match = _LEGACY.search(text)
    if match:
        return text[:match.start()] + block + "\n" + text[match.end():]

    if not text.strip():
        return block + "\n"
    return text.rstrip("\n") + "\n\n" + block + "\n"


def _action(text):
    if not text.strip():
        return "created"
    if BEGIN in text:
        return "updated"
    if _LEGACY.search(text):
        return "adopted"
    return "appended"


def install(path):
    """Write the block into `path`, backing the file up first. Returns the action."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    text = path.read_text(encoding="utf-8") if path.exists() else ""
    action = "created" if not path.exists() else _action(text)

    if path.exists():
        backup = path.with_name("%s.speak-backup-%d" % (path.name, time.time()))
        backup.write_text(text, encoding="utf-8")

    path.write_text(apply(text), encoding="utf-8")
    return action
