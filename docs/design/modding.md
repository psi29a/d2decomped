# Modding and automation

Draft for discussion, 2026-12-02. Where it came from: #849 (an API for
tools and mods on top of devctl), #137 (the generic mod layer), #867
(`--mod`), #855 (`--lockstep`).

d2d gets a way to mod it and a way to drive it, built on the engine's
own boundaries rather than on devctl. devctl stays a development tool
until this replaces it, then goes.

## Rules

1. **A vanilla run stays 1:1.** With no mod loaded, no mod code runs
   and nothing differs from game.exe. A modded run says so: in the log,
   in `info` and in crash reports.
2. **Extension points are game.exe's own:** its data files, and the
   function-ID tables its data already uses to call code. No hooks
   invented inside game logic.
3. **The boundary is the World's:** `Command`s in, the `View` and
   `Event`s out (multiplayer.md). Mods change rules on the server side;
   client-side code sees only what the client knows.
4. **A bad mod fails at load,** naming the file, row and column. Never
   mid-game.
5. **The engine stays GPL-3.0-or-later.** Content (tables, sprites, mod
   data) can be under any licence.
6. **Mods are source and data only:** no native code, no precompiled
   code, no bytecode. So a mod runs on every platform d2d runs on.
7. **d2d never gives a mod file, OS, network or process access.** Where
   a mod needs something, d2d provides an interface for it (Phase 2,
   "What d2d provides").

## devctl until then

- Development only (control_channel.md): not an API, not for tools,
  bots or mods. Replies change with any commit.
- New verbs only for d2d's own tests.
- A CMake option leaves it out of release builds.
- `d2ds` gets its own admin path, not devctl (net-host.md §4 says
  otherwise today; change it there).

## Phase 1: before any scripting language

Each item is useful on its own, with no scripting at all.

| # | Item | Kind of work | Needs |
|---|---|---|---|
| 1.1 | Data mod layer | trace, port | — |
| 1.2 | Mod identity and saves | port | 1.1 |
| 1.3 | Load-time checks | port | 1.1 |
| 1.4 | Extension point inventory | trace | — |
| 1.5 | Dispatch as registries | port | 1.4 |
| 1.6 | The host API, in C++ | port | 1.5 |
| 1.7 | World events | port | — |
| 1.8 | Determinism | trace, port | — |
| 1.9 | Scenario runner | port | 1.8 |
| 1.10 | Mods on the wire | trace, decision | 1.2 |

### 1.1 Data mod layer (#137, #867)

- `-direct` and `-txt` as game.exe has them. switches.md lists both as
  missing; `components/switches` knows both tokens and maps them to no
  d2d option.
- A mod slot above `patch_d2.mpq`. d2d-only: 1.14d opens no archive
  above it (mpq-archives.md). #867's `--mod` is a candidate.
- A `.bin` table reader. d2d reads only `data\global\excel\*.txt`, so a
  mod that ships only `.bin` files gets stale tables.
- Row ids: fixed where game.exe fixes them (`components/rules/world/level_ids.hpp`
  and the other `*_ids.hpp`), looked up where game.exe looks them up.
  Traced call by call, not switched to name lookups wholesale: a 1.14d
  mod already lives with game.exe's fixed ids.
- Done when: a test loads a small txt-only mod through each path
  (`-direct -txt`, a mod MPQ) and the merged tables are as expected.

### 1.2 Mod identity and saves

- A mod has a name, a version and a hash of every file it supplies.
  The log, `info` and crash reports carry them.
- A modded character lives in its own save folder (today d2d has one,
  `<user dir>/save`, apps/d2d/main.cpp). A vanilla game never opens
  a modded save, and a mod never opens a vanilla one by accident.

### 1.3 Load-time checks

- Every column d2d reads is checked at load: type, range, lookups that
  resolve. An error names file, row and column. Today the loader warns
  on 1.14d's row counts and carries on (`check_patch_layer`).
- A function id past game.exe's range (1.4) is reported at load, not
  ignored at run time. What game.exe does with such an id is traced
  first.

### 1.4 Extension point inventory

