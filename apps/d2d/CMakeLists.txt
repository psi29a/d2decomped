# SPDX-License-Identifier: GPL-3.0-or-later
# d2d — the game binary. SDL3 windowing + streaming framebuffer texture;
# devctl + screenshot still wired to the same in-memory buffer.
find_package(SDL3 CONFIG REQUIRED GLOBAL)   # GLOBAL: tests/ link SDL3::SDL3 too (test_press_position)
# Sound: OpenAL (openal-soft), like ../thirdeye. cmake/FindOpenAL.cmake.
find_package(OpenAL REQUIRED)

# Crash reports: Sentry Native with its Crashpad handler, built here from
# source (-DD2D_SENTRY=ON: a release), or (the Flatpak) prebuilt as its own
# module, which flatpak-builder then caches between builds; that module
# installs the licenses itself.
set(D2D_SENTRY_PREFIX "" CACHE PATH
    "Use the static crashpad Sentry Native installed here instead of building it (Flatpak)")
if(D2D_GAME_ONLY OR NOT (D2D_SENTRY OR D2D_SENTRY_PREFIX))
    # d2d alone, or a development build: no Sentry, so no crashpad_handler beside it.
elseif(D2D_SENTRY_PREFIX)
    if(NOT D2D_FLATPAK)
        message(FATAL_ERROR "D2D_SENTRY_PREFIX is for the Flatpak: the packages ship crashpad_handler from this build")
    endif()
    find_package(sentry CONFIG REQUIRED PATHS "${D2D_SENTRY_PREFIX}" NO_DEFAULT_PATH)
    add_library(sentry ALIAS sentry::sentry)
else()
    set(SENTRY_BACKEND crashpad CACHE STRING "Sentry crash-reporting backend" FORCE)
    set(SENTRY_BUILD_SHARED_LIBS OFF CACHE BOOL "Build Sentry Native statically" FORCE)
    set(SENTRY_BUILD_TESTS OFF CACHE BOOL "Build Sentry Native tests" FORCE)
    set(SENTRY_BUILD_EXAMPLES OFF CACHE BOOL "Build Sentry Native examples" FORCE)
    set(SENTRY_BUILD_BENCHMARKS OFF CACHE BOOL "Build Sentry Native benchmarks" FORCE)
    set(SENTRY_ENABLE_INSTALL OFF CACHE BOOL "Install Sentry Native" FORCE)
    set(SENTRY_SCREENSHOT none CACHE STRING "Do not capture crash screenshots" FORCE)
    FetchContent_Declare(
        sentry_native
        GIT_REPOSITORY https://github.com/getsentry/sentry-native.git
        GIT_TAG        0.17.3
        GIT_SHALLOW    TRUE
        GIT_SUBMODULES external/crashpad external/third_party/lss
        GIT_SUBMODULES_RECURSE TRUE
    )
    FetchContent_MakeAvailable(sentry_native)

    # The project treats its own warnings as errors. Do not let that policy turn
    # warnings in the separately maintained Sentry/Crashpad sources into failures.
    function(d2d_allow_vendor_warnings directory)
        get_property(targets DIRECTORY "${directory}" PROPERTY BUILDSYSTEM_TARGETS)
        foreach(target IN LISTS targets)
            get_target_property(target_type ${target} TYPE)
            if(NOT target_type STREQUAL "INTERFACE_LIBRARY")
                # Nor the near/far guard: a force-included file of ours is new
                # in every fresh checkout, so CI's cached vendor objects would
                # always be older than it and compile again.
                get_target_property(options ${target} COMPILE_OPTIONS)
                if(options)
                    list(FILTER options EXCLUDE REGEX "no_near_far")
                    set_target_properties(${target} PROPERTIES COMPILE_OPTIONS "${options}")
                endif()
                if(MSVC)
                    target_compile_options(${target} PRIVATE
                        "$<$<COMPILE_LANGUAGE:C,CXX>:/WX->")
                else()
                    target_compile_options(${target} PRIVATE
                        "$<$<COMPILE_LANGUAGE:C,CXX>:-Wno-error>")
                endif()
            endif()
        endforeach()
        get_property(subdirectories DIRECTORY "${directory}" PROPERTY SUBDIRECTORIES)
        foreach(subdirectory IN LISTS subdirectories)
            d2d_allow_vendor_warnings("${subdirectory}")
        endforeach()
    endfunction()
    d2d_allow_vendor_warnings("${sentry_native_BINARY_DIR}")
    install(FILES "${sentry_native_SOURCE_DIR}/LICENSE"
        DESTINATION share/licenses/sentry-native)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/LICENSE"
        DESTINATION share/licenses/crashpad)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/mini_chromium/mini_chromium/LICENSE"
        DESTINATION share/licenses/mini-chromium)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/lss/lss/LICENSE"
        DESTINATION share/licenses/crashpad-lss)
    install(FILES "${sentry_native_SOURCE_DIR}/external/third_party/lss/LICENSE"
        DESTINATION share/licenses/sentry-lss)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/zlib/zlib/LICENSE"
        DESTINATION share/licenses/crashpad-zlib)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/cpp-httplib/cpp-httplib/LICENSE"
        DESTINATION share/licenses/cpp-httplib)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/getopt/LICENSE"
        DESTINATION share/licenses/crashpad-getopt)
    install(FILES "${sentry_native_SOURCE_DIR}/external/crashpad/third_party/mpack/LICENSE"
        DESTINATION share/licenses/crashpad-mpack)
    install(FILES "${sentry_native_SOURCE_DIR}/vendor/libunwind/COPYING"
        DESTINATION share/licenses/sentry-libunwind)
