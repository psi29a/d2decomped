# Language and font folders — game.exe 1.14d

How game.exe picks the folder of its localized files (string tables, UI
art, videos, key defaults) and its font folder. `tools/emu/language.py`
runs the four functions below on each id (and each `use` byte) and checks them; d2d's copy is
`components/game/gamedata/language.hpp` (tests/test_language.cpp).

## The language id (`FUN_00525150`)

Read once (`DAT_008829f0`): the first byte of `data\local\use`, through
`FUN_00517079` (StrTable\strtable.cpp). 14 or more becomes 0. With no file,
the id stays `DAT_008829ec`, in BSS, so 0. The English 1.14d install's
`use` is the one byte 00.

## The folder code (`FUN_00525260`)

Table `0x7303dc`: 13 rows of 0x18 bytes, the id at +0x10 (the scan stops at
`0x730524`). Mode 0 copies +0 (the folder code), 1 copies +4, 2 copies +8,
3 the 4 bytes at +0xc.

| id | +0 (mode 0) | +4 | +8 |
|---|---|---|---|
| 0 | ENG | ENG | USA |
| 1 | ESP | ESP | ESP |
| 2 | DEU | DEU | DEU |
| 3 | FRA | FRA | FRA |
| 4 | POR | POR | BRA |
| 5 | ITA | ITA | ITA |
| 6 | JPN | ENG | JPN |
| 7 | KOR | ENG | HAN |
| 8 | SIN | ENG | SIN |
| 9 | CHI | ENG | CHI |
| 10 | POL | POL | POL |
| 11 | RUS | RUS | RUS |
| 12 | ENG | ENG | HAN |

Id 13 passes `FUN_00525150` but has no row: the scan leaves the index at
13, past the table, and the copy reads a code pointer of 0x4d and faults
(bugs.md 141).

