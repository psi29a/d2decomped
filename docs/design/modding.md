# Modding and automation

Draft for discussion, 2026-12-02; put in the maintainer's order of work
on 2026-12-03. Where it came from: #849 (an API for tools and mods on
top of devctl), #137 (the generic mod layer), #867 (`--mod`), #855
(`--lockstep`).

## Goals

- **Mods** change Diablo II, or make a different game, on d2d's engine.
  The engine reads what a game has (its skills, what they do, how a
  character grows) and knows none of it itself.
- **d2d's own tests** run as deterministic scenarios.
- **Tools, bots and accessibility** reach a game as clients on its
  connection, later.
- **devctl** stays a development tool until this replaces it, then goes.

## Order of work

game.exe has no line between engine and game: the game is the engine.
That is why one feature can touch many files, and why a patch could
break things far from what it changed. d2d draws that line, but only
once it plays as game.exe does.

| Stage | What | When |
|---|---|---|
| 1. 1:1 | d2d near 1:1 with game.exe | now, the highest priority |
| 2. Engine and game apart | Diablo II's content and rules behind a hard boundary, away from the engine | after 1:1, a subsystem at a time |
| 3. The engine's API | mods and other games reach the engine through it; the language comes from research | after the split |
| Dev tooling | tests and debugging | any time |

Work in this plan that is also 1:1 work (stage 1) goes ahead now.
Nothing in stages 2 and 3 starts before then.

## Rules

1. **A vanilla run stays 1:1.** With no mod, the Diablo II game layer
   runs game.exe's rules and nothing else. A modded run says so: in the
   log, in `info` and in crash reports.
2. **Engine and game are apart.** The engine holds no Diablo II
   content: no tables, row ids, classes or skills of its own. The
   Diablo II game layer holds them, with game.exe's rules as traced.
3. **Mods target the engine.** A mod uses the same API the Diablo II
   game layer uses, and takes priority over it: a mod can replace Diablo
   II's content and behaviour, not only add to it.
4. **The server and client stay apart:** `Command`s in, the `View` and
   `Event`s out (multiplayer.md). Rules run on the server; client-side
   code sees only what the client knows.
5. **What can be checked at load fails at load,** naming the file, row
   and column. A script error at run time stops that mod cleanly (3.2,
   "Contained errors").
6. **The engine stays GPL-3.0-or-later.** Content (tables, sprites, mod
   data) can be under any licence.
7. **Mods are source and data only:** no native code, no precompiled
   code, no bytecode. So a mod runs on every platform d2d runs on.
