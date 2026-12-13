// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of updater.hpp's functions; their notes are in the header.
#include "updater.hpp"

#include "config.hpp"
#include <selfupdate.hpp>

#include <QApplication>
#include <QByteArray>
#include <QCoreApplication>
#include <QCryptographicHash>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>
#include <QMessageBox>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QProcess>
#include <QProgressDialog>
#include <QStandardPaths>
#include <QStringList>
#include <QUrl>
#include <QWidget>

#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace {

namespace selfupdate = d2d::selfupdate;

// The folder this launcher's package was unpacked into, when it can update itself there, and how
// to start the launcher again once the new one is in.
struct Here {
    QString folder, restart;
    QStringList restart_args;
};

QString stage_of(const Here& here) { return QDir(here.folder).filePath(".d2d-update"); }

std::filesystem::path fs_path(const QString& path) { return std::filesystem::path(path.toStdU16String()); }

std::optional<Here> here() {
#if defined(Q_OS_ANDROID)
    return std::nullopt;
#else
    const QDir app(QCoreApplication::applicationDirPath());
#if defined(Q_OS_MACOS)
    // D2D.app/Contents/MacOS, d2d beside the launcher (a build tree's bundle is d2d-launcher.app).
    const QString bundle = QDir::cleanPath(app.filePath("../.."));
    if (QFileInfo(bundle).fileName() != "D2D.app" || !QFileInfo(app.filePath("d2d")).isExecutable()) return std::nullopt;
    return Here{ QFileInfo(bundle).absolutePath(), "/usr/bin/open", { "-n", bundle } };
#elif defined(Q_OS_WIN)
    if (!QFileInfo(app.filePath("d2d.exe")).isFile() || !QFileInfo(app.filePath("LICENSE")).isFile()) return std::nullopt;
    return Here{ app.absolutePath(), QCoreApplication::applicationFilePath(), {} };
#else
    // The tar.gz: d2d, its lib/ and LICENSE beside the launcher. An AppImage and the Flatpak update their own way.
    if (qEnvironmentVariableIsSet("APPIMAGE") || QFileInfo::exists("/.flatpak-info")) return std::nullopt;
    if (!QFileInfo(app.filePath("d2d")).isExecutable() || !QFileInfo(app.filePath("LICENSE")).isFile() || !QFileInfo(app.filePath("lib")).isDir())
        return std::nullopt;
    return Here{ app.absolutePath(), QCoreApplication::applicationFilePath(), {} };
#endif
#endif
}

