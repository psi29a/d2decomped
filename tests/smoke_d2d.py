#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end smoke test: drive a headless d2d over devctl.

Usage: smoke_d2d.py <path-to-d2d>

Runs d2d on SDL's dummy driver with a throwaway $HOME (so the per-user
save/screenshot dirs are sandboxed), seeds two synthetic .d2s saves — or
copies every .d2s from $D2_SAVES_DIR when set — then clicks through
CharSelect -> InGame and pans left (the old infinite-loop direction).
Skips when the MPQ dir isn't reachable, like the other asset tests.
"""
import os, re, shutil, struct, subprocess, sys, tempfile, time

import devctl_client
import screen_pixels

d2d = sys.argv[1]
data = os.environ.get("D2_MPQ_DIR") or os.path.expanduser("~/Workspace/private/diablo2")
if not os.path.exists(os.path.join(data, "d2data.mpq")):
    print(f"SKIP: {data}/d2data.mpq not found")
    sys.exit(77)   # ctest's SKIP_RETURN_CODE (tests/CMakeLists.txt)

home = tempfile.mkdtemp(prefix="d2d_smoke_")
user, env = devctl_client.isolated(home)   # the user dir d2d uses, on every OS
saves = os.path.join(user, "save")
os.makedirs(saves)

def make_save(name, status, cls, level):
    b = bytearray(0x2FD)
    struct.pack_into("<III", b, 0, 0xAA55AA55, 96, len(b))
    devctl_client.tag_sections(b)
    b[0x14:0x14 + len(name)] = name.encode()
    b[0x24], b[0x28], b[0x2B] = status, cls, level
    path = os.path.join(saves, name + ".d2s")
    with open(path, "wb") as f:
        f.write(b)
    # Char select lists saves newest file time first (FUN_00438ad0): each
    # one made is a minute older than the last, so they list as written,
    # all before now, so a save the test writes later lists first.
    made = len(os.listdir(saves))
    stamp = int(time.time()) - 3600 - made * 60
    os.utime(path, (stamp, stamp))

real = os.environ.get("D2_SAVES_DIR")
if real:
    for f in os.listdir(real):
        if not f.endswith(".d2s"):
            continue
        with open(os.path.join(real, f), "rb") as save:
            status = save.read(0x25)[0x24:0x25]
        if status and status[0] & 0x0C == 0x0C:   # a dead hardcore one (status 0x24: 4 hardcore, 8 died) can't go in
            continue
        shutil.copy2(os.path.join(real, f), saves)   # its file time: the list's order, so slot 0 is the newest playable
    assert os.listdir(saves), f"{real}: no playable save (dead hardcore ones are skipped)"
else:
    make_save("Alpha", 0x24, 0, 10)   # hardcore expansion Amazon
    make_save("Beta",  0x20, 3, 20)   # expansion Paladin
    for i in range(3, 12):            # 12 saves total: 6 rows -> scrollbar
        make_save(f"Char{i:02}", 0x20, i % 7, i)
    make_save("Zed", 0x2C, 1, 30)     # a dead hardcore Sorceress, sorted last

# The 1.14d patch installer (D2_PATCH_INSTALLER) brings the town objects
# the stash step needs; without it that step is skipped.
patch = os.environ.get("D2_PATCH_INSTALLER")
if patch and os.path.exists(patch):
    with open(os.path.join(user, "d2d.cfg"), "w") as f:
        f.write(f"patch = {patch}\n")
        # The first-hire Hireling popup (FUN_004939b0) seen: else a save with
        # a live merc opens on that screen and it takes the stash click.
        f.write("popup_hireling = 1\n")
else:
    patch = None

sock_path = os.path.join(tempfile.gettempdir(), f"d2d_smoke_{os.getpid()}.sock")
env.pop("D2_MPQ_DIR", None)   # --data wins anyway; keep the env honest
# --scale 2: every click below is in 800x600 game pixels, so the whole run
# also checks window<->game coordinate conversion.
proc = subprocess.Popen([d2d, "--headless", "--seed", "3", "--data", data, "--devctl", sock_path,
                         "--start-screen", "charselect", "--scale", "2", "--toggle", "ladder_runewords=off"], env=env)

def cmd(line):
    # Replies end with a line starting "ok" (maybe "ok <payload>") or "err".
    with devctl_client.connect(sock_path, 5) as s:   # a stuck main loop fails fast
        s.sendall((line + "\n").encode())
        out = ""
        while not out.endswith("\n") or not out.rsplit("\n", 2)[-2].startswith(("ok", "err")):
            chunk = s.recv(4096)
            assert chunk, f"{line!r}: connection closed after {out!r}"
            out += chunk.decode()
    assert not out.rsplit("\n", 2)[-2].startswith("err"), f"{line!r} -> {out!r}"
    return out

def state():
    kv = dict(re.findall(r"(\w+)=(.*?)(?= \w+=|$)", cmd("state").split("\n")[0]))   # a name may hold a space
    print("state:", kv)
    return kv

def frame():
    return int(cmd("info").split("frame=")[1].split()[0])

def frames(n=6):
    # n frames actually drawn, not n/60 s: a slow frame (or a slow machine)
    # would otherwise leave input unprocessed when the assert looks.
    want = frame() + n
    deadline = time.time() + 10 + n / 10
    while frame() < want:
        assert time.time() < deadline, f"stuck waiting for frame {want}"
        time.sleep(0.005)

try:
    for _ in range(300):              # 30 s: a freshly linked binary's first start can be slow
        if os.path.exists(sock_path):
            break
        assert proc.poll() is None, "d2d exited during startup"
        time.sleep(0.1)
    frames(1)                         # the first frame: the screen is up

    st = state()
    assert st["screen"] == "charselect" and st["save"] == "0"   # LoD preselects 0
    n = int(st["saves"])
    assert n == (len([f for f in os.listdir(saves) if f.endswith(".d2s")]))

    # Scrolling: one step = one row = 2 saves, clamped to the last row.
    max_scroll = max(0, (n + 1) // 2 * 2 - 8)
    cmd("click 592 450")              # scrollbar down arrow
    frames()
    assert state()["scroll"] == str(min(2, max_scroll))
    cmd("wheel -10")                  # way past the end: clamps
    frames()
    assert state()["scroll"] == str(max_scroll)
    cmd("click 142 120")              # slot 0 while scrolled
    frames()
    assert state()["save"] == str(max_scroll)
    cmd("wheel 10")                   # back to the top
    frames()
    assert state()["scroll"] == "0"

    if max_scroll:
        cmd("click 142 120")          # reselect the first save after scrolling
        frames()
    # With no scrollbar the first save is still selected. Another click
    # within 500 ms would play it before the keyboard checks below.
    st = state()
    assert st["screen"] == "charselect" and st["save"] == "0"

    # Keyboard, as LoD: Left/Right stay in the row, Up/Down move a row,
    # End/Home jump and scroll to keep the pick visible.
    for key, want in (("Left", "0"), ("Right", "1"), ("Right", "1"), ("Down", "3"),
                      ("Up", "1"), ("Home", "0")):
        cmd(f"key {key}"); frames(3)
        assert state()["save"] == want, (key, state())
    if n > 8:
        cmd("key End"); frames(3)
        st = state()
        assert st["save"] == str(n - 1) and st["scroll"] == str(max_scroll)
        cmd("key Home"); frames(3)
        assert state()["save"] == "0" and state()["scroll"] == "0"

    # A dead hardcore character: OK shows game.exe's popup 0x14b8 and
    # stays (FUN_00439840); the popup's OK closes it.
    if not real:
        cmd("key End"); frames(3)
        assert state()["name"] == "Zed"
        cmd("click 690 555"); frames()
        assert state()["screen"] == "charselect", "a dead hardcore character went in"
        cmd("key Return"); frames()
        assert state()["screen"] == "charselect"
        cmd("key Home"); frames(3)

    cmd("click 690 555")              # OK -> InGame as that save
    frames()
    assert state()["screen"] == "ingame"
    # The town start is next to the stash (townE1 special tile 30/0):
    # hover the chest, click it -> stash (and inventory) open; Esc closes.
    if patch:
        # Town music: Levels.txt 1 -> SoundEnviron 1 -> Sounds.txt 4673.
        assert state()["music"] == "4673", "no town music"
        cmd("move 270 237"); frames(6)
        cmd("click 270 237"); frames(30)
        assert state()["stash"] == "1", "stash did not open"
        cmd("key Escape"); frames()
        st = state()
        assert st["stash"] == "0" and st["screen"] == "ingame"
        # Warriv (patrols near the start): click him -> walk over -> his
        # menu (name, talk, cancel); Esc closes it.
        def npc_at(name):
            for l in cmd("npcs").splitlines():
                p = l.split("\t")
                if p[0].endswith(name):
                    return int(p[1]), int(p[2])
        def walk_to(name, done, dy=40, tries=12):
            """Click `name` (a step its way when off screen: the edge may
            be a wall), wait for the walk to end; again (it may patrol)
            until done(state). A click the hero can't path from where it
            stands (a corner the town's wanderers left it at) is tried
            again a little to one side, then the other."""
            stuck = 0
            for _ in range(tries):
                x, y = npc_at(name)
                y -= dy
                f = min(1.0, 250 / max(abs(x - 400), 2 * abs(y - 292), 1))
                x, y = int(400 + (x - 400) * f), int(292 + (y - 292) * f)
                y += (0, 60, -60)[stuck % 3]
                before = state()["cam"]
                cmd(f"move {x} {y}"); frames(2); cmd(f"click {x} {y}"); frames(2)
                for _ in range(60):
                    st = state()
                    if done(st) or st["walking"] == "0":
                        break
                    frames(10)
                frames(6)
                if done(state()):
                    return
                stuck = stuck + 1 if state()["cam"] == before else 0
        walk_to("Warriv", lambda st: st["menu"] != "0")
        assert state()["menu"] in ("3", "4"), "Warriv's menu did not open"   # 4 with Go East (Andariel dead)
        # talk -> the talk submenu (talk, introduction, gossip, cancel);
        # introduction -> his speech scrolls; Esc ends it.
        def menu_line(text):
            for l in cmd("menu").splitlines():
                p = l.split("\t")
                if p[0].lower() == text:
                    return int(p[1]), int(p[2])
        # A line runs on the release, and it's the line under the mouse then; a
        # press on the box's title does nothing (FUN_004b73e0, FUN_004b72e0).
        lines = cmd("menu").splitlines()
        title_x, title_y = (int(value) for value in lines[0].split("\t")[1:])
        time.sleep(0.1); frames(2)                              # past the menu's first 80 ms
        cmd(f"click {title_x} {title_y}"); frames(6)
        assert cmd("menu").splitlines() == lines, "a click on the menu's title changed it"
        x, y = menu_line("talk")
        cmd(f"click {x} {y} down"); frames(6)
        assert cmd("menu").splitlines() == lines, "a line ran on the press"
        cmd(f"click {title_x} {title_y} up"); frames(6)
        assert cmd("menu").splitlines() == lines, "a release off every line ran one"
        cmd(f"click {title_x} {title_y} down"); frames(3); cmd(f"click {x} {y} up"); frames(6)
        assert menu_line("introduction"), "talk submenu did not open"   # 4 lines, more with quest topics
        x, y = menu_line("introduction")
        cmd(f"move {x} {y}"); frames(2); cmd(f"click {x} {y}"); frames(6)
        assert state()["speech"] != "0", "no speech"
        assert state()["voice"] != "0", "no voice (Sounds.txt / d2speech.mpq)"
        cmd("key Escape"); frames()
        st = state()
        assert st["speech"] == "0" and st["menu"] == "0" and st["screen"] == "ingame"
        frames(2)
        assert state()["voice"] == "0", "voice kept playing after the speech closed"
        # The town waypoint (OperateFn 23): walk to it -> the panel, Act I's
        # 9 rows (touching it activates the town's); Esc closes it.
        walk_to("Waypoint", lambda st: st["waypoint"] != "0", dy=20)
        assert state()["waypoint"] == "9", "waypoint panel did not open"
        cmd("key Escape"); frames()
        assert state()["waypoint"] == "0"

        # --- Town services and panels (synthetic saves: set the stage). ---
        def near(name):
            """Warp next to a town NPC, click it, wait for its menu."""
            cx, cy = (float(v) for v in state()["cam"].split(","))
            x, y = npc_at(name)
            u, v = (x - 400) / 80, (y - 292) / 40
            cmd(f"debug warp {cx + (u + v) / 2 + 1.2:.2f} {cy + (v - u) / 2 + 0.2:.2f}"); frames(6)
            for _ in range(3):
                x, y = npc_at(name)
                cmd(f"move {x} {y - 40}"); frames(2); cmd(f"click {x} {y - 40}"); frames(60)
                if state()["speech"] != "0": cmd("key Escape"); frames(6)       # a greeting: a click on its speaker doesn't cut it
                if state()["menu"] != "0":
                    return
            raise AssertionError(f"{name}'s menu did not open")
        def held_near(name):
            """From about 3.5 cells off, press on a town NPC, drag the mouse to
            the hero's far side and hold 8 frames: the hold doesn't drop the
            talk (LAB_00462b1d); wait for its menu. Up to four tries, each
            from another side."""
            for off_x, off_y in ((3.5, 0.2), (0.2, 3.5), (-3.5, 0.2), (-2.5, -2.5)):
                cx, cy = (float(v) for v in state()["cam"].split(","))
                x, y = npc_at(name)
                u, v = (x - 400) / 80, (y - 292) / 40
                cmd(f"debug warp {cx + (u + v) / 2 + off_x:.2f} {cy + (v - u) / 2 + off_y:.2f}"); frames(6)
                x, y = npc_at(name)
                cmd(f"move {x} {y - 40}"); frames(2); cmd(f"click {x} {y - 40} down"); frames(1)
                cmd(f"move {800 - x} {624 - y}"); frames(8); cmd(f"click {800 - x} {624 - y} up"); frames(120)
                if state()["menu"] != "0":
                    return
            raise AssertionError(f"a held click on {name} did not open the menu")
        def pick(text):
            x, y = menu_line(text)
            cmd(f"move {x} {y}"); frames(2); cmd(f"click {x} {y}"); frames(6)
        cmd("debug stat 12 30")                  # level 30: Kashya hires
        cmd("debug stat 15 1000000")             # a stash full of gold

        # Pathing: from the start to Charsi on foot, round the camp.
        walk_to("Charsi", lambda st: st["menu"] != "0")
        assert menu_line("trade/repair"), "didn't walk to Charsi"
        cmd("key Escape"); frames()

        held_near("Charsi")                      # she stands at the forge

        # What's drawn over what at a store (issue #1457): hover words go over the gold line, which game.exe draws
        # first (FUN_004886c0 keeps them, FUN_00503000 draws last), a refused buy's box over the close button.
        def shot(name):
            """The frame shown, as rows of pixels."""
            path = os.path.join(home, name + ".png")
            cmd(f"screenshot {path}")
            return screen_pixels.read(path)
        cmd("debug stat 14 0"); cmd("debug stat 15 123456789"); frames(2)
        pick("trade/repair"); frames(6)
        cmd("move 600 200"); frames(4)
        plain = shot("store")
        cmd("move 205 460"); frames(4)          # the Buy button, its words over the stash's number
        share = screen_pixels.changed(plain, shot("hover"), (180, 422, 222, 436), 150)
        assert share > 0.3, f"the gold line is drawn over the Buy button's words ({share:.0%} of it changed)"
        cmd("debug stat 15 0"); cmd("move 480 445"); frames(4)   # the box opens here, over the inventory's close
        plain = shot("inventory")
        cmd("cmd buy 0"); frames(10)            # the open tab's first item, with no gold
        assert state()["menu"] != "0", "the buy wasn't refused"
        share = screen_pixels.changed(plain, shot("refused"), (420, 448, 448, 474), 60)
        assert share > 0.5, f"the close button is drawn over the refused box ({share:.0%} of it changed)"
        cmd("key Escape"); frames()             # the box
        cmd("key Escape"); frames()             # the store
        assert state()["menu"] == "0" and state()["store"] == "-1", state()
        cmd("debug stat 15 1000000"); frames(2)

        # Gamble at Gheed: a rolled item lands in the inventory.
        cmd("debug clearinv"); frames(2)        # room for it, whatever the save carries
        near("Gheed")
        pick("gamble")
        n0 = int(state()["items"])
        cmd("move 110 137"); cmd("rclick 110 137"); frames(4)   # first stock cell
        assert int(state()["items"]) == n0 + 1, "gamble bought nothing"
        # The item cursor: pick it up, put it down again.
        at = [l for l in cmd("items").splitlines() if l.startswith("[") and "panel=1 " in l][-1]
        col, row = (int(v) for v in at.split("at=")[1].rstrip("]").split(","))
        w, h = (int(v) for v in at.split("size=")[1].split()[0].split("x"))
        gx, gy = 419 + 29 * col + 14, 315 + 29 * row + 14              # its top-left cell
        cx, cy = gx + (w - 1) * 29 // 2, gy + (h - 1) * 29 // 2        # held items drop by their centre
        cmd("key Escape"); frames()                             # closes the store and the inventory
        cmd("key i"); frames()
        cmd(f"move {gx} {gy}"); cmd(f"click {gx} {gy}"); frames(4)
        assert state()["held"] != "-", "didn't pick the item up"
        cmd(f"move {cx} {cy}"); cmd(f"click {cx} {cy}"); frames(4)   # back where it was: a real save's grid may be full
        assert state()["held"] == "-", "didn't put the item down"
        cmd("key i"); frames()

        # Akara's store opens on her own page, Misc (tab 3: FUN_00491940's page for class 0x94).
        near("Akara")
        pick("trade")
        assert state()["store_tab"] == "3", "Akara's store didn't open on her misc tab (tab 3)"
        # The mouse opens a tab with stock only (FUN_00491d20): not her empty armour.
        cmd("click 120 75"); frames(4)
        assert state()["store_tab"] == "3", "a click opened Akara's empty armour tab"
        cmd("click 200 75"); frames(4)
        assert state()["store_tab"] == "1", "a click didn't open Akara's weapons tab"
        cmd("click 360 75"); frames(4)
        assert state()["store_tab"] == "3", "a click didn't open Akara's misc tab again"
        # A right-click turns Sell off and buys nothing; with Buy on it buys, and off the
        # stock turns it off (FUN_00491ad0).
        cmd("debug clearinv"); frames(2)
        carried = int(state()["items"])
        cmd("click 265 460"); frames(4)
        assert state()["store_mode"] == "2", "the Sell button didn't toggle on"
        cmd("rclick 110 137"); frames(4)                      # her first stock cell
        assert state()["store_mode"] == "0" and int(state()["items"]) == carried, "a right-click with Sell on bought, or left it on"
        cmd("click 212 460"); frames(4); cmd("rclick 110 137"); frames(4)
        assert state()["store_mode"] == "1" and int(state()["items"]) == carried + 1, "a right-click with Buy on didn't buy, or turned it off"
        cmd("rclick 90 440"); frames(4)
        assert state()["store_mode"] == "0" and int(state()["items"]) == carried + 1, "a right-click off the stock left Buy on"
        # A pad in a store (a virtual SDL pad): the shoulders step the tabs,
        # the d-pad hops the cursor onto stock, X buys it, a held A sells your item.
        def press(button):
            cmd(f"pad {button} down"); frames(2); cmd(f"pad {button} up"); frames(2)
        def mouse_to(pixel_x, pixel_y):                        # a moved mouse doesn't take the screen from a pad in the game: a key does (F13, on nothing)
            cmd("key F13"); frames(2); cmd(f"move {pixel_x} {pixel_y}"); frames(2)
        press("rightshoulder")
        assert state()["store_tab"] == "1", "RB didn't step past the empty armour tab to Akara's staves"
        press("leftshoulder")
        assert state()["store_tab"] == "3", "LB didn't step back"
        press("rightshoulder")                                 # the staves again for the buy below
        n0 = int(state()["items"])
        mouse_to(90, 137)                                      # left of the stock grid
        press("dpright"); press("x"); frames(4)               # onto the first stock in the row; buy
        assert int(state()["items"]) == n0 + 1, "pad X didn't buy the stock it hopped to"
        at = [l for l in cmd("items").splitlines() if l.startswith("[") and "panel=1 " in l][-1]
        col, row = (int(v) for v in at.split("at=")[1].rstrip("]").split(","))
        mouse_to(419 + 29 * col + 14, 315 + 29 * row + 14)
        cmd("pad a down"); frames(2)                           # a sale is a held A (kHoldSellSeconds, 0.55 s)
        held_from = time.time()                                # timed from when the game has seen A down
        while time.time() - held_from < 1.0: frames(2)
        cmd("pad a up"); frames(4)
        assert int(state()["items"]) == n0, "a held pad A didn't sell the inventory item"
        assert state()["held"] == "-", "a held pad A picked the item up instead of selling it"
        press("b")
        assert state()["store"] == "-1", "pad B didn't leave the store"
        # An NPC's menu on a pad: the d-pad steps its lines, A picks one, B leaves.
        near("Akara")
        press("dpdown"); press("a"); frames(4)               # talk -> trade
        assert state()["store"] != "-1", "d-pad + A didn't pick Akara's trade line"
        press("b"); near("Akara")
        press("b")
        assert state()["menu"] == "0", "pad B didn't close Akara's menu"
        # In the field the pad hovers what Interact would use: the right stick
        # aims at Akara (up-left of the hero) without walking, its click talks.
        cmd("pad axis rightx -0.8"); cmd("pad axis righty -0.56"); frames(4)
        assert int(state()["hover"]) >= 0, "aiming at Akara didn't hover her"
        cmd("pad axis rightx 0"); cmd("pad axis righty 0"); frames(2)
        press("rightstick"); frames(30)
        assert state()["menu"] != "0", "the right stick's click on the hovered Akara didn't talk"
        press("b")
        # Configure Controls (Esc, Options, Configure Controls): Inventory's
        # first key to Y, Accept; <name>.key and default.key keep it (0x59).
        # Down: Right-hand Skill, over the gap to Character Screen, Inventory
        # (the click rows head the list: deviations.md improvement 15).
        cmd("key Escape"); frames(3); cmd("key Up"); cmd("key Up"); frames(2); cmd("key Return"); frames(3)
        cmd("key Up"); frames(2); cmd("key Return"); frames(5)
        for _ in range(3): cmd("key Down")
        cmd("key Return"); frames(2); cmd("key y"); frames(3)
        cmd("move 476 438"); frames(2); cmd("click 476 438"); frames(5)
        name = state()["name"]
        with open(os.path.join(saves, name + ".key"), "rb") as f:
            keyfile = f.read()
        inventory = [struct.unpack_from("<iHi", keyfile, 2 + 10 * i) for i in range(114) if struct.unpack_from("<i", keyfile, 2 + 10 * i)[0] == 1]
        assert (1, 0x59, 1) in inventory, f"Accept didn't keep Y on Inventory: {inventory}"
        assert os.path.getsize(os.path.join(saves, "default.key")) == 6 + 1140, "Accept didn't write default.key"
        # Its gamepad page: Inventory Screen takes the pad's View in panels
        # (the field's View stays the wheel's); Accept keeps it in d2d.cfg.
        cmd("key Escape"); frames(3); cmd("key Up"); cmd("key Up"); frames(2); cmd("key Return"); frames(3)
        cmd("key Up"); frames(2); cmd("key Return"); frames(5)
        cmd("move 631 438"); frames(2); cmd("click 631 438"); frames(3)
        for _ in range(20): cmd("key Down")                   # past 4 settings, 10 choices, 4 layouts (the gap skipped), 2 actions
        cmd("key Return"); frames(2); press("back"); frames(2)
        cmd("move 476 438"); frames(2); cmd("click 476 438"); frames(5)
        with open(os.path.join(user, "d2d.cfg")) as f:
            cfg = dict(line.split(" = ", 1) for line in f.read().splitlines() if " = " in line)
        assert cfg.get("pad_inventory") == "back" and cfg.get("pad_skill_picker") == "back", f"the pad page didn't keep View on Inventory: {cfg}"
        # Screen Shot (Print Screen): Screenshot000.png in the screenshots folder.
        cmd("key PrintScreen"); frames(3)
        assert os.path.exists(os.path.join(user, "screenshots", "Screenshot000.png")), "Print Screen wrote no screenshot"
        # The skill wheel on a pad: View held opens it (let go early it's the map) and View again is Done.
        cmd("pad back down")
        held_from = time.time()
        while time.time() - held_from < 0.8: frames(2)         # kHoldMenuSeconds, 0.45 s
        cmd("pad back up"); frames(2)
        assert state()["picker"] == "3", "View didn't open the skill wheel"
        press("back")
        assert state()["picker"] == "0", "View didn't close the skill wheel"
        # The weapon switch (expansion): W, then the pad's left trigger held and the right stick's click, trade
        # the hands (body slot 4) for the switch's (11) and back.
        def sword_slot():
            return [l for l in cmd("items").splitlines() if l.startswith("[ssd ")][0].split("slot=")[1].split()[0]
        cmd("debug equip ssd 4"); frames(2)
        wset = state()["wset"]
        cmd("key w"); frames(4)
        assert state()["wset"] != wset and sword_slot() == "11", "W didn't switch weapons"
        before_tap = state()["wset"]
        press("lefttrigger"); frames(2)
        assert state()["wset"] == before_tap, "the left trigger alone switched weapons"
        cmd("pad lefttrigger down"); frames(2); press("rightstick"); cmd("pad lefttrigger up"); frames(2)
        assert state()["wset"] == wset and sword_slot() == "4", "the left trigger and the right stick's click didn't switch back"

        # Hire at Kashya: the list, then a rogue follows.
        near("Kashya")
        pick("hire")
        rows = [l.split("\t") for l in cmd("menu").splitlines() if " - " in l]
        assert len(rows) == 7, f"hire list: {len(rows)} rows shown, not the list box's seven (ten offered)"
        cmd(f"move {rows[0][1]} {rows[0][2]}"); frames(2); cmd(f"click {rows[0][1]} {rows[0][2]}"); frames(6)
        assert state()["merc"].endswith(":RG"), "hired rogue missing"
        # The Hireling screen (O): its panel opens with a merc, Esc shuts it.
        cmd("key o"); frames(3)
        assert state()["hireling"] == "1", "O didn't open the Hireling screen"
        cmd("key Escape"); frames(2)
        assert state()["hireling"] == "0", "Esc didn't close the Hireling screen"

        # Cain once rescued: identify items.
        cmd("debug quest 4")
        cmd("debug unid"); frames(3)          # the World's items; the client's follow on its next tick
        assert state()["unid"] != "0"
        near("Deckard Cain")
        pick("identify items")
        assert state()["unid"] == "0", "Cain didn't identify"

        # Stat and skill points.
        cmd("debug statpts 2"); cmd("key c"); frames()
        s0 = int(state()["str"])
        cmd("move 217 155"); cmd("click 217 155"); frames(4)
        assert int(state()["str"]) == s0 + 1 and state()["statpts"] == "1", "stat point not spent"
        cmd("key c"); frames()
        cmd("debug skillpts 1"); cmd("key t"); frames()
        assert state()["tree"] != "0"
        cmd("key t"); frames()
    # Esc opens the game menu (FUN_0047e090) on Return to Game; Options ->
    # Sound Options, its Sound slider down a step and back (vol = val*100/20).
    cmd("key Escape"); frames()
    assert state()["gamemenu"] == "1:2", state()
    def keys(*names):
        for name in names:
            cmd("key " + name); frames(2)
    keys("Up", "Up", "Return")
    assert state()["gamemenu"] == "2:5", state()
    keys("Up", "Up", "Up", "Up", "Up", "Return")
    assert state()["gamemenu"] == "3:7", state()
    keys("Down", "Left")
    st = state()
    assert st["gamemenu"] == "3:1" and st["volume"] == "95,50", st
    keys("Right")
    assert state()["volume"] == "100,50", state()
    cmd("key Escape"); frames()                     # closes the menu
    assert state()["gamemenu"].startswith("0:") and state()["screen"] == "ingame"
    # Options -> D2D Options (deviations.md improvement 35) -> Controls: Walk with
    # W A S D on, then Gameplay's gold off, each kept in d2d.cfg alone and at once.
    def kept():
        with open(os.path.join(user, "d2d.cfg")) as config:
            return dict(line.strip().split(" = ", 1) for line in config if " = " in line)
    def running():                                  # wasd_move, autoloot, coloured_light, hit_flash, smooth_floors as the game uses them
        return state()["extras"]
    want = kept()                                   # what d2d.cfg holds: each switch may change its own keys alone
    def wrote(**keys_set):
        want.update(keys_set)
        return kept() == want
    assert not {"wasd_move", "autoloot"} & want.keys(), want
    assert running() == "0,1,0,0,0", running()
    assert state()["ladder"] == "0", state()        # --toggle's, which d2d.cfg's default doesn't undo
    cmd("key Escape"); frames()
    keys("Up", "Up", "Return", "Up", "Up", "Return")
    assert state()["gamemenu"] == "6:7", state()
    keys("Up", "Up", "Up", "Return")
    assert state()["gamemenu"] == "10:6", state()
    cmd("screenshot d2d_options.png")
    keys("Down", "Return")
    assert wrote(wasd_move="1"), (kept(), want)
    assert running() == "1,1,0,0,0", running()
    keys("Left")                                    # back off, as the later steps' keys want it
    assert wrote(wasd_move="0") and running() == "0,1,0,0,0", (kept(), running())
    keys("Up", "Return")                            # Previous, over the title: D2D Options again
    assert state()["gamemenu"] == "6:7", state()
    keys("Down", "Return")
    assert state()["gamemenu"] == "7:7", state()
    keys("Down", "Return")
    assert wrote(autoloot="0"), (kept(), want)
    assert running() == "0,0,0,0,0", running()
    keys("Return")
    assert wrote(autoloot="1") and running() == "0,1,0,0,0", (kept(), running())
    # Display's 3D graphics card look: its three parts switched and kept with it, Contrast and Perspective not written.
    look = ("look_3d", "coloured_light", "hit_flash", "smooth_floors")
    keys("Up", "Return", "Down", "Down", "Return")
    assert state()["gamemenu"] == "8:5", state()
    keys("Up", "Return")
    assert wrote(**dict.fromkeys(look, "1")), (kept(), want)
    assert running() == "0,1,1,1,1", running()
    keys("Return")
    assert wrote(**dict.fromkeys(look, "0")) and running() == "0,1,0,0,0", (kept(), running())
    # Window: Widescreen widens the world at once and its width can be pinned; each is kept alone. Window size is greyed
    # (the dummy display has room for 1x alone; --scale 2 is above), so Down passes it.
    def choices():                                  # touch_controls, fullscreen, scale, widescreen, view_width, scalemode, fps_cap, renderer, video
        return state()["choices"].split(",")
    first = choices()
    assert state()["view"] == "800x600" and first[2:7] == ["2", "0", "0", "pixelart", "0"], state()
    keys("Down", "Return", "Up", "Up", "Return")
    assert state()["gamemenu"] == "11:5", state()
    keys("Down", "Down", "Return")
    assert wrote(widescreen="1"), (kept(), want)
    assert state()["view"] == "1066x600", state()
    cmd("screenshot d2d_window_options.png")
    keys("Down", "Right")
    assert wrote(view_width="960") and state()["view"] == "960x600", (kept(), state()["view"])
    keys("Left", "Up", "Return")
    assert wrote(view_width="0", widescreen="0") and state()["view"] == "800x600", (kept(), state()["view"])
    # Picture: the scaling and the frame cap, there and back.
    keys("Up", "Up", "Return", "Up", "Return")
    assert state()["gamemenu"] == "12:5", state()
    keys("Down", "Right")
    assert wrote(scalemode="nearest"), (kept(), want)
    keys("Left", "Down", "Right")
    assert wrote(scalemode="pixelart", fps_cap="30"), (kept(), want)
    keys("Left")
    assert wrote(fps_cap="0") and choices() == first, (kept(), choices())
    cmd("key Escape"); frames()
    assert state()["gamemenu"].startswith("0:"), state()
    cmd("key Escape"); frames()
    keys("Up", "Return")                            # Save and Exit Game: back to the roster
    assert state()["screen"] == "charselect"
    cmd("click 142 120"); frames(2); cmd("click 142 120")   # double-click plays
    frames()
    st = state()
    assert st["screen"] == "ingame"
    if not real:
        assert st["class"] == "3" and st["name"] == "Alpha" and st["hardcore"] == "1"

    cam0 = st["cam"]
    cmd("click 2 300")                # mouse at left edge -> pan left
    frames(60)
    st = state()                      # still answering = main loop not stuck
    assert st["cam"] != cam0, "camera did not pan left"

    cmd("screenshot ingame.png")      # relative -> <user>/screenshots/
    assert os.path.getsize(os.path.join(user, "screenshots", "ingame.png")) > 0

    # The skill bar: a click on the right button opens its picker, Esc
    # closes it (the synthetic save's skills are Attack).
    st = state()
    if not real:
        assert st["lskill"] == "0" and st["rskill"] == "0", st
    assert st["picker"] == "0", st
    cmd("click 659 580"); frames()
    assert state()["picker"] == "2"
    cmd("key Escape"); frames()
    assert state()["picker"] == "0" and state()["screen"] == "ingame"

    # The synthetic saves have no stats section (life 0/0, level 0): the
    # first blow outside is a hardcore death, and a dead player's attack
    # never lands (#652); a level-0 save doesn't keep its gold. Only the
    # patch steps above set a level, so give it one and life here.
    if not real:
        if state()["level"] == "0":
            cmd("debug stat 12 10")                                       # the save header's level
        cmd("debug stat 7 256000"); cmd("debug stat 6 256000"); frames(2)   # max life, life: 1000 (<<8)
        assert state()["life"] == "1000/1000" and state()["level"] != "0", state()

    # Leaving camp (default map seed 3: the Blood Moor east of the town,
    # townE1): from the west end of the town's bridge (row 16), walk east
    # across it into the Blood Moor; its west edge leads back. On normal:
    # the first real save (the last played) may be a Hell character whose
    # merc and self die to the Fallen before the attack below lands.
    cmd("debug difficulty 0"); frames(6)
    lv = cmd("debug level").split()
    assert lv[1] == "1", lv
    cmd("debug warp 44.5 16.5"); frames(6)
    # Until it crosses (a camp NPC patrolling the bridge can hold it up).
    # Clicks ~15 subtiles off: game.exe's player path searches round what's
    # in the way only that close (path type 7); further, it stops at it.
    for _ in range(40):
        cmd("move 620 400"); cmd("click 620 400"); frames(30)
        lv = cmd("debug level").split()
        if lv[1] == "2":
            break
    assert lv[1] == "2" and lv[4:6] == ["96", "56"], f"didn't walk out of camp: {lv}"
    # Through the protocol alone (`cmd`: what a remote client sends the
    # World): walk a room east (the rooms by the camp are left empty, and
    # seed 3's first ones in roll none).
    x0, y0 = float(lv[2]), float(lv[3])
    cmd(f"cmd move {x0 + 8:.1f} {y0:.1f}"); frames(90)
    assert float(cmd("debug level").split()[2]) > x0 + 1, "cmd move didn't walk"
    # The Blood Moor's monsters so far (its rooms populate as they come
    # into play round the player), alive and at full life. The first ones
    # come up as the walk ends (~120 frames on), a loaded host later still.
    for _ in range(10):
        mons = [m.split("\t") for m in cmd("monsters").splitlines()[:-1]]
        if mons:
            break
        frames(30)
    assert mons and {m[0] for m in mons} <= {"zombie1", "fallen1", "quillrat1"}, mons[:3]
    assert all(m[5].split("/")[0] == m[5].split("/")[1] for m in mons)
    # Attack a monster until it's hurt.
    m = min(mons, key=lambda m: (float(m[1]) - x0) ** 2 + (float(m[2]) - y0) ** 2)
    uid = m[-2].lstrip("#")                                         # then the sequence row drawn
    cmd(f"debug warp {float(m[1]) - 1:.2f} {float(m[2]):.2f}"); frames(6)
    for _ in range(40):
        cur = next(r.split("\t") for r in cmd("monsters").splitlines()[:-1] if r.split("\t")[-2] == "#" + uid)
        if cur[5].split("/")[0] != cur[5].split("/")[1]:
            break
        cmd(f"cmd skill 0 {cur[1]} {cur[2]} {uid} 1"); frames(20)
    assert cur[5].split("/")[0] != cur[5].split("/")[1], f"cmd skill didn't hurt {cur}; the player: {cmd('state').splitlines()[0]}; {cmd('debug level')}"
    lv = cmd("debug level").split()
    cmd(f"debug warp -0.2 {lv[3]}"); frames(6)
    assert cmd("debug level").split()[1] == "1"

    # Waypoint travel (C->S 0x49): Cold Plains' waypoint (index 1) active,
    # the town's sends the player to it once 10 s have passed since the
    # last level change; they arrive beside it.
    # Standing out the 10 s by the Cold Plains' waypoint, its monsters may
    # walk up and strike, as game.exe's would (a real save may be a low
    # level one); clear the ones in play on arrival (the player stands still,
    # so no more rooms populate).
    cmd("debug wp 1")
    # The control channel returns the localized object name. The zhTW
    # installation (language 9) calls the waypoint 小站 in both levels.
    def waypoint_row(names):
        rows = [line.split("\t") for line in cmd("npcs").splitlines()[:-1]]
        matches = [row for row in rows if row[0] in names]
        assert len(matches) == 1, f"expected one waypoint, found {matches}"
        return matches[0]

    wp = waypoint_row(("Waypoint", "小站"))
    for _ in range(180):
        cmd(f"cmd waypoint {wp[4]} 3"); frames(5)
        lv = cmd("debug level").split()
        if lv[1] == "3":
            break
    assert lv[1] == "3", f"waypoint travel didn't reach the Cold Plains: {lv}"
    cmd("debug kill"); frames(2)
    assert not [m for m in cmd("monsters").splitlines()[:-1] if m.split("\t")[6] not in ("DT", "DD")], "debug kill left the Cold Plains' monsters"
    there = waypoint_row((wp[0],))
    assert abs(float(there[5]) - float(lv[2])) < 3 and abs(float(there[6]) - float(lv[3])) < 3, (there, lv)
    for _ in range(30):
        cmd(f"cmd waypoint {there[4]} 1"); frames(30)
        if cmd("debug level").split()[1] == "1":
            break
    assert cmd("debug level").split()[1] == "1", "waypoint travel back to camp failed"

    # Saving (character_store.hpp): gold set, saved, out to the roster and
    # back in; the gold is still there, the original kept as .d2s.bak.
    name = state()["name"]
    cmd("debug stat 14 777"); frames(2)
    cmd("save")
    for _ in range(6):
        if state()["screen"] == "charselect":
            break
        if not state()["gamemenu"].startswith("0:"):
            cmd("key Up"); frames(2); cmd("key Return"); frames(6)   # Save and Exit Game
        else:
            cmd("key Escape"); frames(6)
    st = state()
    assert st["screen"] == "charselect" and st["save"] == "0", st
    assert os.path.exists(os.path.join(saves, name + ".d2s.bak")), "no backup of the original save"
    cmd("click 690 555"); frames(10)
    st = state()
    assert st["screen"] == "ingame" and st["name"] == name and st["gold"] == "777", st

    cmd("quit")
    assert proc.wait(timeout=10) == 0

    # A new character (the char-create screen, CharStats.txt's start): made
    # and saved at once; it enters at level 1 and its file is there.
    proc = subprocess.Popen([d2d, "--headless", "--seed", "3", "--data", data, "--devctl", sock_path, "--start-screen", "charcreate",
                             "--start-class", "1", "--start-name", "Newbie", "--scale", "2"], env=env)
    for _ in range(300):              # 30 s: a freshly linked binary's first start can be slow
        if os.path.exists(sock_path):
            break
        time.sleep(0.1)
    frames(1)
    cmd("click 326 532"); frames(2)           # Expansion Character off (box 0xD4): a classic character
    cmd("click 690 555"); frames(10)          # OK
    st = state()
    assert st["screen"] == "ingame" and st["name"] == "Newbie" and st["level"] == "1", st
    assert os.path.getsize(os.path.join(saves, "Newbie.d2s")) > 0x2FD
    with open(os.path.join(saves, "Newbie.d2s"), "rb") as save:
        assert save.read()[0x24] & 0x20 == 0, "Expansion Character unticked, yet an expansion save"

    # The camp's river, down its east side: its sound objects (0x41) made with the rows as their rooms come up,
    # each looping riverloop (Sounds.txt 2599) while in sight.
    cmd("debug warp 46 20"); frames(30)
    sounds = [line.split("\t") for line in cmd("debug rivers").splitlines() if line.startswith("sound")]
    assert sounds, "no river sound objects by the camp's river"
    assert all(row[3] == row[4] for row in sounds), f"a river sound's loop wanted out of sight, or not in it: {sounds}"
    assert any(row[3] == "1" for row in sounds), f"no river sound in sight: {sounds}"
    cmd("quit")
    assert proc.wait(timeout=10) == 0
    print("OK")
finally:
    if proc.poll() is None:
        proc.kill()
    shutil.rmtree(home, ignore_errors=True)
    if os.path.exists(sock_path):
        os.remove(sock_path)