8. **d2d never gives a mod file, OS, network or process access.** Where
   a mod needs something, d2d provides an interface for it (3.2, "What
   d2d provides").

## Stage 1: work that is also 1:1 work

| # | Item | Kind of work |
|---|---|---|
| 1.1 | Data mods as game.exe takes them | trace, port |
| 1.2 | Load-time checks | port |
| 1.3 | Function-id inventory | trace |
| 1.4 | World events | port |
| 1.5 | Determinism | trace, port |
| 1.6 | Protocol limits | trace |

### 1.1 Data mods as game.exe takes them (#137)

- `-direct` and `-txt` as game.exe has them. switches.md lists both as
  missing; `components/switches` knows both tokens and maps them to no
  d2d option.
- A `.bin` table reader. d2d reads only `data\global\excel\*.txt`, so a
  mod that ships only `.bin` files gets stale tables.
- Row ids: fixed where game.exe fixes them (`components/rules/world/level_ids.hpp`
  and the other `*_ids.hpp`), looked up where game.exe looks them up.
  Traced call by call: a 1.14d mod already lives with game.exe's fixed
  ids. In stage 2 they move to the Diablo II game layer.
- Done when: a test loads a small txt-only mod through `-direct -txt`,
  and another loads a mod that ships only `.bin` files, and the tables
  are as expected in both.

### 1.2 Load-time checks

- Every column d2d reads is checked at load: type, range, lookups that
  resolve. An error names file, row and column. Today the loader warns
  on 1.14d's row counts and carries on (`check_patch_layer`). This also
  catches port bugs: a column read with the wrong lookup can load a
  plausible 0 everywhere.
- A function id past game.exe's range (1.3) is reported at load, not
  ignored at run time. What game.exe does with such an id is traced
  first.

### 1.3 Function-id inventory

A trace task. List every place game.exe calls code by a number from a
table: Skills.txt (`srvstfunc`, `srvdofunc`, `cltstfunc`, `cltdofunc`),
Missiles.txt (`pSrvDoFunc`, `pCltDoFunc` and the rest), Objects.txt's
functions, MonAI, ItemStatCost and Properties functions, and any others
found. For each:

- the dispatch table's address and its valid id range;
- what a function receives and what it may change;
- d2d's code for each id.

It goes in `docs/research/re/` (skill-functions.md has the skill part).
In stage 2 this list is the map of what the Diablo II game layer needs
from the engine.

### 1.4 World events

- The events multiplayer needs anyway (multiplayer.md "Still to change":
  hit, death, drop), plus miss, block, kill, quest step, state on and
  off. They join the `Event` variant in `components/game/world/events.hpp`.
- Emitted in tick order, so the same run gives the same event log.
- #849's combat journal maps onto this.

### 1.5 Determinism

- Every game-visible time comes from the World's tick, not the wall
  clock. Each `SDL_GetTicks` and `steady_clock` read in `apps/d2d` and
  `components` either moves to the tick or is noted as presentation only
  (`git grep -n "SDL_GetTicks\|steady_clock::now" apps components`).
- Server-owned seeds per unit and per room, as game.exe has them
  (multiplayer.md "Still to change").
- Done when: two runs of one scenario (same seed, same commands, with
  monsters, missiles and drops in it) give the same event log and state
  hash at fixed ticks.

### 1.6 Protocol limits

game.exe does not skip packets it doesn't know:

- **A game.exe client exits** on an S→C id over 0xae or a size that
  doesn't match its table: error 0x1449 / 0x1450 (net-packets.md "How the
  client takes S → C packets", `FUN_0045f7b0`).
- **No length prefix:** a packet's length comes from its id (the size
  tables), so a receiver can't step over an id it doesn't know.
- **A game.exe host refuses** C→S ids over 0x70 except 0xff (the sizer),
  and ids 0 and over 0x66 (the dispatcher; network.md "Client → server").

To trace: what "refused" does to the game.exe host's connection (drop
the client, or skip the packet); what C→S 0xff is, since the sizer lets
it through; whether the join handshake has a field game.exe ignores.
What this means for mods is 3.1.

## Stage 2: engine and game apart

Starts once d2d is near 1:1 (the bar is an open question), then goes a
subsystem at a time. Every step leaves a vanilla run as it was.

### 2.1 The boundary

- Engine: what any game on d2d needs. File formats and the file layer,
  the tick and sessions, units and their ids, the `Command` / `View` /
  `Event` transport, drawing, sound, input.
- Diablo II game layer: what makes it Diablo II. Its tables and what
  they mean, row ids, classes, skills and their functions, items,
  monsters and their AI, quests, towns, level generation, the `.d2s`
  format, its panels.
- Where each directory under `components/` lands is decided subsystem by
  subsystem, skills first (proposed).

### 2.2 Dispatch through registries

- d2d dispatches by `switch` today (`switch (skill.srvdofunc)` in
  `components/game/fight/strike.cpp` and `summons.cpp`). Each dispatch
  becomes a table of handlers keyed by id. The Diablo II game layer
  registers game.exe's handlers; a mod registers after it and wins.
- Done when: a C++ test replaces one handler and adds another for a new
  id, and a test table row uses each.

### 2.3 The engine's API, in C++

- What a handler may read (its unit, its target, stats, tables, the
  level) and what it may do (damage, create a missile, set a state,
  spawn, change a stat). Changes go through these only; no raw World
  access.