bool run(const QString& program, const QStringList& args) {
    if (program.isEmpty()) return false;
    QProcess process;
    process.start(program, args);
    if (!process.waitForStarted(30'000)) return false;
    process.waitForFinished(600'000);
    return process.exitStatus() == QProcess::NormalExit && process.exitCode() == 0;
}

// The package's files into `into`, by the system's own tool: Windows' tar.exe (bsdtar, which reads
// zip), the Linux tar, or the .dmg mounted (hdiutil) and its D2D.app copied out (ditto).
bool unpack(const QString& package, const QString& into, [[maybe_unused]] const QString& stage) {
#if defined(Q_OS_WIN)
    const QString tar = QDir(qEnvironmentVariable("SystemRoot", "C:/Windows")).filePath("System32/tar.exe");
    return run(tar, { "-xf", package, "-C", into });
#elif defined(Q_OS_MACOS)
    const QString mount = QDir(stage).filePath("mount");
    if (!QDir().mkpath(mount)) return false;
    if (!run("/usr/bin/hdiutil", { "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mount, package })) return false;
    const bool copied = run("/usr/bin/ditto", { QDir(mount).filePath("D2D.app"), QDir(into).filePath("D2D.app") });
    static_cast<void>(run("/usr/bin/hdiutil", { "detach", mount }));   // a mount left behind goes at logout; the copy decides
    return copied;
#else
    return run(QStandardPaths::findExecutable("tar"), { "-xzf", package, "-C", into });
#endif
}

QString sha256_of(const QString& path) {
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) return {};
    QCryptographicHash hash(QCryptographicHash::Sha256);
    if (!hash.addData(&file)) return {};
    return QString::fromLatin1(hash.result().toHex());
}

std::vector<selfupdate::Asset> assets_of(const QJsonObject& release) {
    std::vector<selfupdate::Asset> assets;
    for (const QJsonValue& value : release.value("assets").toArray()) {
        const QJsonObject asset = value.toObject();
        auto& entry = assets.emplace_back();
        entry.name = asset.value("name").toString().toStdString();
        entry.url = asset.value("browser_download_url").toString().toStdString();
        entry.digest = asset.value("digest").toString().toStdString();
        entry.size = static_cast<std::int64_t>(asset.value("size").toDouble());
    }
    return assets;
}

}  // namespace

Updater::Updater(QWidget* window) : QObject(window), window_(window) {}

void Updater::clean_leftovers() {
    if (const auto install_at = here()) QDir(stage_of(*install_at)).removeRecursively();
}

void Updater::check() {
    const QString url = QString::fromUtf8(d2::kUpdateApiUrl);
    if (url.isEmpty()) return;
    auto* network = new QNetworkAccessManager(this);
    QNetworkRequest request{ QUrl(url) };
    request.setRawHeader("Accept", "application/vnd.github+json");
    request.setRawHeader("User-Agent", "d2d-launcher");
    auto* reply = network->get(request);
    connect(reply, &QNetworkReply::finished, this, [this, reply, network] {
        reply->deleteLater();
        network->deleteLater();
        if (reply->error() != QNetworkReply::NoError) {
            QMessageBox::warning(window_, tr("Check for updates"), tr("Couldn't reach GitHub: %1").arg(reply->errorString()));
            return;
        }
        on_release(reply->readAll());
    });
}

void Updater::on_release(const QByteArray& json) {
    const QJsonObject release = QJsonDocument::fromJson(json).object();
    const QString tag = release.value("tag_name").toString(), page = release.value("html_url").toString();
    const QString local = QString::fromUtf8(d2::kAppVersion);
    if (tag.isEmpty()) {
        QMessageBox::warning(window_, tr("Check for updates"), tr("GitHub's answer named no release."));
        return;
    }
    if (tag == local || local.startsWith(tag)) {
        QMessageBox::information(window_, tr("Check for updates"), tr("You have the latest, %1.").arg(local));
        return;
    }
    const auto assets = assets_of(release);
    const auto asset = selfupdate::pick_asset(assets, d2::kPackageSystem, d2::kPackageProcessor);
    const auto sha256 = asset ? selfupdate::sha256_hex(asset->digest) : std::nullopt;
    const auto install_at = here();
    QString why;
    if (!install_at) why = tr("This copy of D2D didn't come from the release package (an AppImage, the Flatpak and a distro's package update their own way).");
    else if (!asset) why = tr("The release has no package for this system.");
    else if (!sha256) why = tr("GitHub gave no SHA-256 for the package, so it can't be checked.");
    else if (!QFileInfo(install_at->folder).isWritable()) why = tr("D2D can't write to %1.").arg(install_at->folder);
    if (!why.isEmpty()) {
        if (QMessageBox::question(window_, tr("Update available"), tr("D2D %1 is out (you have %2).\n\n%3\n\nOpen the release page?").arg(tag, local, why))
            == QMessageBox::Yes)
            QDesktopServices::openUrl(QUrl(page));
        return;
    }
    const QString size = QString::number(double(asset->size) / (1024.0 * 1024.0), 'f', 1);
    if (QMessageBox::question(window_, tr("Update available"),
                              tr("D2D %1 is out (you have %2).\n\nDownload it (%3 MB) and replace D2D's files in %4? "
                                 "The launcher starts again when it's done; your saves and settings aren't touched.")
                                  .arg(tag, local, size, install_at->folder))
        != QMessageBox::Yes)
        return;
    download(*asset, QString::fromStdString(*sha256), tag);
}

void Updater::download(const d2d::selfupdate::Asset& asset, const QString& sha256, const QString& tag) {
    const auto install_at = here();
    if (!install_at) return;
    const QString stage = stage_of(*install_at);
    QDir(stage).removeRecursively();
    const QString package = QDir(stage).filePath(QString::fromStdString(asset.name));
    auto* file = new QFile(package, this);
    if (!QDir().mkpath(stage) || !file->open(QIODevice::WriteOnly)) {
        QMessageBox::warning(window_, tr("Update"), tr("Can't write %1.").arg(package));
        file->deleteLater();
        return;
    }
    auto* network = new QNetworkAccessManager(this);
    QNetworkRequest request{ QUrl(QString::fromStdString(asset.url)) };
    request.setRawHeader("User-Agent", "d2d-launcher");
    auto* reply = network->get(request);
    auto* progress = new QProgressDialog(tr("Downloading D2D %1...").arg(tag), tr("Cancel"), 0, 0, window_);
    progress->setWindowModality(Qt::WindowModal);
    progress->show();
    connect(reply, &QNetworkReply::downloadProgress, progress, [progress](qint64 got, qint64 total) {
        if (total > 0) { progress->setMaximum(1000); progress->setValue(int(got * 1000 / total)); }
    });
    connect(reply, &QIODevice::readyRead, file, [reply, file] { file->write(reply->readAll()); });
    connect(progress, &QProgressDialog::canceled, reply, &QNetworkReply::abort);
    connect(reply, &QNetworkReply::finished, this, [this, reply, network, file, progress, package, sha256, tag, stage] {
        file->write(reply->readAll());
        file->close();
        file->deleteLater();
        progress->close();
        progress->deleteLater();
        const bool fetched = reply->error() == QNetworkReply::NoError, canceled = reply->error() == QNetworkReply::OperationCanceledError;
        const QString error = reply->errorString();
        reply->deleteLater();
        network->deleteLater();
        if (!fetched) {
            QDir(stage).removeRecursively();
            if (!canceled) QMessageBox::warning(window_, tr("Update"), tr("The download failed: %1").arg(error));
            return;
        }
        if (sha256_of(package) != sha256) {
            QDir(stage).removeRecursively();
            QMessageBox::warning(window_, tr("Update"), tr("The download doesn't match GitHub's SHA-256; nothing was changed."));
            return;
        }
        install(package, tag);
    });
}

void Updater::install(const QString& package, const QString& tag) {
    const auto install_at = here();
    if (!install_at) return;
    const QString stage = stage_of(*install_at), unpacked = QDir(stage).filePath("unpacked");
    QProgressDialog busy(tr("Installing D2D %1...").arg(tag), QString(), 0, 0, window_);
    busy.setWindowModality(Qt::WindowModal);
    busy.show();
    QCoreApplication::processEvents();
    if (!QDir().mkpath(unpacked) || !unpack(package, unpacked, stage)) {
        busy.close();
        QDir(stage).removeRecursively();
        QMessageBox::warning(window_, tr("Update"), tr("Couldn't unpack %1; nothing was changed.").arg(QFileInfo(package).fileName()));
        return;
    }
    const auto root = selfupdate::package_root(fs_path(unpacked));
    const std::string why = selfupdate::swap_in(fs_path(install_at->folder), root, fs_path(QDir(stage).filePath("old")));
    busy.close();
    if (!why.empty()) {
        QMessageBox::warning(window_, tr("Update"), tr("Couldn't replace D2D's files, so they're as they were:\n%1").arg(QString::fromStdString(why)));
        return;
    }
    if (!QProcess::startDetached(install_at->restart, install_at->restart_args, install_at->folder)) {
        QMessageBox::information(window_, tr("Update"), tr("D2D %1 is in. Start the launcher again to use it.").arg(tag));
        return;
    }
    QApplication::quit();
}