endif()

# Cinematics: FFmpeg decodes Bink (video.hpp); sound and music are WAVs,
# which SDL decodes. A distro's FFmpeg brings every codec and ~100 MB of
# codec libraries to ship, so by default a static Bink-only FFmpeg (LGPL)
# is built from source: ~25 s once, under 1 MB in d2d. -DD2D_BUNDLED_FFMPEG=OFF uses
# the system's through pkg-config. MSVC: off for now, its configure
# wants MSYS2; CI ships BtbN's DLLs there. MinGW cross builds use it.
if(MSVC)
    set(bundled_ffmpeg_default OFF)
else()
    set(bundled_ffmpeg_default ON)
endif()
option(D2D_BUNDLED_FFMPEG "Build a Bink-only FFmpeg from source" ${bundled_ffmpeg_default})
set(D2D_FFMPEG_VERSION "9.0.2" CACHE STRING "FFmpeg release (source build)")
set(D2D_FFMPEG_SHA256 "8c3850283eb25fa026482078a04051e0be17347b09ef81a0849bec15a96e002e"
    CACHE STRING "SHA-256 of ffmpeg-<D2D_FFMPEG_VERSION>.tar.xz")
set(D2D_FFMPEG_SOURCE_DIR "" CACHE PATH "Use this prepared FFmpeg source tree instead of downloading it")
# The Flatpak builds the same Bink-only FFmpeg as its own module (cached
# between builds) and links it from /app: its link order, not pkg-config's.
set(D2D_FFMPEG_PREFIX "" CACHE PATH "Use the Bink-only static FFmpeg already installed here")
if(D2D_BUNDLED_FFMPEG)
    if(D2D_FLATPAK AND NOT D2D_FFMPEG_PREFIX AND
       (NOT D2D_FFMPEG_SOURCE_DIR OR NOT EXISTS "${D2D_FFMPEG_SOURCE_DIR}/configure"))
        message(FATAL_ERROR
            "Flatpak builds must provide FFmpeg locally with -DD2D_FFMPEG_SOURCE_DIR=<source dir>")
    endif()
    # Only what Bink needs. No autodetect: nothing of the system's (zlib,
    # VideoToolbox, VAAPI...) creeps in. No protocols: video.hpp reads through
    # its own AVIOContext. No threads: Bink decodes on one. Not off: the safe
    # bitstream reader (bounds checks on the file's data). The intro decodes
    # bit for bit as with FFmpeg's defaults (every pixel and sample hashed).
    set(ffmpeg_options
        --disable-everything --disable-autodetect --disable-programs --disable-doc
        --disable-network --disable-avdevice --disable-avfilter
        --disable-faan --disable-iamf --disable-swscale-alpha
        --disable-pthreads --disable-runtime-cpudetect --disable-debug
        --enable-static --disable-shared --enable-pic
        --disable-x86asm   # no nasm needed; Bink at 640x480 is cheap in C
        --enable-demuxer=bink --enable-decoder=bink,binkaudio_rdft,binkaudio_dct)
    if(CMAKE_CROSSCOMPILING)   # MinGW for Win32, VitaSDK, devkitA64
        if(WIN32)
            set(ffmpeg_os mingw32)
        elseif(CMAKE_SYSTEM_NAME STREQUAL "Generic")
            set(ffmpeg_os none)
            # The last one wins: vita-elf-create refuses PIC's GOT relocations.
            list(APPEND ffmpeg_options --disable-pic)
        elseif(ANDROID)
            # The NDK's clang is one binary for every ABI: it wants the target.
            set(ffmpeg_os android)
            list(APPEND ffmpeg_options
                "--extra-cflags=--target=${CMAKE_C_COMPILER_TARGET}"
                "--extra-ldflags=--target=${CMAKE_C_COMPILER_TARGET}")
        elseif(NINTENDO_SWITCH)
            # devkitPro's own FFmpeg says horizon, a patch of theirs. Upstream
            # has none, so it gets libnx's flags from the toolchain (Switch.cmake)
            # and an empty sys/sysctl.h: libnx links sysctl() but has no header,
            # and libavutil/cpu.c calls it only where the header defines HW_NCPU.
            set(ffmpeg_os none)
            file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/nx-include/sys/sysctl.h" "")
            list(APPEND ffmpeg_options
                "--extra-cflags=${NX_ARCH_SETTINGS} ${NX_COMMON_FLAGS} -I${CMAKE_CURRENT_BINARY_DIR}/nx-include"
                "--extra-ldflags=${NX_ARCH_SETTINGS} ${NX_LINKER_FLAGS}"
                "--extra-libs=${NX_STANDARD_LIBRARIES}")
        else()
            string(TOLOWER "${CMAKE_SYSTEM_NAME}" ffmpeg_os)
        endif()
        list(APPEND ffmpeg_options --enable-cross-compile --target-os=${ffmpeg_os}
            --arch=${CMAKE_SYSTEM_PROCESSOR} --cc=${CMAKE_C_COMPILER} --ar=${CMAKE_AR}
            --nm=${CMAKE_NM} --ranlib=${CMAKE_RANLIB} --strip=${CMAKE_STRIP})
    endif()
    # Named for its version and options, and built only when that build isn't
    # already there: CI caches build/ffmpeg-* (most of the ~25 s is configure).
    string(SHA1 ffmpeg_key "${D2D_FFMPEG_VERSION};${ffmpeg_options}")
    string(SUBSTRING "${ffmpeg_key}" 0 12 ffmpeg_key)
    if(D2D_FFMPEG_PREFIX)
        set(ffmpeg_prefix "${D2D_FFMPEG_PREFIX}")
    else()
        set(ffmpeg_prefix "${CMAKE_BINARY_DIR}/ffmpeg-${ffmpeg_key}")
    endif()
    set(ffmpeg_build_dir "${ffmpeg_prefix}/build")
    if(D2D_FFMPEG_SOURCE_DIR)
        set(ffmpeg_source_dir "${D2D_FFMPEG_SOURCE_DIR}")
        set(ffmpeg_source_args
            SOURCE_DIR "${ffmpeg_source_dir}"
            DOWNLOAD_COMMAND ""
            UPDATE_COMMAND ""
            PATCH_COMMAND "")
    else()
        set(ffmpeg_source_dir "${ffmpeg_prefix}/src")
        set(ffmpeg_source_args
            SOURCE_DIR "${ffmpeg_source_dir}"
            # Debian's orig tarball is ffmpeg.org's, byte for byte (same SHA-256),
            # on a CDN that doesn't reset connections; ffmpeg.org once Debian
            # drops the version.
            URL "https://deb.debian.org/debian/pool/main/f/ffmpeg/ffmpeg_${D2D_FFMPEG_VERSION}.orig.tar.xz"
                "https://ffmpeg.org/releases/ffmpeg-${D2D_FFMPEG_VERSION}.tar.xz"
            URL_HASH "SHA256=${D2D_FFMPEG_SHA256}"
            DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
    endif()
    set(ffmpeg_archives "")
    foreach(lib avformat avcodec swscale swresample avutil)   # link order
        list(APPEND ffmpeg_archives "${ffmpeg_prefix}/lib/lib${lib}.a")
    endforeach()
    add_library(ffmpeg INTERFACE)
    if(D2D_FFMPEG_PREFIX)
        foreach(archive IN LISTS ffmpeg_archives)
            if(NOT EXISTS "${archive}")
                message(FATAL_ERROR "D2D_FFMPEG_PREFIX: no ${archive}")
            endif()
        endforeach()
    elseif(NOT EXISTS "${ffmpeg_prefix}/built")
        include(ExternalProject)
        cmake_host_system_information(RESULT cores QUERY NUMBER_OF_LOGICAL_CORES)
        ExternalProject_Add(ffmpeg_build
            ${ffmpeg_source_args}
            BINARY_DIR "${ffmpeg_build_dir}"
            CONFIGURE_COMMAND <SOURCE_DIR>/configure --prefix=${ffmpeg_prefix} ${ffmpeg_options}
            BUILD_COMMAND make -j${cores}
            INSTALL_COMMAND make install COMMAND ${CMAKE_COMMAND} -E touch "${ffmpeg_prefix}/built"
            BUILD_BYPRODUCTS ${ffmpeg_archives})
        add_dependencies(ffmpeg ffmpeg_build)
        file(MAKE_DIRECTORY "${ffmpeg_prefix}/include")   # exists before the build fills it
    endif()
    target_include_directories(ffmpeg SYSTEM INTERFACE "${ffmpeg_prefix}/include")
    target_link_libraries(ffmpeg INTERFACE ${ffmpeg_archives} $<$<PLATFORM_ID:Linux>:m>
        $<$<PLATFORM_ID:Windows>:bcrypt>)   # libavutil's random seed (MinGW)
    set(ffmpeg_target ffmpeg)
else()
    find_package(PkgConfig REQUIRED)
    pkg_check_modules(FFMPEG REQUIRED IMPORTED_TARGET libavformat libavcodec libavutil libswscale libswresample)
    set(ffmpeg_target PkgConfig::FFMPEG)
endif()

# The window/dock icon, as bytes SDL_LoadBMP_IO reads (any SDL3; PNG needs 3.4).
set(icon_bmp "${PROJECT_SOURCE_DIR}/assets/icon/d2d.bmp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${icon_bmp}")
file(READ "${icon_bmp}" icon_hex HEX)
string(REGEX REPLACE "(..)" "0x\\1," icon_bytes "${icon_hex}")
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/d2d_icon.hpp" CONTENT
    "#pragma once\n// generated from assets/icon/d2d.bmp\ninline constexpr unsigned char kIconBmp[] = {${icon_bytes}};\n")