A trace task. List every place game.exe calls code by a number from a
table: Skills.txt (`srvstfunc`, `srvdofunc`, `cltstfunc`, `cltdofunc`),
Missiles.txt (`pSrvDoFunc`, `pCltDoFunc` and the rest), Objects.txt's
functions, MonAI, ItemStatCost and Properties functions, and any others
found. For each:

- the dispatch table's address and its valid id range;
- what a function receives and what it may change;
- d2d's code for each id.

It goes in `docs/research/re/` (skill-functions.md has the skill part).
This list is the mod API's skeleton: a mod adds ids past the end, and
game.exe's ids keep game.exe's code.

### 1.5 Dispatch as registries

- d2d dispatches by `switch` today (`switch (skill.srvdofunc)` in
  `components/game/fight/strike.cpp` and `summons.cpp`). Each dispatch
  becomes a table of handlers keyed by id, game.exe's registered at
  start.
- No behaviour change: tests and oracles stay as they are.
- Done when: a C++ test registers a handler for a new id, a test table
  row uses it, and it runs.

### 1.6 The host API, in C++

- What a handler may read (its unit, its target, stats, tables, the
  level) and what it may do: the operations game.exe's own handlers use
  (damage, create a missile, set a state, spawn, change a stat). Changes
  go through these only; no raw World access.
- Server and client apart: server handlers get the World's operations;
  client handlers get the View and UI calls.
- Plain values and ids, not pointers or engine types, so any language
  can bind to it later.
- It is a mod's only way out: files, saves, time, randomness, messages
  to other machines and the log all go through it (Phase 2, "What d2d
  provides").
- Done when: a C++ test mod adds a skill function and a missile function
  through this API alone.

### 1.7 World events

- The events multiplayer needs anyway (multiplayer.md "Still to change":
  hit, death, drop), plus miss, block, kill, quest step, state on and
  off. They join the `Event` variant in `components/game/world.hpp`.
- Emitted in tick order, so the same run gives the same event log.
- #849's combat journal maps onto this.

### 1.8 Determinism

- Every game-visible time comes from the World's tick, not the wall
  clock. Each `SDL_GetTicks` and `steady_clock` read in `apps/d2d` and
  `components` either moves to the tick or is noted as presentation only
  (`git grep -n "SDL_GetTicks\|steady_clock::now" apps components`).
- Server-owned seeds per unit and per room, as game.exe has them
  (multiplayer.md "Still to change").
- Done when: two runs of one scenario (same seed, same commands, with
  monsters, missiles and drops in it) give the same event log and state
  hash at fixed ticks.

### 1.9 Scenario runner

- Headless; it owns a GameSession and its tick. Deterministic by
  construction: no socket, no wall clock. Scenarios are C++ tests at
  first; many tests already build a World directly, and this is the same
  for a whole session.
- Setup operations (spawn, give, set a stat, go to a level, quest state)
  exist only here, never in play. Today's `debug` setters move here.
- Input at two levels: `Command`s for rules tests; key, click and pad
  input for input and UI tests.
- Screenshots to a fixed folder.
- #855: reshaped into this runner's clock, or kept as a stopgap until the
  runner exists (open question).

### 1.10 Mods on the wire

game.exe does not skip packets it doesn't know:

- **A game.exe client exits** on an S→C id over 0xae or a size that
  doesn't match its table: error 0x1449 / 0x1450 (net-packets.md "How the
  client takes S → C packets", `FUN_0045f7b0`).
- **No length prefix:** a packet's length comes from its id (the size
  tables), so a receiver can't step over an id it doesn't know.
- **A game.exe host refuses** C→S ids over 0x70 except 0xff (the sizer),
  and ids 0 and over 0x66 (the dispatcher; network.md "Client → server").

So:

- **Never send an extra to game.exe.** A d2d host with a game.exe
  client in the game sends 1.14d packets only. Its client also needs the
  same data mod installed, which the host can't check: document it.