- Server and client apart: server handlers get the World's operations;
  client handlers get the View and UI calls.
- Plain values and ids, not pointers or engine types, so any language
  can bind to it later.
- The Diablo II game layer uses it too. That is what proves it.
- It is a mod's only way out: files, saves, time, randomness, messages
  to other machines and the log all go through it (3.2, "What d2d
  provides").

### 2.4 Mods: loading, identity, saves

- A mod slot above `patch_d2.mpq` (d2d-only: 1.14d opens no archive
  above it, mpq-archives.md). A mod's content comes before the game
  layer's. #867's `--mod` is a candidate.
- A mod has a name, a version and a hash of every file it supplies.
  The log, `info` and crash reports carry them.
- A modded character lives in its own save folder (today d2d has one,
  `<user dir>/save`, apps/d2d/main.cpp). A vanilla game never opens
  a modded save, and a mod never opens a vanilla one by accident.

### 2.5 Keep the gap map and the checks working

- `tools/gaps.py` counts a function as ported when code in `components/`
  or `apps/` cites its address. Code moves with its citations, and the
  game layer lives under those directories, or `gaps.py` learns its path.
- Tests and oracles don't change while code moves: a move that needs a
  test changed isn't a move.

## Stage 3: the engine's API

### 3.1 Mods on the wire

From 1.6:

- **Never send an extra to game.exe.** A d2d host with a game.exe
  client in the game sends 1.14d packets only. Its client also needs the
  same data mod installed, which the host can't check: document it.
- **d2d to d2d, use d2d's own protocol.** The LAN protocol
  (`components/net/lan.hpp`, lan-host.md) frames every message with its
  length and a kind, and its Hello carries a version. A receiver does not
  skip a kind it doesn't know: `FrameReader::feed` reports it as an
  error and the host drops that client (`components/net/lan.cpp`).
- **So mod kinds are gated on the Hello.** Mod messages become new
  kinds, and the Hello carries the protocol version and the mod identity
  (2.4). A host refuses a joiner whose Hello doesn't match its own, so a
  peer is only ever sent kinds it knows. The reader stays strict: a
  corrupt stream still fails at once.
- lan-host.md says this protocol can go once the D2GS host lands; keep
  it instead, as the d2d-to-d2d path.

### 3.2 What a scripting language must do

The language is chosen by research against this list.

Must:

- **Embeds** in C++23 with CMake, and builds and runs on every target:
  Linux, macOS, Windows, Android, PS Vita, Switch. No JIT needed (the
  consoles allow none).
- **Licence** compatible with GPL-3.0-or-later.
- **Source only:** a mod ships source text and data, and the language
  runs it from source. Nothing compiled comes from a mod: no native
  code, no precompiled code, no bytecode, and no foreign function
  interface. (An interpreter may compile the source itself at load.)
- **Sandbox with no way out:** no file, OS, network or process access,
  ever. The standard library can be cut down to pure computation
  (strings, maths, tables), and a script loads code only through d2d's
  loader, from its own mod's files.
- **Bounded:** the host can cap a script's memory and its time per call,
  and interrupt it. A runaway loop can't stall the 40 ms tick.
- **Deterministic:** the same inputs give the same results on every
  platform. Defined integer maths; floating point the host controls; a
  defined iteration order (or no unordered iteration exposed); no clock;
  randomness only from the World's generator through the engine's API;
  nothing that depends on memory addresses.
- **Contained errors:** an error names the mod, file and line and stops
  that mod, or the game, cleanly. Never a crash or undefined behaviour in
  d2d.
- **Cheap calls** from C++, fit for per-unit handlers every tick; garbage
  collection that doesn't stall a frame.
- **Binds to the engine's API (2.3)** without a heavy code generator.
  The API is the only contact, so engine refactors don't break bindings.
- **Separate states** for server and client scripts: no shared memory,
  only messages (multiplayer).
- **Saves a mod's state** deterministically, apart from the `.d2s`.
- **Maintained,** with a record of fixing sandbox escapes, and a version
  we can pin.

Should:

- One language for scenarios (Dev tooling) and for mods.
- Approachable for mod authors who edit `.txt` files today: docs, editor
  support, a linter or type checks.
- A small binary and memory footprint (Vita, Switch).
- Reloads scripts without a restart in development builds; stack traces;
  a debugger if possible.
- Fetched and built like the other dependencies (README "Build and
  run"). A new dependency needs `security-reviewed` (AGENTS.md).

What d2d provides, through the engine's API (2.3), in place of that
access:

- The mod's own files, read only, through d2d's file layer.
- The mod's saved state, through d2d's saves (2.4), apart from the
  `.d2s`.
- Time from the World's tick; randomness from the World's generator.
- Messages to other machines, over d2d's own protocol (3.1).
- The log, tagged with the mod's name.

To decide with the language:

- Whether mod scripts that call the engine's API count as content or as
  part of d2d under the GPL, and how the docs say so. Settle it before
  mods exist.
- Scripts load only from a mod's own files; nothing is fetched.

Starting list for the research, not a shortlist: Lua 5.4, Luau,
AngelScript, Squirrel, Wren, QuickJS, mruby. WebAssembly is out: a
WebAssembly mod is compiled bytecode.

### 3.3 Later (to fill in)

- The language bound to the engine's API; scenarios written in it.
- Mod scripts: server side first, then client side (UI, overlays,
  accessibility).
- Other games on the engine, with their own content.
- Tools and bots as clients on the game connection, once a d2d host
  speaks game.exe's protocol (multiplayer.md "Order").
- devctl removed.

## Dev tooling, any time

### devctl until then

- Development only (control_channel.md): not an API, not for tools,
  bots or mods. Replies change with any commit.
- New verbs only for d2d's own tests.
- A CMake option leaves it out of release builds.
- `d2ds` gets its own admin path, not devctl (net-host.md §4 says
  otherwise today; change it there).

### Scenario runner

- Headless; it owns a GameSession and its tick. Deterministic by
  construction: no socket, no wall clock. Scenarios are C++ tests at
  first; many tests already build a World directly, and this is the same
  for a whole session.
- Setup operations (spawn, give, set a stat, go to a level, quest state)
  exist only here, never in play. Today's `debug` setters move here.
- Input at two levels: `Command`s for rules tests; key, click and pad
  input for input and UI tests.
- Screenshots to a fixed folder.
- Once it covers them, the `tests/*_d2d.py` scripts move off devctl.

## #849's items

| #849 | Where it goes |
|---|---|
| 1 lockstep | 1.5, the scenario runner |
| 2, 3 JSON dumps, debug reads | read calls in the engine's API (2.3), the View (3.3) |
| 4 combat journal | 1.4 |
| 5 lab verbs | the scenario runner, scenario only |
| 6 overlay folder | 1.1, 2.4 |
| 7 frame feed | the scenario runner's screenshots |
| 8, 9 item and input verbs | `Command`s; they already cover item moves and NPC trades |
| 10 atomic save | on main (`components/d2s/save_file.hpp`) |
| 11 dry-run cube | a read call into the cube rules (2.3) |
| 12 ladder runewords | on by default (deviations.md improvement 38; `ladder_runewords = 0` in d2d.cfg turns them off) |
| 13 vault | their fork |

## Open questions

- What "near 1:1" means for starting stage 2. A proposal: no open
  fidelity issues, and game.exe's functions verified in the gap map
  (`python3 tools/gaps.py`). Or should a subsystem that meets that bar
  start before the rest?
- #855 (lockstep): the scenario runner's clock, or a stopgap until the
  runner exists?
- #867 (`--mod`): a stopgap now, or wait for 2.4?
- Several mods at once: load order, and two mods replacing the same
  thing.
- game.exe clients in a modded d2d game: refuse them, or allow
  data-only mods and document the risk?
