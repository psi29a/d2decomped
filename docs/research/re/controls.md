# Key bindings and Configure Controls — game.exe 1.14d

The key config (`.\UI\CmdTbl.cpp`, 0x469000..0x46ad00) and its screen,
Configure Controls (UI 0xb, 0x4a43e0..0x4a6800), which the game menu's
Options → CfgOptions (`0x47f400`) opens. d2d: `apps/d2d/input/keyconfig.hpp`
(the table, its rules, the files), `apps/d2d/controls.{hpp,cpp}` (the
screen), wired in `session/`. d2d's two extra rows for the left and right
buttons' functions are deviations.md improvement 15 (`click_keys`). Checked against game.exe's own code:
`tools/emu/keys.py` against `tests/test_keyconfig --dump`. Every
assignment from the defaults (57 functions × 2 slots × keys 0..0x104)
and every key's name match.

## The table

114 entries of 10 bytes at `0x7a6f90`: `{i32 function, u16 key, i32 slot}`,
two per function. Slot 1 is the screen's first key column, slot 0 the
second. Keys are Windows virtual keys. `0xffff` is none, and
0x100..0x104 are the mouse's third, fourth and fifth buttons, then wheel
up and wheel down. A copy at `0x7a6b18` is what Cancel goes back to
(`FUN_00469d20` saves it, `FUN_00469d50` restores it).

`FUN_00469aa0` (ECX function, EDX slot) scans the 114 records in order and
returns the key of the first record with both fields equal in the low word,
`0xffff` when none; a record just past the 114th is not read. Run in
game.exe by `tools/emu/ui_client_helpers.py` (2,743 cases, no callee, no d2d
comparison).

The functions (0..0x38) have handlers in a 12-byte table at `0x712698`:
`{press, release, flag}`. Run (0x22), Stand Still (0x24) and Show Items
(0x25) have a release handler and are held; Screen Shot (0x2a) has only
a release handler. 0x38 is Esc (the game menu). It isn't on the screen
and can't be assigned. `keyconfig.hpp`'s `Action` names them all.

The defaults are the static table at `0x712220` (`keys::defaults()`,
byte for byte). `FUN_004698d0(1)` tries `DATA\LOCAL\CMD\<lang>\default.key`
from the MPQs first through two gates, each on its own dead end (neither
falls to the other): it must read back exactly 0x47a bytes (1.14d's copy
is only 0x466, read with `mpq-cat`, so this gate alone already refuses
it without reaching the header), and whatever it does read must start
`WS`, version 0x25, size 0x47a (the real file's own header gives version
0x24 and size 0x466 instead, so even a copy padded out to 0x47a bytes
would fail here too). Only past both does it copy the remaining 0x474
bytes over the table. Short of 0x47a bytes, or no MPQ copy at all, it instead tries
`<save dir>\default.key` (same two gates). Run for real —
`tools/emu/controls_default_key.py`, which uses the reference install's
own MPQ copy as one of its cases — confirms both gates refuse that file,
and that a correct one of either kind replaces the table.

## Installing the callback slots (`FUN_004694a0`)

After the table changes, the eight control callback slots are reset and
reinstalled from it: `DAT_007a6b10`/`DAT_007a740c` (key `0x100`),
`DAT_007a7414`/`DAT_007a6b14` (`0x101`), `DAT_007a7410`/`DAT_007a6f8c`
(`0x102`) take the press and release fields of the function's handler
triple, and `DAT_007a7404`/`DAT_007a7408` (`0x103`/`0x104`, the sign
callbacks of [sign-callback-dispatch.md](sign-callback-dispatch.md))
take the press field when the triple's release field is null — a set
release field resets that record's key to `0xffff` instead. Records with
a key of `0xdf` or less, a function index of `0x39` or more (signed) or
a key past `0x104` are left alone. The walk covers the 114 records at
`0x7a6f90` and makes no calls.

Oracle: `tools/emu/keyconfig_install_callbacks.py` (model of
`FUN_004694a0`). Each case writes a handler-region mirror around
`0x712698`, the 114-record key table (a no-zero pattern with the case's
records over it) and distinct decoys for the eight slots; the
observables are the eight slot values and the key table image after the
call. 17 fixed cases take the three pair keys, both sign keys with a
null and a set release field, the `0x39` bound, a negative index, the
114th record, an empty table, two records on one key and the out-of-range
keys; 15 planted model faults, caught at `--count 60` and `--count 1`.
Run `cd tools/emu && .venv/bin/python keyconfig_install_callbacks.py --exe
<game.exe> --mutation-check`: `ok: 60 cases for FUN_004694a0
keyconfig_install_callbacks` with 15 `caught` lines and `mutants ok`; the same
15 at `--count 1` (`ok: 17 cases`). Trace 2026-12-16.

## Files