- **d2d to d2d, use d2d's own protocol.** The LAN protocol
  (`components/net/lan.hpp`, lan-host.md) frames every message with its
  length and a kind, and its Hello carries a version. A receiver can
  skip a kind it doesn't know. Mod messages become new kinds, and the
  mod identity (1.2) goes in the Hello so a host refuses a mismatch.
  lan-host.md says this protocol can go once the D2GS host lands; keep
  it instead, as the d2d-to-d2d path.
- **To trace:** what "refused" does to the game.exe host's connection
  (drop the client, or skip the packet); what C→S 0xff is, since the
  sizer lets it through; whether the join handshake has a field
  game.exe ignores (only needed if a d2d host on game.exe's port should
  recognise a d2d client).

## Phase 2: what a scripting language must do

The language is chosen after Phase 1, by research against this list.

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
  randomness only from the World's generator through the host API;
  nothing that depends on memory addresses.
- **Contained errors:** an error names the mod, file and line and stops
  that mod, or the game, cleanly. Never a crash or undefined behaviour in
  d2d.
- **Cheap calls** from C++, fit for per-unit handlers every tick; garbage
  collection that doesn't stall a frame.
- **Binds to the 1.6 host API** without a heavy code generator. The host
  API is the only contact, so engine refactors don't break bindings.
- **Separate states** for server and client scripts: no shared memory,
  only messages (multiplayer).
- **Saves a mod's state** deterministically, apart from the `.d2s`.
- **Maintained,** with a record of fixing sandbox escapes, and a version
  we can pin.

Should:

- One language for scenarios (1.9) and for mods.
- Approachable for mod authors who edit `.txt` files today: docs, editor
  support, a linter or type checks.
- A small binary and memory footprint (Vita, Switch).
- Reloads scripts without a restart in development builds; stack traces;
  a debugger if possible.
- Fetched and built like the other dependencies (README "Build and
  run"). A new dependency needs `security-reviewed` (AGENTS.md).

What d2d provides, through the host API (1.6), in place of that access:

- The mod's own files, read only, through d2d's file layer (1.1).
- The mod's saved state, through d2d's saves (1.2), apart from the
  `.d2s`.
- Time from the World's tick; randomness from the World's generator.
- Messages to other machines, over d2d's own protocol (1.10).
- The log, tagged with the mod's name.

To decide with the language:

- Whether mod scripts that call the host API count as content or as
  part of d2d under the GPL, and how the docs say so. Settle it before
  mods exist.
- Scripts load only from a mod's own files; nothing is fetched.

Starting list for the research, not a shortlist: Lua 5.4, Luau,
AngelScript, Squirrel, Wren, QuickJS, mruby. WebAssembly is out: a
WebAssembly mod is compiled bytecode.

## Later phases (to fill in)

3. The language: bound to the host API; scenarios written in it; the
   `tests/*_d2d.py` scripts ported off devctl.
4. Mod scripts at the extension points: server side first, then client
   side (UI, overlays, accessibility).
5. Tools and bots as clients on the game connection, once a d2d host
   speaks game.exe's protocol (multiplayer.md "Order").
6. devctl removed.

## #849's items

| #849 | Where it goes |
|---|---|
| 1 lockstep | 1.8, 1.9 |
| 2, 3 JSON dumps, debug reads | the View (phase 5), read calls in the host API (1.6) |
| 4 combat journal | 1.7 |
| 5 lab verbs | 1.9, scenario only |
| 6 overlay folder | 1.1 |
| 7 frame feed | scenario screenshots (1.9) |
| 8, 9 item and input verbs | `Command`s; they already cover item moves and NPC trades |
| 10 atomic save | on main (`components/d2s/save_file.hpp`) |
| 11 dry-run cube | a read call into the cube rules (1.6) |
| 12 ladder runewords | a data mod: Runes.txt `server` (#876) |
| 13 vault | their fork |

## Open questions

- #855: reshape into 1.9, or keep as a stopgap?
- May a mod replace game.exe's own ids, or only add new ones? If it
  may, is each replacement a declared deviation?
- Several mods at once: load order, and two mods claiming the same id.
- game.exe clients in a modded d2d game: refuse them, or allow
  data-only mods and document the risk?
