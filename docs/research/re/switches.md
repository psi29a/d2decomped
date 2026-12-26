# Command-line switches — game.exe 1.14d

The drop-in goal (`docs/PLAN.md`) is that a switch a player or a mod
already passes to 1.14d keeps that spelling and that meaning. This note
is the table those switches come from, and the pass that fills them in.

Address range: the table is `0x00705040`–`0x00706518` (exclusive) in
`.rdata`. The ini load and the command-line pass sit at `0x00405450`–
`0x004064c0`.

## Table layout

58 entries. Stride `0x5c` (92 bytes). The loader walks `0x14d8` bytes,
which lands on `0x00706518`. Each entry is three inline names, then a
kind, a struct offset, and an integer default. The names are characters
in the entry, not pointers.

| off  | size    | field |
|------|---------|-------|
| 0x00 | 27 bytes | ini section |
| 0x1b | 27 bytes | ini key |
| 0x36 | 27 bytes | token, without the leading `-` |
| 0x51 | 1 byte  | kind: 0 bool, 1 int, 2 string |
| 0x52 | 2 bytes | zero in every entry |
| 0x54 | 4 bytes | offset into the config struct |
| 0x58 | 4 bytes | default for the ini integer read |

The config struct is `0x3cd` bytes (973). It is zeroed before the ini
load. The highest offset in the table is 861 (`SKIPTOBNET`), inside
that size.

