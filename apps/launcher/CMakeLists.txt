# SPDX-License-Identifier: GPL-3.0-or-later
# Qt6 launcher app. Handles installation (from ISOs and/or an existing D2
# folder) today; will handle profile selection + game launch once the engine
# can run. find_package picks up Homebrew qt6, Ubuntu qt6-base-dev, and the
# official Qt SDK on Windows.

find_package(Qt6 6.5 COMPONENTS Widgets Network REQUIRED)

set(CMAKE_AUTOMOC ON)

# The latest release, asked only when the user clicks "Check for updates"
# (updater.cpp); empty: no such button.
set(D2LAUNCHER_UPDATE_URL "https://api.github.com/repos/psi29a/d2decomped/releases/latest" CACHE STRING
    "URL returning a GitHub release's JSON (tag_name, html_url, assets) for Check for updates")
set(D2_PATCH_URL "" CACHE STRING
    "Optional URL to fetch a Blizzard patch installer from")
set(D2D_SENTRY_DSN
    "https://f1260fbca28bc7dbe3d72401699586dc@o4512265415098368.ingest.de.sentry.io/4512265453240400"
    CACHE STRING "Public Sentry client DSN")
# The launcher offers crash reports only when d2d is built with them (an empty
# DSN greys the box out): a release, or the Flatpak's prebuilt Sentry.
set(d2d_sentry_dsn "")
if(D2D_SENTRY OR D2D_SENTRY_PREFIX)
    set(d2d_sentry_dsn "${D2D_SENTRY_DSN}")
endif()

configure_file(config.hpp.in ${CMAKE_CURRENT_BINARY_DIR}/config.hpp @ONLY)

set(icon_dir "${PROJECT_SOURCE_DIR}/assets/icon")
set_source_files_properties("${icon_dir}/d2d.icns" PROPERTIES MACOSX_PACKAGE_LOCATION Resources)
if(ANDROID)   # Qt's shared library, libd2d-launcher_arm64-v8a.so, that QtActivity loads
    qt_add_executable(d2d-launcher main.cpp updater.cpp updater.hpp)
    # Its images are PNG (built into QtGui) and it fetches nothing over TLS: the
    # APK carries only the platform and style plugins (and so no QtSvg).
    qt_import_plugins(d2d-launcher EXCLUDE_BY_TYPE imageformats iconengines tls networkinformation
        EXCLUDE Qt6::QOffscreenIntegrationPlugin)
else()
    add_executable(d2d-launcher WIN32 MACOSX_BUNDLE
        main.cpp
        updater.cpp
        updater.hpp
        "${icon_dir}/d2d.icns"
        $<$<PLATFORM_ID:Windows>:${icon_dir}/d2d.rc>
    )
endif()
set_target_properties(d2d-launcher PROPERTIES MACOSX_BUNDLE_ICON_FILE d2d.icns)
qt_add_resources(d2d-launcher icon PREFIX "/" BASE "${icon_dir}" FILES "${icon_dir}/d2d.png" "${icon_dir}/hero.png"
    "${icon_dir}/steam-capsule.png" "${icon_dir}/steam-wide.png" "${icon_dir}/steam-hero.png" "${icon_dir}/steam-logo.png")

target_include_directories(d2d-launcher PRIVATE ${CMAKE_CURRENT_BINARY_DIR})
# Qt defines UNICODE on Windows, which makes StormLib.h's TCHAR wchar_t here
# alone: mpq.hpp then hands SFileOpenArchive a wide path that StormLib (built
# ANSI, like every other includer) reads as "C", and every MPQ the launcher
# opens fails (patch pickers, Verify).
if(WIN32 AND NOT ANDROID)
    qt_disable_unicode_defines(d2d-launcher)
endif()

target_link_libraries(d2d-launcher PRIVATE
    Qt6::Widgets
    Qt6::Network
    iso9660
    mpq
    install_detect
    selfupdate
    userdir
    steam_shortcuts
    extras
)