# The log's preamble (main.cpp): git hash, branch, exact tag ("null" off
# one) and build date, restamped on each commit / checkout (the launcher's
# CONFIGURE_DEPENDS on .git/logs/HEAD). A CI checkout is a detached HEAD:
# the branch comes from GitHub's env then.
# The date is configure time (SOURCE_DATE_EPOCH honoured), not each
# rebuild's: a build-time stamp would relink d2d every build.
find_package(Git QUIET)
set(D2D_GIT_HASH "unknown")
set(D2D_GIT_BRANCH "unknown")
set(D2D_GIT_TAG "null")
if(GIT_FOUND)
    execute_process(COMMAND ${GIT_EXECUTABLE} rev-parse --short HEAD WORKING_DIRECTORY ${PROJECT_SOURCE_DIR}
        OUTPUT_VARIABLE git_hash OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    execute_process(COMMAND ${GIT_EXECUTABLE} rev-parse --abbrev-ref HEAD WORKING_DIRECTORY ${PROJECT_SOURCE_DIR}
        OUTPUT_VARIABLE git_branch OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    execute_process(COMMAND ${GIT_EXECUTABLE} describe --tags --exact-match WORKING_DIRECTORY ${PROJECT_SOURCE_DIR}
        OUTPUT_VARIABLE git_tag OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    if(git_branch STREQUAL "HEAD")
        if(DEFINED ENV{GITHUB_HEAD_REF} AND NOT "$ENV{GITHUB_HEAD_REF}" STREQUAL "")
            set(git_branch "$ENV{GITHUB_HEAD_REF}")
        elseif("$ENV{GITHUB_REF_TYPE}" STREQUAL "branch")   # a tag's job keeps "HEAD"
            set(git_branch "$ENV{GITHUB_REF_NAME}")
        endif()
    endif()
    if(git_hash)
        set(D2D_GIT_HASH "${git_hash}")
    endif()
    if(git_branch)
        set(D2D_GIT_BRANCH "${git_branch}")
    endif()
    if(git_tag)
        set(D2D_GIT_TAG "${git_tag}")
    endif()
endif()
string(TIMESTAMP D2D_BUILD_DATE "%Y-%m-%dT%H:%M:%SZ" UTC)
# @VAR@ substituted with ESCAPE_QUOTES: a ref name may hold a quote.
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/build_info.hpp" CONTENT
    "#pragma once\n// generated by apps/d2d/CMakeLists.txt\nnamespace d2d::build {\ninline constexpr auto kVersion = \"@D2D_VERSION@\";\ninline constexpr auto kGitHash = \"@D2D_GIT_HASH@\";\ninline constexpr auto kGitBranch = \"@D2D_GIT_BRANCH@\";\ninline constexpr auto kGitTag = \"@D2D_GIT_TAG@\";\ninline constexpr auto kDate = \"@D2D_BUILD_DATE@\";\n}\n"
    @ONLY ESCAPE_QUOTES)

# Android: SDL's Java activity loads the game as libmain.so (docs/android.md).
if(ANDROID)
    add_library(d2d SHARED)
    set_target_properties(d2d PROPERTIES OUTPUT_NAME main)
    # FFmpeg's NEON code reaches its tables without the GOT: bind them here.
    target_link_options(d2d PRIVATE -Wl,-Bsymbolic)
    target_link_libraries(d2d PRIVATE -llog -lOpenSLES)   # the static OpenAL Soft's own (log alone is our component)
else()
    add_executable(d2d)
    # Windows gives main 1 MB; main's and load_scene's frames come near it
    # (Sentry D2D-B): 16 MB, as Android's main thread (main.cpp).
    if(MSVC)
        target_link_options(d2d PRIVATE /STACK:16777216)
    elseif(WIN32)
        target_link_options(d2d PRIVATE -Wl,--stack,16777216)
    endif()
endif()
target_sources(d2d PRIVATE
    # One a line, in name order: a new file goes where it sorts. A subsystem
    # split over several files keeps them in its own directory (audio/, devctl/,
    # frontend/, input/ (touch/ in it), items/, panels/, render/, session/, skills/).
    common.cpp
    devctl/debug.cpp
    devctl/debug_fight.cpp
    devctl/debug_hero.cpp
    devctl/debug_level.cpp
    devctl/debug_net.cpp
    frontend/credits_rules.cpp
    frontend/edit_field.cpp
    frontend/finger_menus.cpp
    frontend/frontend.cpp
    frontend/lobby.cpp
    frontend/roster.cpp
    frontend/wide_select.cpp
    input/gamepad.cpp
    input/loot_chooser.cpp
    input/loot_radial.cpp
    input/pad_glyph.cpp
    input/pad_keyboard.cpp
    input/pad_snap.cpp
    input/pointer_events.cpp
    input/teleport_aim.cpp
    input/touch/bag.cpp
    input/touch/barter.cpp
    input/touch/buzz.cpp
    input/touch/controls.cpp
    input/touch/effects.cpp
    input/touch/fade.cpp
    input/touch/flick.cpp
    input/touch/gestures.cpp
    input/touch/help.cpp
    input/touch/input.cpp
    input/touch/keyboard.cpp
    input/touch/layout.cpp
    input/touch/loot_wheel.cpp
    input/touch/menus.cpp
    input/touch/pages.cpp
    input/touch/settings.cpp
    input/touch/sign.cpp
    input/touch/skill_list.cpp
    input/touch/strip.cpp
    input/touch/theme.cpp
    input/touch/trade.cpp
    input/touch/ui_sound.cpp
    items/cursor.cpp
    items/equip_choice.cpp
    items/item_compare.cpp
    items/items.cpp
    items/use_item.cpp
    load.cpp
    main.cpp
    netgame.cpp
    options.cpp
    panels/automap.cpp
    panels/automap_reveal.cpp
    panels/char_tooltips.cpp
    panels/controls.cpp
    panels/gamemenu.cpp
    panels/help.cpp
    panels/hireling.cpp
    panels/keyboard_view.cpp
    panels/pad_prompt.cpp
    panels/panels.cpp
    panels/party.cpp
    panels/scroll.cpp
    panels/store.cpp
    panels/store_selection.cpp
    render/canvas.cpp
    render/draw_list.cpp
    render/gpu_renderer.cpp
    render/gpu_screen.cpp
    render/hit_flash.cpp
    render/ingame.cpp
    render/item_glow.cpp
    render/object_frames.cpp
    render/perspective.cpp
    render/tile_blit.cpp
    render/world_view.cpp
    scene.cpp
    scene/render.cpp
    session/ambient.cpp
    session/controls.cpp
    session/corpse_select.cpp
    session/draw.cpp
    session/host_leap.cpp
    session/host_shows.cpp
    session/input.cpp
    session/item_reconcile.cpp
    session/lan.cpp
    session/loot.cpp
    session/monster_looks.cpp
    session/near_players.cpp
    session/net.cpp
    session/pad_panels.cpp
    session/pad_target.cpp
    session/preload.cpp
    session/roster_click.cpp
    session/setup.cpp
    session/skillpad.cpp
    session/staff_show.cpp
    session/touch.cpp
    session/touch_arrange.cpp
    session/touch_bag.cpp
    session/touch_bag_draw.cpp
    session/touch_barter.cpp
    session/touch_combat.cpp
    session/touch_controls.cpp
    session/touch_draw.cpp
    session/touch_effects.cpp
    session/touch_fight.cpp
    session/touch_fight_draw.cpp
    session/touch_help.cpp
    session/touch_hold.cpp
    session/touch_items.cpp
    session/touch_list.cpp
    session/touch_list_draw.cpp
    session/touch_pages.cpp
    session/touch_pages_draw.cpp
    session/touch_paint.cpp
    session/touch_pixels.cpp
    session/touch_points.cpp
    session/touch_round.cpp
    session/touch_shop.cpp
    session/touch_stone.cpp
    session/touch_tap.cpp
    session/touch_town.cpp
    session/touch_use.cpp
    session/touch_work.cpp
    session/unit_filing.cpp
    session/update.cpp
    session/use_item.cpp
    session/view.cpp
    session/walk.cpp
    session/waypoint_lit.cpp
    skills/point_plan.cpp
    skills/tree.cpp
    ui.cpp
    window.cpp
    $<$<PLATFORM_ID:Windows>:${PROJECT_SOURCE_DIR}/assets/icon/d2d.rc>)
# The source dir too: a file in a subdirectory (devctl/, session/) includes
# the client's headers by name, as the files here do.
target_include_directories(d2d PRIVATE "${CMAKE_CURRENT_BINARY_DIR}" "${CMAKE_CURRENT_SOURCE_DIR}")
# The version reaches main.cpp through build_info.hpp, not a define: a
# define changes every commit and misses ccache for all of d2d's sources.
target_link_libraries(d2d PRIVATE
    ${ffmpeg_target}   # first: its headers before a system FFmpeg's in /opt/homebrew/include
    game net mpq d2s rules drlg txt userdir cof compcode dc6 dcc ds1 dt1 font palette tbl devctl screenshot switches extras
    SDL3::SDL3 CLI11::CLI11 ${OPENAL_LIBRARY})
target_include_directories(d2d SYSTEM PRIVATE ${OPENAL_INCLUDE_DIR})
if(TARGET sentry)
    target_compile_definitions(d2d PRIVATE D2D_WITH_SENTRY)
    target_link_libraries(d2d PRIVATE sentry)
endif()
# start_sentry looks for the handler beside d2d; the packages put it there,
# this does for the build tree (sentry_init fails without it).
if(TARGET crashpad_handler)
    add_dependencies(d2d crashpad_handler)
    add_custom_command(TARGET d2d POST_BUILD COMMAND "${CMAKE_COMMAND}" -E copy_if_different
        "$<TARGET_FILE:crashpad_handler>" "$<TARGET_FILE_DIR:d2d>")
endif()
# PS Vita (VitaSDK): d2d as eboot.bin in d2d.vpk, in the extended-memory
# app mode (ATTRIBUTE2=12) that main.cpp's newlib heap counts on. Its
# bubble and LiveArea art: assets/icon/vita (console-icons.py).
if(VITA)
    include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)
    # std::thread and std::mutex: VitaSDK's specs link libpthread, whole, on -pthread.
    # __sce_headroom: VitaSDK's link script puts the data segment at the next 64 KiB
    # after the code, and vita-elf-create needs room there for the SCE module data
    # ("Cannot allocate N bytes for SCE data at end of segment 0; segment 1 overlaps"
    # when the code ends a few KiB short of the boundary). The headroom the script
    # adds before its ALIGN(0x10000) always leaves a further 64 KiB block.
    target_link_options(d2d PRIVATE -pthread "LINKER:--defsym=__sce_headroom=0x4000")
    set(VITA_MKSFOEX_FLAGS "-d ATTRIBUTE2=12")
    vita_create_self(eboot.bin d2d UNSAFE)
    set(D2D_VITA_ART "${PROJECT_SOURCE_DIR}/assets/icon/vita")
    vita_create_vpk(d2d.vpk DDEC00001 eboot.bin VERSION 01.00 NAME "d2d"
        FILE "${D2D_VITA_ART}/icon0.png" sce_sys/icon0.png
             "${D2D_VITA_ART}/bg.png" sce_sys/livearea/contents/bg.png
             "${D2D_VITA_ART}/startup.png" sce_sys/livearea/contents/startup.png
             "${D2D_VITA_ART}/template.xml" sce_sys/livearea/contents/template.xml)
endif()
# Nintendo Switch (devkitA64): d2d.nro for the homebrew menu (docs/switch.md),
# its icon assets/icon/switch.jpg (console-icons.py).
if(NINTENDO_SWITCH)
    nx_generate_nacp(d2d.nacp NAME "d2d" AUTHOR "D2: Decomped" VERSION "${D2D_VERSION}")
    nx_create_nro(d2d NACP d2d.nacp ICON "${PROJECT_SOURCE_DIR}/assets/icon/switch.jpg")
endif()
d2d_check_headers(d2d_headers SUBDIRS audio devctl frontend input input/touch items panels render session skills LINK
    ${ffmpeg_target}   # first: its headers before a system FFmpeg's in /opt/homebrew/include
    game net mpq d2s rules drlg txt userdir cof compcode dc6 dcc ds1 dt1 font palette tbl devctl screenshot switches extras
    SDL3::SDL3 CLI11::CLI11 ${OPENAL_LIBRARY})
if(TARGET d2d_headers)
    target_include_directories(d2d_headers SYSTEM PRIVATE ${OPENAL_INCLUDE_DIR})
endif()