Token text starts at `0x00705076` (the first entry's `+0x36`).

## How a command line is applied

`FUN_004064c0` (`0x004064c0`) picks the command line. When more than the
program name was passed, the command line is the single string
`argv[argc - 1]`, not each argv slot. When only the program name was
passed, another command line is used. What that line is was not read.

`FUN_00405f00` (`0x00405f00`) may replace that string before parsing.

- A null or empty line, with `UseCmdLine` set, loads `CmdLine`.
- A line that is already present is written back to `CmdLine` with
  ` -skiptobnet` appended.
- `UseCmdLine` is then cleared.
- When the service command line is selected, the line is replaced with
  `SvcCmdLine`.

The helpers that read those keys were not opened. The key names sit
under the label `Diablo II`. Whether `CmdLine`, `UseCmdLine`, and
`SvcCmdLine` are registry values or a file is open.

`FUN_004059a0` (`0x004059a0`) zeros the struct, loads `D2.ini`, calls
`FUN_006114e0` (no arguments), then applies the command line. Measured
2026-12-23 at the disassembly: the zeroing is `memset(struct, 0, 0x3cd)`
through the `FUN_00681ef0` thunk; `FUN_006114e0` is an SEH-guarded
`SMemAlloc(0x188, tag at 0x6e6290, 0x41, 0)` through `FUN_00413020`
(chat-ignorelist.md); the apply is a stdcall thiscall to `FUN_004058a0`
whose answer becomes the function's return. The ordered walk of the four
calls, with the memset's effect observable in the struct block, is checked
by `tools/emu/struct_ini_cmdline_boot.py`:

```sh
cd tools/emu && .venv/bin/python struct_ini_cmdline_boot.py \
  --exe /path/to/game.exe --mutation-check
```

`FUN_00405450` (`0x00405450`) is the ini load. The path is whatever
`FUN_00413800` builds from the name `D2.ini`. The directory that helper
adds was not traced. For each entry it reads that section and key into
the struct field:

- Bool: the profile int becomes 0 or 1.
- Int: the profile int, default taken from the entry's `+0x58`.
- String: the profile string, empty default, 27-byte destination. The
  `+0x58` dword is not used. Every string entry's dword is 0.

The walk adds `0x5c` and stops at `0x14d8`.

d2d reads D2.ini from the folder its data comes from (`switches::ini_switches`):
NOSAVE, DIRECT and TXT do what their switches do, and any other row away from
its default is logged as ignored. One argument may hold several switches:
each later `-` starts the next (`FUN_004058a0`, `FUN_00405710`), and an
argument's value runs from past a space, tab, newline or colon to the next
(`FUN_00405610`); `switches::translate` splits them the same way.

`FUN_004058a0` (`0x004058a0`) scans the command line for `-`.
`FUN_00405710` (`0x00405710`) takes the text after the dash, lowercases
`A`–`Z`, and shortens it from the end until `FUN_00405570`
(`0x00405570`) finds an exact token. `-windowed` matches `windowed`.
`-act2` matches `act` and leaves `2`. The unmatched tail is the
argument: leading space, tab, newline, and colon are skipped, and the
argument ends at the next one of those. `FUN_00405570` walks the 58
tokens and returns the index, or −1.

On a match the field is written by kind:

- Bool stores 1 and ignores the argument.
- Int stores `atol` of the argument.
- String copies the argument.

The command line runs after the ini load, so it overrides the same
field. This pass does not write `D2.ini`.

## The application mode

`FUN_00406340` (`0x00406340`, `.\Main.cpp` at `0x006cca30`) reads a
mode from the same command line before the switch pass. `FUN_004064c0`
sets the mode to 4 (launcher), calls it with the line in EAX and the
mode's address on the stack, and passes the mode to `FUN_00405c30`,
which stores it at `0x0074c704`.

- The line is copied (alloc at line `0x1ba`, freed at `0x1e0`) and the
  copy is split on `-` with `strtok`. The caller's line is not changed.
- Each piece is compared with `strncmp` over the length of each of the
  six names at `0x007065c4`, in order: `modstate0` (0), `client` (1),
  `server` (2), `multiplayer` (3), `launcher` (4), `expand` (5).
- A piece that starts with a name stores that name's index, except
  `client`, which is never stored. Case matters: `-Expand` is no mode.
  A longer word still matches (`-servername` is server), a shorter one
  doesn't (`-exp`).
- The last match on the line wins. No match leaves launcher. The
  function returns 1.

`-server`, `-multiplayer` and `-modstate0` also reach the switch pass as
`-s`, `-m` and `-m` with the rest of the word as the argument.
`-expand`, `-client` and `-launcher` match no switch. Checked by
`tools/emu/app_mode.py`. What each mode changes after `0x0074c704` was
not traced.

d2d has no application mode. Its switch pre-pass (`components/switches`)
drops a word that starts with a mode name and matches no switch, with
a warning, as it does an unsupported switch. Before, CLI11 refused
`-expand`, `-client` and `-launcher`, and d2d didn't start.
A two-dash `--expand` is still CLI11's: two dashes are d2d's own, though
game.exe's `strtok` would skip the second dash and read the mode.

## The 58 switches

Ini default below is the `+0x58` dword for a bool or an int. A string's
ini read uses an empty default; its dword is 0 and unused.

d2d status is from the 2026-10-20 map of this table onto d2d, rechecked
against `main` at `f2906d3` for the options that status depends on
(`--seed`, `--no-save`, `--join`, `--start-class`, vsync on; `--fps-cap`, newer than that, turns vsync off):

- `ready` — d2d already does this; the token only needs translating.
- `partial` — something similar exists, and the behavior differs.
- `missing` — d2d has nothing for a switch that still applies.
- `n/a` — Battle.net, a retired video backend, Blizzard debug, or an
  old client flag that does not apply.

| token | section | key | kind | off | default | d2d |
|---|---|---|---|---:|---:|---|
| `-crash` | DEBUG | CRASHAPP | bool | 4 | 0 | n/a, Blizzard debug |
| `-w` | VIDEO | WINDOW | bool | 8 | 0 | partial, d2d's fullscreen is a separate borderless switch |
| `-window` | VIDEO | WINDOW | bool | 8 | 0 | partial, same byte as `-w` |
| `-windowed` | VIDEO | WINDOW | bool | 8 | 0 | partial, same byte as `-w` |
| `-nofixaspect` | VIDEO | ASPECT | bool | 9 | 0 | missing |
| `-3dfx` | VIDEO | 3DFX | bool | 10 | 0 | n/a, 3dfx |
| `-opengl` | VIDEO | OPENGL | bool | 11 | 0 | n/a, old renderer pick |
| `-d3d` | VIDEO | D3D | bool | 13 | 0 | n/a, Direct3D |
| `-rave` | VIDEO | RAVE | bool | 12 | 0 | n/a, Rave |
| `-per` | VIDEO | PERSPECTIVE | bool | 14 | 0 | ready, `--perspective`; needs a GPU renderer |
| `-lq` | VIDEO | QUALITY | bool | 15 | 0 | missing |
| `-gamma` | VIDEO | GAMMA | int | 16 | 0 | missing |
| `-vsync` | VIDEO | VSYNC | bool | 20 | 0 | partial, d2d turns vsync on unless `--fps-cap` sets a rate |
| `-fr` | VIDEO | FRAMERATE | int | 21 | 0 | missing |
| `-s` | NETWORK | SERVERIP | string | 55 | empty | partial, `--join` is a host, not this field |
| `-gametype` | NETWORK | GAMETYPE | int | 25 | 0 | n/a, Battle.net |
| `-arena` | NETWORK | ARENA | int | 519 | 0 | n/a, Battle.net |
| `-joinid` | NETWORK | JOINID | int | 29 | 0 | n/a, Battle.net |
| `-gamename` | NETWORK | GAMENAME | string | 31 | empty | n/a, Battle.net |
| `-bn` | NETWORK | BATTLENETIP | string | 79 | empty | n/a, Battle.net |
| `-mcpip` | NETWORK | MCPIP | string | 103 | empty | n/a, Battle.net |
| `-ama` | CHARACTER | AMAZON | bool | 133 | 1 | partial, `--start-class` can preselect Amazon |
| `-pal` | CHARACTER | PALADIN | bool | 134 | 0 | partial, `--start-class` |
| `-sor` | CHARACTER | SORCERESS | bool | 135 | 0 | partial, `--start-class` |
| `-nec` | CHARACTER | NECROMANCER | bool | 136 | 0 | partial, `--start-class` |
| `-bar` | CHARACTER | BARBARIAN | bool | 137 | 0 | partial, `--start-class` |
| `-i` | CHARACTER | INVINCIBLE | bool | 140 | 0 | n/a, Blizzard debug |
| `-name` | CHARACTER | NAME | string | 189 | empty | partial, `--start-name` fills a new character |
| `-realm` | CHARACTER | REALM | string | 213 | empty | n/a, Battle.net |
| `-ctemp` | CHARACTER | CTEMP | int | 493 | 0 | n/a, not traced past the struct |
| `-nm` | MONSTER | NOMONSTERS | bool | 497 | 0 | n/a, Blizzard debug |
| `-m` | MONSTER | MONSTERCLASS | int | 498 | 0 | n/a, Blizzard debug |
| `-minfo` | MONSTER | MONSTERINFO | bool | 502 | 0 | n/a, Blizzard debug |
| `-md` | MONSTER | MONSTERDEBUG | int | 503 | 0 | n/a, Blizzard debug |
| `-rare` | ITEM | RARE | bool | 507 | 0 | n/a, Blizzard debug |
| `-unique` | ITEM | UNIQUE | bool | 508 | 0 | n/a, Blizzard debug |
| `-act` | INTERFACE | ACT | int | 511 | 1 | missing |
| `-log` | DEBUG | LOG | bool | 534 | 0 | partial, d2d always logs and `--log-level` sets verbosity |
| `-msglog` | DEBUG | MSGLOG | bool | 535 | 0 | n/a, Blizzard debug |
| `-safe` | DEBUG | SAFEMODE | bool | 536 | 0 | n/a, Blizzard debug |
| `-nosave` | DEBUG | NOSAVE | bool | 537 | 0 | ready, `--no-save`, and D2.ini's row |
| `-seed` | DEBUG | SEED | int | 538 | 0 | partial, `--seed` fixes d2d's map seed; this field was not traced into the generator |
| `-nopk` | NETWORK | NOPK | bool | 131 | 0 | n/a, Battle.net |
| `-cheats` | DEBUG | CHEATS | bool | 542 | 0 | n/a, Blizzard debug |
| `-teen` | DEBUG | TEEN | bool | 543 | 0 | n/a, Blizzard debug |
| `-ns` | DEBUG | NOSOUND | bool | 544 | 0 | partial, no mute switch |
| `-npl` | FILEIO | NOPREDLOAD | bool | 515 | 0 | n/a, old client preload flag |
| `-direct` | FILEIO | DIRECT | bool | 516 | 0 | partial, `--direct`: d2d still needs its MPQs, and music and video come from them ("-direct and -txt") |
| `-lem` | FILEIO | LOWEND | bool | 517 | 0 | n/a, old client IO flag |
| `-questall` | DEBUG | QuEsTs | bool | 545 | 0 | n/a, Blizzard debug |
| `-comint` | NETWORK | COMINT | int | 549 | 0 | n/a, old network interface index |
| `-skiptobnet` | NETWORK | SKIPTOBNET | bool | 861 | 0 | n/a, Battle.net |
| `-openc` | NETWORK | OPENC | bool | 132 | 0 | n/a, Battle.net |
| `-nocompress` | FILEIO | NOCOMPRESS | bool | 518 | 0 | missing |
| `-txt` | TXT | TXT | bool | 533 | 0 | partial, `--txt`: the tables from their `.txt`, not their `.bin`; d2d writes no `.bin` ("-direct and -txt") |
| `-build` | BUILD | BUILD | bool | 547 | 0 | n/a, Blizzard debug |
| `-nosound` | DEBUG | NOSOUND | bool | 544 | 0 | partial, same byte as `-ns` |
| `-sndbkg` | DEBUG | SOUNDBKG | bool | 548 | 0 | n/a, Blizzard debug |

Counts: 1 ready, 17 partial, 6 missing, 34 n/a.

## Quirks

`-ns` and `-nosound` write DEBUG/NOSOUND at offset 544. `-w`,
`-window`, and `-windowed` write VIDEO/WINDOW at offset 8.

There is no `-dru` and no `-ass` in this table. Whether another table
has a druid or assassin switch was not checked. `-ama` is the only
class bool whose ini default is 1. The other four class bools default
to 0.

`-set` and `-lng` are not in the table. They are Storm SCmd switches,
with `-?`, `-h`, `-help`, `-mode`, `-c`, `-r` and `-p`, read from the
registry value `Diablo II\Default Command Line` and any `@` response file
it names, never from the command line ([storm-cmd.md](storm-cmd.md)).
The help box that names them (`FUN_0044b4e0`, `FUN_0044b600`) is shown
for every Windows account except `rseis`: a match skips it (`0x44b51c`).

## -direct and -txt

Both are read once, after the switch pass, from the struct `FUN_00405c30`
gets in EDX.

**-direct** (`+0x204`): `FUN_00405c30` passes the byte in ECX to
`FUN_00406870` (`0x405c55`), which keeps it in `DAT_0074c82c` and hands
it to Storm (`FUN_00415f70`: `DAT_00779058`). Then:

- The game's file reader `FUN_00517079` (the tables' `.bin`, the
  `.tbl` strings, DC6 and COF files) opens through `FUN_00516e46` →
  `FUN_004068e0` → SFileOpenFile (`FUN_00419980`), whose flags come from
  `FUN_00418b50`: bit 0 is `DAT_00779058` bit 0.