- `<save dir>\<name>.key`: u16 0x25, then the table (0x476 bytes),
  written by `FUN_00469780` on Accept.
- `<save dir>\default.key`: `WS`, u16 0x25, u16 0x47a, then the table.
  The same Accept writes it: the last accepted table becomes a new
  character's start.
- At a game's start (`FUN_0046aae0`) the character's file is read. It
  must be 0x476 bytes and version 0x25. Every function 0..0x38 must be
  in it, and no key may sit on two entries. Otherwise default.key from
  the save dir is used, else the static table, and the result is
  written as `<name>.key`.

## Assigning (FUN_00469c20)

`(function, slot, key, &message)`:

1. Function 0x38 or more: refused.
2. The key isn't assignable (`FUN_00469ae0`): message 0xf8b ("Cannot
   assign to this key"). Not assignable: the left and right mouse
   buttons, Escape, the arrows, the Windows keys, Num Lock, and the other
   codes listed there. Letters, digits, F-keys, the numpad and
   punctuation are assignable.
3. The wheel on a function with a release handler: 0xf8a ("Cannot
   assign to mouse wheel", `FUN_00469420`).
4. Print Screen on anything but Screen Shot: 0xf8b.
5. The key leaves the first entry that had it, then goes to
   (function, slot). That entry is always there, so the call returns 1.

Delete clears (function, slot) (`FUN_00469d70`).

## Key names (FUN_00469de0)

A string id per key, or the key's own character for letters and digits.
Unassigned is 0xeb2 ("None"). The rest run 0xeb3..0xf14: Mouse 1..5,
the wheel, Enter, Shift, F1..F24, Num Pad 0..9 and the punctuation
(`keys::name_id`). The skill picker's hotkey labels use these names
too (`FUN_00495410`, `FUN_00495dc0`).

A label names slot 1's key (`FUN_0046a530(f, 1)`). The skill picker's
(`FUN_004a8df0`) is drawn only when slot 1 has a key; the belt's
(`FUN_00499040`) when either slot has one, so a key in slot 0 alone
reads "None" (bugs.md #48; `keys::label_key`).

`FUN_0046a530` (ECX function, EDX slot) repeats `FUN_00469aa0`'s scan inline,
then switches on key - 8 (jump table `0x46a6bc`, byte table `0x46a73c`).
32 keys tail-jump to the string getter `FUN_00524a30` with ECX a string
id: 8 0xf2c, 0x10 0xf2f, 0x11 0xf30, 0x1b 0xf1e, 0x21 0xf34, 0x22 0xf35,
0x2c..0x2e 0xf37..0xf39, 0x60..0x6b 0xf3b..0xf46, 0x6c 0xf48, 0x6d 0xf47
(the pair is crossed), 0x6f 0xf49, 0x90 0xf2b, 0x91 0xf4a, 0x100..0x104
0xf15..0xf19. Every other key, and no binding, tail-jumps to `FUN_00469de0`
with ECX and EDX unchanged. `ui_client_helpers.py` runs it on keys 0..0x200
and the 16-bit extremes (520 cases) with `FUN_00524a30` and `FUN_00469de0`
hooked to log their registers; `FUN_00469de0` itself is not run there.

## The screen

The panel sits at `((W-0x26c)/2, (H-0x1a4)/2)`, (90, 90) at 800×600. It
is drawn in font 0xd (FontInGameChat):

- A dark box, 0x26c × 0x171 (`FUN_0046efd0`, mode 1). A `boxpieces`
  frame (`FUN_00452e50`) runs round `{90, 93, 707, 458}` and round the
  buttons' strip `{90, 413, 707, 458}`.
- The headers "Function", "Key/Button One" and "Key/Button Two" (0xf51..0xf53)
  sit at x 108, 298 and 488, baseline 120, in gold (4). Each column is
  `(W - 180 - 0x31) / 3` = 190 wide.
- 15 rows, 18 apart, baselines from 142. The row lists are at
  `0x724268` (classic: 0x33 rows) and `0x724468` (expansion: 0x3e
  rows), `{function, name string, pad}`; 0x39 marks a gap. The
  selected row has a dark bar (x 108, 570 × 18). A name is white, or
  blue while it's being edited. The keys sit at x 300 (slot 1) and
  500 (slot 0). Their colour (`FUN_004a4fa0`): blue on the selected
  row's chosen column (or both while editing), red when the function
  has no key at all, gold when the key is set, grey when it's empty.
  While editing, the edited key blinks: it is hidden when
  `frame & 0xf <= 4`.
- The scroll bar is `textslid`. The trough is frame 0xd ×21 at x 679,
  bottoms from 149. The thumb is frame 0xe, 6 cels classic or 5
  expansion, at y `(0xf6 - 12n) * scroll / (rows - 15) + 0x2f + 90`.
  The arrows are frames 0xb / 9 (pressed) at bottom 137 and 0xa / 8
  at bottom 395.
- Three buttons (`0x7246d8`, 26 bytes each: string, handler, colour,
  box): Cancel (0xf86, red), Default (0xf84, blue) and Accept
  (0xf85, green). Each centres in a third of the panel's width, with
  its text plus 10 either side, y 419..457 and baseline 441. A button
  is gold until the mouse is over it, then its own colour.
- A refusal shows for 2 s, red, centred, at baseline 489.

Input while not editing: Up / Down move the selection past the gaps,
Left picks slot 1 and Right slot 0, Delete clears, Enter edits, and Esc
is Cancel. Enter, Delete and Esc only act on a fresh press: after an
edit ends with Enter, Delete, Backspace or Space, the next press only
re-arms them (`0x724728`). The wheel scrolls. With the mouse, a press
in the list selects the row and column (x < 488 is slot 1). Releasing
on the same row and column edits it. Dragging past the list's edges
moves the selection. The arrows scroll 1 row and the trough scrolls 14,
every 50 ms while held. The thumb follows the drag.

While editing: the next key goes in, and Esc stops without a change.
The mouse's third, fourth and fifth buttons and the wheel go in too.
A left click ends the edit (`0x4a6000`).

The buttons' handlers:

- Cancel (`0x4a5040`): restores the copy, closes UI 0xb and goes back
  to the menu (`FUN_0047e090(0, 1)`).
- Default (`0x4a5010`): `FUN_00469a60`, the defaults.
- Accept (`0x4a5020`): `FUN_00469d40`, which saves both files and
  rebuilds the mouse bindings (`FUN_004694a0`); then UI 0xb closes and
  the game goes on (`FUN_0047e200(1)`).

A local game pauses while UI 0xb is up (menu.md).

## d2d's ceilings

- Every function acts:
  - the screens: Party (party.md), Hireling (hireling.md), Help
    (help.md), the Message Log (a flag 1.14d never draws) and the Skill
    Speed Bar (the right hand's skill picker, `0x7c07fc` = 0);
  - the automap's options (automap.md "Options"); Center Automap does
    nothing, since d2d's mini map box never moves;
  - Run (`0x469000` / release `0x4691c0`): runs while held, back to a
    walk on release unless the toggle runs (C→S 0x53 / 0x54).
  - Toggle Run (`0x469060`): flips the run toggle (`0x7a0660`,
    `FUN_0044be80` / `FUN_0044be90`); Run's held key sets its own flag
    (`0x7a065c`). A game's end writes the toggle to the registry's
    "Always Run" (`FUN_0047e750`, from `FUN_00453de0`) and the next
    game's start reads it back, 0 when there's none (`FUN_0047e720`, from
    `FUN_00453d90`). d2d keeps it in d2d.cfg's `always_run`.
  - Stand Still (`0x469080`): a flag (`0x7a0664`). While it's held, a
    click on the ground uses the left skill there and doesn't step.
  - Clear Screen (`FUN_0044c6b0`): every closable panel and the automap
    shut.
  - Clear Messages (`FUN_004a01e0`): every chat line's time runs out.
  - Previous / Next Skill (`FUN_004aa740`, ∓1): from the hotkey last used
    (`0x7c0708`), round the 16 slots to the next right-hand skill that can
    be used.
  - Screen Shot (release `0x4fa7a0`): at most once a second,
    `Screenshot%03d.jpg`. d2d writes PNG to its screenshots folder.
  - Show Portraits (`0x493840`): toggles the party portraits.
  - Say 1..7 and Retreat (`0x468f80..0x468ff0`): C→S 0x3f with phrase
    0x19..0x20. The server's handler (`0x54c070` → `FUN_00553380`) sets
    it on the player (+0x6e) and sends it to everyone as S→C 0x2c. Each
    client plays the class's voice (`FUN_004cb9c0`): the class sound
    table at `0x72a008`, +0x20 (amazon_chat_a_1, 2937), `- 0x32 +
    phrase * 2`, one of its group's two takes. English shows no text
    (`FUN_004a0200` only does for languages 6, 7 and 9; language.md
    "Voice subtitles").
- Default is the static table. game.exe's is whatever `0x712220`
  holds, which the save dir's default.key overwrites when a character's
  own file was refused (`FUN_004698d0(1)`).
- Unverified: the skill picker shows a hotkey's first key, else its
  second. Which one game.exe shows isn't traced.
- d2d plays the Say voice itself and sends 0x3f to a host. game.exe's
  own player hears it back from the server. The 75-tick repeat guard on
  the voice isn't kept.
- Screen Shot fires on the key's press, not its release.
- Auto-repeat: game.exe skips a held key's repeats (lParam bit 30).
  d2d gets no repeats on the screen's keys anyway.
