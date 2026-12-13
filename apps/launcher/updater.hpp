// SPDX-License-Identifier: GPL-3.0-or-later
// The launcher's "Check for updates": asked only when clicked, it reads the latest release and, where the
// launcher runs from its own package (the Windows zip, the Linux tar.gz, the macOS .dmg's D2D.app) in a
// folder it can write, downloads this build's package, checks it against GitHub's SHA-256, unpacks it
// with the system's own tool, swaps it into the folder and restarts. Anywhere else (an AppImage, the
// Flatpak, a distro package, Android) it offers the release page. docs/design/self-update.md.
#pragma once

#include <selfupdate.hpp>

#include <QObject>
#include <QString>

#include <optional>

class QWidget;

class Updater : public QObject {
    Q_OBJECT
public:
    explicit Updater(QWidget* window);
    void check();
    // What a finished update left (the old files, the download), gone at the next start.
    static void clean_leftovers();

private:
    void on_release(const QByteArray& json);
    void download(const d2d::selfupdate::Asset& asset, const QString& sha256, const QString& tag);
    void install(const QString& package, const QString& tag);
    QWidget* window_;
};