- With bit 0, Storm's search (`FUN_00417f10`) asks `FUN_00415b00` for
  the exe's folder plus the name (a name starting with `\` or holding
  `:\` is used as it is) before it looks in an archive whose `+0x114`
  is 0. `FUN_0041ba60` stores (flags >> 2) & 1 there (`0x41bc34`). The
  game data's archives (`FUN_004fab90`, `FUN_004fad10`, `FUN_004faec0`:
  patch_d2, d2data, d2exp and the rest) all open through `FUN_00517332`
  → `FUN_00517299`, with flags 2 or 3, or 2 in its fallback
  `FUN_00517128`, so theirs is 0. The search walks the archives by
  priority and the loose check runs at the first: **a loose file under
  the game folder wins over each of them**, the patch included.
- The archives still open. With `DAT_0074c82c` set, `FUN_004fab90`
  returns 1 even when they don't (`0x4fac3f`).

d2d: `--direct` pushes the game folder (`--data`) above every archive as
a folder of loose files, listed once at start (`mpq::Archive::directory`,
`open_game_data`). As game.exe, it starts without the MPQs then: a
folder given explicitly needs only to exist (`resolve_data_dir`), and a
missing archive is passed over. A loose video or music file streams
over the MPQ's (`mpq::File` on a loose file; the music and video stacks
take the folder first).

**-txt** (`+0x215`): the option setter at `0x44d9c0` (slot 50, from 0, of the
table at `0x70f488`, run by `FUN_0044d9f0`) passes (byte == 0) to
`FUN_006125a0`, which stores (argument == 0) in `0x96c8b4`, the compile
flag. So `-txt` sets it. The other flag CompileTxt reads, `0x744308`
("read the .bin"), is 1 in the image and nothing writes it (every
reference is a read). table-loaders.md has what the two do: without
`-txt` each table is read from its `.bin` alone; with it the `.txt` is
parsed and its `.bin` written first, then the `.bin` read. The `.bin`
goes to `DATA\GLOBAL\EXCEL\<name>.bin` under the working folder
(`FUN_006121f0`: `fopen` "wb", the row count, then the records), and only
`-direct` reads a loose file before the MPQ's own: without it the read
that follows gets the MPQ's `.bin`, not the one just written. A game
started in its own folder needs both for a `.txt` change to take.

d2d reads each compiled table from its `.bin`, as game.exe does, when the
data is 1.14d's (the patch is there) and `--txt` isn't given: read back over
its `.txt` for the names a `.bin` doesn't keep (table-loaders.md "Reading a
.bin back") and served as that `.txt` (`serve_bin_tables`). Without the
patch, every table is read from its `.txt`; so is one whose `.bin` won't
read back, and all of them when the keys can't be built. `--txt` (`-txt`)
reads the `.txt`, so a loose `.txt` takes with `--direct --txt`, as with
`-direct -txt`. d2d writes no `.bin`.

Re-check: `tools/ghidra/fn.py 00405c30 00406870 00417f10 00517299 006125a0`;
the setter at `0x44d9c0` and the table at `0x70f488` are outside any
function Ghidra made, so read them with capstone from tools/emu
(`emu.Emu().read(0x44d9c0, 0x12)`).

## Plan for d2d

From `docs/PLAN.md` and the notes on
[#61](https://github.com/psi29a/d2decomped/issues/61#issuecomment-6312881548):

- A one-dash switch keeps game.exe's spelling and meaning. A two-dash
  option is d2d's own. `-seed` behaves the way game.exe has it,
  `--seed` stays as it is, and neither one changes the other. Ideally
  they call the same code. `-seed` stays ignored until DEBUG/SEED is
  traced. Wiring it sooner would tie the two together before that is
  known.
- A switch d2d cannot support yet is accepted and logged as ignored.
  It is not rejected, so an existing command line still starts. The
  pre-pass only rewrites a wired name and leaves its value for CLI11.
  An ignored switch is dropped with its value.
- game.exe applies one command-line string, the last slot
  (`argv[argc - 1]`), not each slot. Two slots, as in
  `Game.exe -w -nosave`, apply only the last one. d2d reads every
  slot, so both apply. That is the behavior to keep.
- The translator wires `-nosave`, `-direct` and `-per`. `-txt` is dropped with a
  line saying d2d reads the `.txt` already. Mapping the other switches d2d
  already has is its own change.
- The translator reads CLI11's registered option arity before scanning
  legacy switches. A required d2d value is preserved verbatim: `--data
  -direct` names a directory, and `--start-name -NOSAVE` names a character.
  Nonempty inline values (`--data=-direct`) need no following word;
  flags do not consume one. Unknown options and missing/invalid values
  remain CLI11 errors, except a one-dash word that starts with a game.exe
  mode name (The application mode), which is dropped with a warning. A standalone `--` ends legacy translation too.

d2d parses with CLI11 2.6.2. `allow_non_standard_option_names()` stays
off. Turned on, CLI11 can take a one-dash name (`-nosave`, `-seed=7`).
The name is still rewritten first, for three reasons:

- A one-letter name clashes with a longer name that starts with the
  same letter. Registering `-window` beside `-w` is rejected. The
  error is "interferes with existing non standard option", or the
  short-option form of that message, depending on which name is added
  first. game.exe has `-s`, `-w`, `-m`, and `-i` beside longer names
  such as `-seed`, `-window`, and `-md`.
- There is no longest-prefix match. `-act2` is not read as `-act` with
  value `2`, and `-windowed` is not read as `-window`. CLI11 matches
  the whole name, or `name=value`.
- `-NOSAVE` would need the app's `ignore_case()`, and that applies to
  every option d2d registers. The pre-pass lowercases only the game.exe
  token.

With that setting left off, a single dash plus letters is a short
option of the first character only. d2d registers no short options.
`-s`, `-w`, `-i`, and `-m` must never be registered as CLI11 short
options. A longer token that starts with that letter would be read as
the one-letter option.

## Open

- DEBUG/SEED at offset 538 is stored as an int. d2d's `--seed` fixes
  the map seed. This pass does not show that the struct field is that
  seed. `-seed` stays ignored until it is traced.
- Whether `argv[argc - 1]` comes from the C runtime or from
  `GetCommandLine` / WinMain's `lpCmdLine`. The notes do not say.
  Which it is changes what that one string contains.
- What CHARACTER/CTEMP (offset 493) does past the struct.
- `-ama` defaults to 1. How that bool becomes the starting class,
  beside the other class bools, was not traced.
- What `FUN_006114e0` does between the ini load and the switch apply.
- What directory `FUN_00413800` puts on `D2.ini`.
- Whether `CmdLine`, `UseCmdLine`, and `SvcCmdLine` are registry values
  or a file.
- What command line is used when only the program name is passed.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00407360`, `FUN_00407970` | the run's settings record when it's filled; -crash, which writes to address 0 | its switches are game.exe's own table, read by components/switches and CLI11; it has no registry default command line |