Mode 0 names `data\local\lng\<code>\string.tbl`, `patchstring.tbl` and
`expansionstring.tbl` (`FUN_005259c0`, no other folder tried),
`DATA\LOCAL\UI\<code>\` (`youdiedhardcore`, `youdiedinst`, the level
entry art `ACT<n>` / `EXPANSION`, `Credits.txt` / `ExpansionCredits.txt`
in `FUN_00430cd0`, the menu text images) and `DATA\LOCAL\CMD\<code>\default.key`.

## Videos (`FUN_0042fd10`, `d2d_endgame_archive_open`)

The two are copies: `DATA\LOCAL\video\<code>\<file>`; if Storm can't open
it, the same name in ENG, or in CHI when the id is 0. The startup D2 intro,
the Cinematics menu and the in-game cinematics (`FUN_00482ef0`) go through
them. `FUN_004334e0` (the startup LoD intro) has its own fallback: ENG with
`D2x_Intro%s.bik`, no underscore.

## The font folder (`FUN_00502c60`)

`DAT_00841d8c` (`DATA\LOCAL\Font\<folder>\<font>`, `FUN_005013a0`) and the
glyph finder `DAT_00841da0`:

| id | folder | finder |
|---|---|---|
| 0..5 | Latin | `LAB_00501650` |
| 6 | JPN | `FUN_00501690` |
| 7 | KOR | `FUN_00501690` |
| 8, 9 | CHI | `FUN_00501690` |
| 10 | LATIN2 | `FUN_00501690` |
| 11 | CYR | `FUN_00501690` |
| 12 | LATIN | `LAB_00501650`; FontInGameChat from KOR (`DAT_00841ec6`, `DAT_006dc9d8`) |
| 13 | Latin | `FUN_00501690` |

`LAB_00501650`: a code up to 0xff indexes the glyph records directly
(0xe bytes each); a higher code gets record 0. `FUN_00501690`: a binary
search of the records by their u16 code over the .tbl's count (+8), at
most 1001 steps; a miss gets record 31 (frontier-ring.md). With id 12,
`d2d_set_font` (`FUN_00502ef0`) gives font 0xd (FontInGameChat) the search
and the rest the index. `tools/emu/font_glyph_find.py` runs both finders
on typed-in fonts against d2d's (`Font::find`).

`FUN_00502c60` also sets three font numbers, tenths of a font's height
(.tbl byte 10): `DAT_0072e000` a line break's drop in `FUN_00501a80`,
`DAT_0072e004` a line of `FUN_005019c0`'s text height, `DAT_0072e008` the
hover box's baseline over its bottom in `FUN_00503000`
(`language_font_scales`; `tools/emu/language.py` checks them):

| id | e000 | e004 | e008 |
|---|---|---|---|
| 0..5 | 16 | 16 | 3 |
| 6 | 14 | 15 | 5 |
| 7 | 16 | 17 | 5 |
| 8, 9 | 14 | 14 | 2 |
| 10 | 13 | 13 | 3 |
| 11..13 | 16 | 17 | 3 |

`FUN_005259c0` picks a second folder for `data\local\font\<folder>\default.map`
(`FUN_00527790`, a "KAMAP" table: tbl-strings.md "Value decoding"): JPN, KOR, LATIN2 for POL,
CYR for RUS, else LATIN.

### The KAMAP loader

`FUN_00527790` takes the pool in ECX and path in EDX. It compares the
first five bytes with `KAMAP` and looks for `0x1a` in the first 40 bytes
from offset 6. The body starts after the marker and four skipped bytes.
It holds a little-endian u16 entry count, a u8 range count, inclusive
single-byte ranges as byte pairs, entries as u16 pairs, and one u16 code
per entry. Only the low bytes of the entry pairs are stored
(`0x527953`, `0x52795a`), while the codes keep both bytes.

The loader copies the version field through the marker into a temporary
buffer and tokenizes it on LF (`0x527818`–`0x52782b`). Its final copy to
`0x882af8` starts at the beginning of that buffer (`0x527a10`), so an
initial LF survives and the marker survives if no LF terminates the first
token. Bad magic and a missing marker leave the previous tables in place.

`FUN_005276e0` treats bytes below `0x20` and bytes within a range as
single-byte for the lead-byte check. The installed English Latin map
therefore marks `0x7f..0x9f` as lead bytes. `FUN_00527d50` counts those
as two bytes per character while a code table is loaded. With no code
table it uses the byte length and ignores the limit. Run
`uv run python unicode_kamap.py` from `tools/emu` to check the installed
Latin map, synthetic maps, all 256 lead-byte decisions, and the English
TBL entries against stock 1.14d.

## Voice subtitles (`FUN_004a0200`)

Called with the unit and the sound after a class line plays
(`FUN_004cb9c0`) and after `FUN_004cbde0`'s monster lines (0x1204..0x1211,
by the unit's class 0x10f). In ids 6, 7 and 9, for a sound in
0xb76..0x1230: a player (unit +0 == 0) looks the sound up among its
class's (+4) 0x4a (sound, string id) u16 pairs (`0x722f1c` points to one
table a class), a monster (+0 == 1) among the six at `0x723750`. A match
goes over the unit through `FUN_0049f410` with the language: `"\xff\xff%d"`
for a player, `"%d"` for a monster, which the overhead draw shows as that
string (chat.md). `tools/emu/voice_subtitle.py` runs it for each class
and each sound 0xb70..0x123f against d2d's copy of the tables
(`components/rules/sound/voice_subtitle.cpp`).

## d2d

- `GameData::language` is `FUN_00525150`'s id; the string tables, UI art,
  credits, fonts and videos use its folders.
- d2d's text is UTF-8 of game.exe's 16-bit units (`components/tbl/text_units.hpp`):
  the tables, the credits and typed text keep each unit, and a font
  measures, draws and wraps by unit (`FUN_00502970`'s break set past 0xff
  included), so a LATIN2, CYR, JPN, KOR or CHI font's records are found by
  their codes. A byte that starts no UTF-8 sequence reads as its own unit.
- A font takes the language's finder (`language_glyph_search`,
  `Font::search_glyphs`).
- The font numbers set the item labels' height, the shared hover box's
  height, pitch and baseline lift, and the skill tree tip's height.
- Each sound asked for on a unit (`Audio::heard`) goes through
  `rules::voice_subtitle`; a match shows over the hero, another player or
  a monster for `overhead_frames` of its text, replacing its message.
- Localized TBL loading uses the selected `default.map` to cap the decoded
  length. A missing or malformed map falls back to the byte bound.
  A valid archive key table supplies the install defaults. The shipped
  1.14d table fails the size and version checks (controls.md "The table").
  Character and save-folder bindings take precedence in the client.
- Chat is narrowed to code page 1252 to send and widened by the line's
  language byte on receipt ([chat-commands.md](chat-commands.md) "Chat").
  game.exe narrows with the system's code page (`CP_ACP`); d2d has 1252's
  table only.
- Language 9 uses the original shifts for the character creation name,
  Hardcore and Expansion Character labels, the TCP/IP heading, and the
  join prompt; the rest of [the table](frontend-menu-table.md#language-9-positions)
  is Battle.net's.
- Not ported: in languages 6..9 the character panel takes its art from
  `DATA\LOCAL\UI\InvChar` (`FUN_004967f0`), and in Japanese its values
  take the smaller font (`FUN_004a7d00`); read in the decompile only.
- The id goes in the join's 0x68 (+0x14, `0x477fab`) and each chat's 0x15
  (+2, `0x7bb5dc`, which `FUN_0047b090` sets from `FUN_00525150` as the
  game starts), and a player's overhead text in language 6, 7, 9 or 0xc
  is drawn by `FUN_0049e280`'s check against it.
