// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp launcher — see docs/PLAN.md.

#include "config.hpp"
#include "updater.hpp"
#include <extras.hpp>
#include <install.hpp>
#include <iso9660.hpp>
#include <mpq.hpp>
#include <steam_shortcuts.hpp>
#include <userdir.hpp>

#include <QAbstractButton>
#include <QApplication>
#include <QCheckBox>
#include <QComboBox>
#include <QCoreApplication>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QFrame>
#include <QGroupBox>
#include <QGuiApplication>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QMessageBox>
#include <QMetaObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPainter>
#include <QPixmap>
#include <QPointer>
#include <QProcess>
#include <QProcessEnvironment>
#include <QProgressBar>
#include <QProgressDialog>
#include <QPushButton>
#include <QScreen>
#include <QScrollArea>
#include <QSettings>
#include <QSpinBox>
#include <QStandardItemModel>
#include <QStandardPaths>
#include <QStyle>
#include <QThreadPool>
#include <QUrl>
#include <QVBoxLayout>
#include <QWheelEvent>
#include <QWizard>
#include <QWizardPage>
#ifdef Q_OS_ANDROID
#include <QDirIterator>
#include <QEventLoop>
#include <QJniEnvironment>
#include <QJniObject>
#include <QPalette>
#include <QTimer>
#include <QtCore/qcoreapplication_platform.h>
#endif

#include <algorithm>
#include <atomic>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
static std::string mpq_target(std::string_view basename) {
    std::string upper(basename);
    for (auto& letter : upper) letter = static_cast<char>(std::toupper(letter));
    if (upper.size() > 4 && upper.starts_with("D2") &&
        upper.ends_with(".MPQ")) {
        std::string lower(basename);
        for (auto& letter : lower) letter = static_cast<char>(std::tolower(letter));
        return lower;
    }
    return {};
}

static std::string runtime_target(std::string_view basename) {
    std::string upper(basename);
    for (auto& letter : upper) letter = static_cast<char>(std::toupper(letter));
    static constexpr std::string_view kBins[] = {
        "GAME.EXE", "DIABLO II.EXE",
        "D2CLIENT.DLL", "D2COMMON.DLL", "D2GAME.DLL", "D2GFX.DLL",
        "D2LANG.DLL",   "D2LAUNCH.DLL", "D2MCPCLIENT.DLL",
        "D2MULTI.DLL",  "D2NET.DLL",    "D2SERVER.DLL",
        "D2SOUND.DLL",  "D2WIN.DLL",
        "BNCLIENT.DLL", "FOG.DLL",      "STORM.DLL",  "IJL11.DLL",
        "BINKW32.DLL",  "SMACKW32.DLL",
    };
    for (auto binary : kBins) if (upper == binary) {
        std::string lower(basename);
        for (auto& letter : lower) letter = static_cast<char>(std::tolower(letter));
        return "bin/" + lower;
    }
    return {};
}

static std::string dest_target(std::string_view basename) {
    if (auto target = mpq_target(basename);     !target.empty()) return target;
    if (auto target = runtime_target(basename); !target.empty()) return target;
    return {};
}

static std::string path_basename(const std::string& path) {
    const auto slash = path.find_last_of("/\\");
    return slash == std::string::npos ? path : path.substr(slash + 1);
}

static bool is_iso_path(const QString& path) {
    return QFileInfo(path).suffix().compare("iso", Qt::CaseInsensitive) == 0;
}

// One file an install writes, `out_name` under its folder: an entry of an
// ISO (`reader`) or a file on disk (`local`).
struct InstallJob {
    std::string out_name;
    std::uint64_t size{};
    std::shared_ptr<iso9660::Reader> reader;
    iso9660::Entry entry;
    std::filesystem::path local;
};

// Every file of the ISO at `iso` that dest_target names.
static void collect_from_iso(const std::filesystem::path& iso, std::vector<InstallJob>& out) {
    auto opened = iso9660::Reader::open(iso);
    if (!opened) return;
    auto reader = std::make_shared<iso9660::Reader>(std::move(*opened));
    for (const auto& entry : reader->entries()) {
        if (entry.directory) continue;
        auto name = dest_target(path_basename(entry.path));
        if (name.empty()) continue;
        out.push_back({std::move(name), entry.size, reader, entry, {}});
    }
}

// False: the file couldn't be read or written whole (a truncated ISO, a full disk). It's written to a
// sibling and renamed over `out` once whole, so a failed copy leaves what was there; the sibling is removed.
static bool copy_one(const InstallJob& job, const std::filesystem::path& out) {
    std::error_code error;
    std::filesystem::create_directories(out.parent_path(), error);
    auto partial = out;
    partial += ".part";
    bool written = false;
    if (job.reader) {
        std::vector<std::byte> bytes(job.entry.size);
        const bool read = job.entry.size == 0 || job.reader->read(job.entry.lba, job.entry.size, bytes.data());   // short: not written
        if (read) {
            std::ofstream file(partial, std::ios::binary);
            file.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
            file.close();
            written = bytes.size() == job.size && file.good();
        }
    } else {
        written = std::filesystem::copy_file(job.local, partial, std::filesystem::copy_options::overwrite_existing, error) && !error;
    }
    if (written) {
        std::filesystem::rename(partial, out, error);
        written = !error;
    }
    if (!written) std::filesystem::remove(partial, error);
    return written;
}

static QString default_dest() {
    auto base = QStandardPaths::writableLocation(
        QStandardPaths::AppLocalDataLocation);
    if (base.isEmpty()) base = QDir::homePath();
    return base + "/game";
}

static std::filesystem::path to_path(const QString& text) {
    return std::filesystem::path(text.toStdU16String());
}

static QString from_path(const std::filesystem::path& path) {
    return QString::fromStdU16String(path.u16string());
}

// The install at `dir`, if it holds classic D2 or D2R (install::classify).
static std::optional<d2d::install::Install> classify_dir(const QString& dir, const std::string& source = "manual") {
    if (dir.isEmpty()) return std::nullopt;
    return d2d::install::classify(to_path(dir), source);
}

// What Browse was pointed at, as the folder to classify: a folder,
// Game.exe, or "Diablo II.app" (MPQs inside the bundle or beside it).
static QString normalize_pick(const QString& picked) {
    const QFileInfo info(picked);
    if (info.suffix().compare("app", Qt::CaseInsensitive) == 0) {
        const QString resources = info.absoluteFilePath() + "/Contents/Resources";
        return classify_dir(resources) ? resources : info.absolutePath();
    }
    return info.isFile() ? info.absolutePath() : info.absoluteFilePath();
}

// Steam sets this for games started from Gaming Mode / Big Picture.
#ifndef Q_OS_ANDROID
static bool steam_gamepad_ui() { return qEnvironmentVariableIsSet("SteamGamepadUI"); }
#endif

#ifdef Q_OS_ANDROID
// d2d's user dir there, and the MPQs' folder (docs/android.md): the app's own
// external folder, what SDL_GetAndroidExternalStoragePath() gives d2d.
static QString android_files_dir() {
    const QJniObject context = QNativeInterface::QAndroidApplication::context();
    const QJniObject dir = context.callObjectMethod("getExternalFilesDir", "(Ljava/lang/String;)Ljava/io/File;",
                                                    static_cast<jobject>(nullptr));
    QJniEnvironment().checkAndClearExceptions();
    return dir.isValid() ? dir.callObjectMethod("getAbsolutePath", "()Ljava/lang/String;").toString() : QString{};
}
#endif

static QFileDialog::Options macos_dlg_opts() {
#ifdef Q_OS_MACOS
    return QFileDialog::DontUseNativeDialog;
#else
    return QFileDialog::Options{};
#endif
}

// ===========================================================================
// Wizard pages
// ===========================================================================

// ---------------------------------------------------------------------------
// Page 1: sources (ISOs and/or folders).
// ---------------------------------------------------------------------------
class SourcePage : public QWizardPage {
public:
    SourcePage() {
        setTitle(tr("Where is your Diablo II?"));
        setSubTitle(tr(
            "Add the four CD ISO files, a folder holding those ISOs, or an "
            "existing D2 install (GOG, Battle.net Classic, prior install). "
            "Any mix works. Every D2*.MPQ found gets installed."));

        list_ = new QListWidget(this);
        auto* add_isos = new QPushButton(tr("Add ISO files..."), this);
        auto* add_dir  = new QPushButton(tr("Add folder..."), this);
        auto* remove   = new QPushButton(tr("Remove selected"), this);

        connect(add_isos, &QPushButton::clicked, this, [this] {
            QFileDialog dlg(this, tr("Select ISO files"), last_dir(),
                            tr("ISO images (*.iso *.ISO);;All files (*)"));
            dlg.setFileMode(QFileDialog::ExistingFiles);
            dlg.setOptions(macos_dlg_opts());
            if (dlg.exec() != QDialog::Accepted) return;
            for (const auto& file : dlg.selectedFiles()) {
                add_unique(file);
                remember_dir(QFileInfo(file).absolutePath());
            }
        });
        connect(add_dir, &QPushButton::clicked, this, [this] {
            QFileDialog dlg(this, tr("Select a folder (D2 install or ISOs)"),
                            last_dir());
            dlg.setFileMode(QFileDialog::Directory);
            dlg.setOption(QFileDialog::ShowDirsOnly, true);
            dlg.setOptions(macos_dlg_opts() | dlg.options());
            if (dlg.exec() != QDialog::Accepted) return;
            const auto sel = dlg.selectedFiles();
            if (sel.isEmpty()) return;
            const QString& directory = sel.first();
            remember_dir(directory);
            const QDir dir(directory);
            const auto isos = dir.entryList({"*.iso", "*.ISO"},
                                            QDir::Files, QDir::Name);
            if (!isos.isEmpty()) {
                for (const auto& file : isos) add_unique(dir.absoluteFilePath(file));
            } else {
                add_unique(directory);
            }
        });
        connect(remove, &QPushButton::clicked, this, [this] {
            qDeleteAll(list_->selectedItems());
            emit completeChanged();
        });

        auto* layout = new QVBoxLayout(this);
        layout->addWidget(list_);
        auto* row = new QHBoxLayout;
        row->addWidget(add_isos);
        row->addWidget(add_dir);
        row->addStretch();
        row->addWidget(remove);
        layout->addLayout(row);

        registerField("sources", this, "sourcePaths", SIGNAL(completeChanged()));
    }

    bool isComplete() const override { return list_->count() > 0; }

    Q_PROPERTY(QStringList sourcePaths READ sourcePaths)
    QStringList sourcePaths() const {
        QStringList out;
        for (int i = 0; i < list_->count(); ++i) out << list_->item(i)->text();
        return out;
    }

private:
    QString last_dir() const {
        return last_dir_.isEmpty()
            ? QStandardPaths::writableLocation(QStandardPaths::DownloadLocation)
            : last_dir_;
    }
    void remember_dir(const QString& directory) { last_dir_ = directory; }
    void add_unique(const QString& path) {
        if (list_->findItems(path, Qt::MatchExactly).isEmpty()) list_->addItem(path);
        emit completeChanged();
    }
    QListWidget* list_{};
    QString last_dir_;
    Q_OBJECT
};

// ---------------------------------------------------------------------------
// Page 2: destination.
// ---------------------------------------------------------------------------
class DestPage : public QWizardPage {
public:
    explicit DestPage(const QString& initial) {
        setTitle(tr("Choose install location"));
        setSubTitle(tr("MPQs will be written here. About 2 GB free needed "
                       "for a full install. Re-running is safe — MPQs "
                       "already present are skipped."));
        edit_ = new QLineEdit(this);
        edit_->setText(initial.isEmpty() ? default_dest() : initial);
        auto* browse = new QPushButton(tr("Browse..."), this);
        connect(browse, &QPushButton::clicked, this, [this] {
            QFileDialog dlg(this, tr("Destination"), edit_->text());
            dlg.setFileMode(QFileDialog::Directory);
            dlg.setOption(QFileDialog::ShowDirsOnly, true);
            dlg.setOptions(macos_dlg_opts() | dlg.options());
            if (dlg.exec() != QDialog::Accepted) return;
            const auto sel = dlg.selectedFiles();
            if (sel.isEmpty()) return;
            edit_->setText(sel.first());
            emit completeChanged();
        });
        connect(edit_, &QLineEdit::textChanged, this,
                &QWizardPage::completeChanged);

        auto* layout = new QVBoxLayout(this);
        auto* row = new QHBoxLayout;
        row->addWidget(edit_);
        row->addWidget(browse);
        layout->addLayout(row);
        layout->addStretch();

        registerField("dest*", edit_);
    }
    bool isComplete() const override { return !edit_->text().trimmed().isEmpty(); }
private:
    QLineEdit* edit_{};
    Q_OBJECT
};

// ---------------------------------------------------------------------------
// Page 3: install. Skips MPQs already at dest with matching size.
// ---------------------------------------------------------------------------
class CopyPage : public QWizardPage {
public:
    CopyPage() {
        setTitle(tr("Installing"));
        setSubTitle(tr("Copying D2 MPQ files into the destination."));
        bar_ = new QProgressBar(this);
        bar_->setRange(0, 100);
        status_ = new QLabel(tr("Preparing..."), this);
        status_->setWordWrap(true);
        summary_ = new QLabel(this);
        summary_->setWordWrap(true);
        auto* layout = new QVBoxLayout(this);
        layout->addWidget(bar_);
        layout->addWidget(status_);
        layout->addWidget(summary_);
        layout->addStretch();
    }

    void initializePage() override {
        done_.store(false);
        emit completeChanged();
        const auto sources = field("sources").toStringList();
        const auto dest = field("dest").toString();
        QThreadPool::globalInstance()->start(
            [this, sources, dest] { this->do_install(sources, dest); });
    }
    bool isComplete() const override { return done_.load(); }

private:
    using Job = InstallJob;

    void do_install(const QStringList& sources, const QString& dest_str) {
        namespace fs = std::filesystem;
        const fs::path dest(dest_str.toStdString());
        std::error_code error;
        fs::create_directories(dest, error);

        std::vector<Job> jobs;
        for (const auto& source : sources) {
            const fs::path path(source.toStdString());
            if (is_iso_path(source))                collect_from_iso(path, jobs);
            else if (fs::is_directory(path, error))  collect_from_dir(path, jobs);
            else                               collect_from_iso(path, jobs);
        }
        if (jobs.empty()) {
            report_pct(0, 1, tr("No D2*.MPQ files found in the selected "
                                "sources."));
            finish();
            return;
        }

        std::vector<Job> unique;
        for (auto& job : jobs) {
            bool dup = false;
            for (const auto& unique_job : unique)
                if (unique_job.out_name == job.out_name) { dup = true; break; }
            if (!dup) unique.push_back(std::move(job));
        }

        std::uint64_t total = 0;
        for (const auto& job : unique) total += job.size;

        std::uint64_t written = 0;
        std::size_t copied = 0, skipped = 0, failed = 0;
        for (const auto& job : unique) {
            const fs::path out = dest / job.out_name;
            const bool already = fs::exists(out, error) &&
                                 fs::file_size(out, error) == job.size;
            report_pct(written, total,
                (already ? tr("skip %1 (already installed)")
                         : tr("copy %1  (%2 / %3 MB)"))
                    .arg(QString::fromStdString(job.out_name))
                    .arg(written / (1024 * 1024))
                    .arg(total   / (1024 * 1024)));
            if (already) ++skipped;
            else if (copy_one(job, out)) ++copied;
            else ++failed;
            written += job.size;
        }
        report_pct(total, total,
            failed ? tr("Copied %1, skipped %2 (already installed); %3 couldn't be written (is the disk full?).")
                         .arg(copied).arg(skipped).arg(failed)
                   : tr("Done. Copied %1, skipped %2 (already installed).")
                         .arg(copied).arg(skipped));
        finish();
    }

    void finish() {
        QMetaObject::invokeMethod(this, [this] {
            summary_->setText(tr("Install directory: %1")
                .arg(field("dest").toString()));
            done_.store(true);
            emit completeChanged();
        }, Qt::QueuedConnection);
    }

    static void collect_from_dir(const std::filesystem::path& dir,
                                 std::vector<Job>& out) {
        std::error_code error;
        for (const auto& dir_entry : std::filesystem::recursive_directory_iterator(
                dir, std::filesystem::directory_options::skip_permission_denied,
                error)) {
            if (!dir_entry.is_regular_file(error)) continue;
            auto name = dest_target(dir_entry.path().filename().string());
            if (name.empty()) continue;
            out.push_back({std::move(name),
                           static_cast<std::uint64_t>(dir_entry.file_size(error)),
                           {}, {}, dir_entry.path()});
        }
    }
    void report_pct(std::uint64_t done, std::uint64_t total,
                    const QString& msg) {
        const int pct = total ? static_cast<int>((done * 100ull) / total) : 0;
        QMetaObject::invokeMethod(this, [this, pct, msg] {
            bar_->setValue(pct); status_->setText(msg);
        }, Qt::QueuedConnection);
    }

    QProgressBar* bar_{};
    QLabel* status_{};
    QLabel* summary_{};
    std::atomic<bool> done_{false};
    Q_OBJECT
};

// ---------------------------------------------------------------------------
// Wizard shell.
// ---------------------------------------------------------------------------
class InstallerWizard : public QWizard {
public:
    explicit InstallerWizard(const QString& initial_dest, QWidget* parent) :
            QWizard(parent) {
        setWindowTitle(tr("Install Diablo II"));
        addPage(new SourcePage);
        addPage(new DestPage(initial_dest));
        addPage(new CopyPage);
        resize(720, 520);
    }
    Q_OBJECT
};

// ===========================================================================
// Main window
// ===========================================================================
class MainWindow : public QWidget {
    static constexpr int kWindowWidth = 560;
public:
    MainWindow() {
        setWindowTitle(tr("D2Decomp Launcher"));

        status_ = new QLabel(this);
        status_->setWordWrap(true);
        fix_ = new QPushButton(tr("Fix: use LODPatch_114d.exe..."), this);
        fix_->setToolTip(tr("d2d reads the 1.14d tables from the patch installer; your install stays as it is."));
        connect(fix_, &QPushButton::clicked, this, &MainWindow::pickPatch);

        install_ = new QPushButton(tr("Install / Reinstall..."), this);
        connect(install_, &QPushButton::clicked, this, &MainWindow::openInstaller);

        // --- installs found on this machine --------------------------------
        found_ = new QListWidget(this);
#ifdef Q_OS_ANDROID
        found_->setTextElideMode(Qt::ElideMiddle);   // the long /storage/... path, not the window, gives way
        found_->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
#endif
        auto* use = new QPushButton(tr("Use selected"), this);
        connect(use, &QPushButton::clicked, this, [this] {
            const int row = found_->currentRow();
            if (row >= 0 && row < int(installs_.size()) && d2d::install::usable(installs_[std::size_t(row)]))
                choose(installs_[std::size_t(row)], QString::fromStdString("detected:" + installs_[std::size_t(row)].source));
        });
        connect(found_, &QListWidget::itemDoubleClicked, use, &QPushButton::click);
#ifdef Q_OS_ANDROID
        connect(found_, &QListWidget::itemClicked, use, &QPushButton::click);   // a tap, not a double tap
#endif
        // Search more places = Browse: the pick joins the list, checked.
#ifdef Q_OS_ANDROID
        // Android's picker hands out content:// URIs, which StormLib can't
        // open: the game's files are copied into the app's own folder.
        auto* more = new QPushButton(tr("Copy game files..."), this);
        connect(more, &QPushButton::clicked, this, [this] {
            if (copying_) return;                                 // a copy still runs (its Cancel may be on its way)
            const QString picked = QFileDialog::getExistingDirectory(this, tr("Your Diablo II folder"));
            if (!picked.isEmpty()) importFolder(picked);
        });
        // The ISO wizard reads std::filesystem paths, which a content://
        // pick isn't: the copy above takes a folder's ISOs too (importFolder).
        install_->setVisible(false);
#else
        auto* more = new QPushButton(tr("Search more places..."), this);
        connect(more, &QPushButton::clicked, this, [this] {
            QFileDialog dlg(this, tr("Game data directory"), path_);
            dlg.setFileMode(QFileDialog::Directory);
            dlg.setOption(QFileDialog::ShowDirsOnly, true);
            dlg.setOptions(macos_dlg_opts() | dlg.options());
            if (dlg.exec() != QDialog::Accepted) return;
            const auto sel = dlg.selectedFiles();
            if (!sel.isEmpty()) browsed(sel.first());
        });
#endif
        auto* rescan = new QPushButton(tr("Rescan"), this);
        connect(rescan, &QPushButton::clicked, this, &MainWindow::scan);
        foundBox_ = new QWidget(this);   // always shown: Rescan lives here
        auto* foundLayout = new QVBoxLayout(foundBox_);
        foundLayout->setContentsMargins(0, 0, 0, 0);
        foundLayout->addWidget(new QLabel(tr("Diablo II installs found:"), foundBox_));
        foundLayout->addWidget(found_);
        auto* foundRow = new QHBoxLayout;
        foundRow->addWidget(use);
        foundRow->addWidget(install_);
        foundRow->addStretch();
        foundRow->addWidget(more);
        foundRow->addWidget(rescan);
        foundLayout->addLayout(foundRow);

        // --- action buttons ------------------------------------------------
        fetchBins_ = new QPushButton(tr("Fetch patch..."), this);
        fetchBins_->setVisible(
            !QString::fromUtf8(d2::kPatchUrl).isEmpty());
        connect(fetchBins_, &QPushButton::clicked, this,
                &MainWindow::fetchPatch);

        // Linux only: Steam's non-Steam-game list, plus its library art.
        addToSteam_ = new QPushButton(tr("Add to Steam"), this);
        addToSteam_->setToolTip(tr("Adds D2Decomp to Steam's library with its artwork, or updates it if it's already there."));
#if defined(Q_OS_LINUX) && !defined(Q_OS_ANDROID)
        addToSteam_->setVisible(!d2d::steam::account_configs(to_path(QDir::homePath())).empty());
#else
        addToSteam_->setVisible(false);
#endif
        connect(addToSteam_, &QPushButton::clicked, this, &MainWindow::addToSteam);

        verify_ = new QPushButton(tr("Verify files..."), this);
        verify_->setToolTip(tr("Reads every file in the game's MPQs to check the install isn't damaged."));
        connect(verify_, &QPushButton::clicked, this, &MainWindow::verifyFiles);

        // d2d.cfg's `fullscreen`, the same key d2d's Alt+Enter writes.
        fullscreen_ = cfgCheckBox(tr("Fullscreen"), "fullscreen", "1", "0");
        fullscreen_->setToolTip(tr("Borderless fullscreen (Alt+Enter switches in game)"));
        widescreen_ = cfgCheckBox(tr("Widescreen"), "widescreen", "1", "0");
        widescreen_->setToolTip(tr("Widen the in-game view to the window's aspect ratio; menus and panels keep their 800x600 layout."));
        // d2d.cfg's `scalemode`: how the 800x600 frame is stretched to the window.
        scaleMode_ = new QComboBox(this);
        scaleMode_->addItem(tr("Pixel art"), "pixelart");
        scaleMode_->addItem(tr("Nearest"), "nearest");
        scaleMode_->addItem(tr("Smooth"), "linear");
        scaleMode_->setToolTip(tr("Upscaling: Pixel art keeps pixels sharp without uneven sizes, Nearest is hard blocks, Smooth blurs."));
        connect(scaleMode_, &QComboBox::currentIndexChanged, this, [this] {
            const auto cfg = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(cfg, { { "scalemode", scaleMode_->currentData().toString().toStdString() } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(cfg)));
        });
        // d2d.cfg's `renderer`: what paints the game. Those this computer can't use are greyed out.
        renderer_ = new QComboBox(this);
        renderer_->addItem(tr("Software (CPU)"), "software");
        renderer_->addItem(tr("Vulkan"), "vulkan");
        renderer_->addItem(tr("Direct3D 12 (untested)"), "direct3d12");
        renderer_->addItem(tr("Metal (untested)"), "metal");
        renderer_->setToolTip(tr("What paints the game. Software works everywhere; the others use the graphics card, for the same picture. "
                                 "A greyed one doesn't work on this computer. If one fails to start, the game uses Software."));
        connect(renderer_, &QComboBox::currentIndexChanged, this, [this] {
            const auto cfg = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(cfg, { { "renderer", renderer_->currentData().toString().toStdString() } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(cfg)));
        });
        askRenderers();
        // d2d.cfg's `resolution`, game.exe's registry Resolution and d2d's Video
        // Options row: 0 is 640x480, anything else 800x600 (the game's screen;
        // the menus stay 800x600).
        resolution_ = new QComboBox(this);
        resolution_->addItem(tr("800x600"), 1);
        resolution_->addItem(tr("640x480"), 0);
        resolution_->setToolTip(tr("The game screen's resolution, as Video Options sets it in game. 640x480 makes the HUD and panels bigger."));
        connect(resolution_, &QComboBox::currentIndexChanged, this, [this] {
            const auto cfg = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(cfg, { { "resolution", std::to_string(resolution_->currentData().toInt()) } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(cfg)));
        });
        gameOptions_ = new QPushButton(tr("Game options..."), this);
        gameOptions_->setToolTip(tr("What D2D adds to the game: the window's size, walking with W A S D, picking up gold by walking, smooth movement and more."));
        connect(gameOptions_, &QPushButton::clicked, this, &MainWindow::showGameOptions);
        // `video = 0` is d2d's --no-video, so the box is the inverse.
        skipVideo_ = cfgCheckBox(tr("Skip intro movies"), "video", "0", "1");
        skipVideo_->setToolTip(tr("Start at the main menu without the logo and intro cinematics."));

        crashReports_ = new QCheckBox(
            tr("Automatically send crash reports and the last game frame to Sentry"), this);
        crashReports_->setEnabled(*d2::kSentryDsn != '\0');
        crashReports_->setToolTip(tr(
            "When enabled, a crash report may include a crash dump, hardware and OS details, the GPU model when "
            "reported by its driver, graphics backend, recent warning/error messages, optional notes, and the "
            "latest game frame (up to 1400x600) captured about once per second. "
            "The image shows only the game framebuffer, "
            "not your desktop, and may include names or other visible game information. Crash dumps may contain "
            "sensitive data from the game's memory. These items are sent to Sentry only if the game crashes. "
            "You can turn this off at any time."));
        connect(crashReports_, &QCheckBox::toggled, this, [this](bool enabled) {
            QSettings settings;
            settings.setValue("privacy/sendCrashReports", enabled);
            settings.sync();
            crashNotes_->setEnabled(enabled);
            if (settings.status() != QSettings::NoError) {
                QMessageBox::warning(this, tr("Crash reports"),
                                     tr("Could not save the crash-reporting preference."));
            }
        });
        crashNotes_ = new QLineEdit(this);
        crashNotes_->setMaxLength(2048);
        crashNotes_->setPlaceholderText(tr("Optional context for this run; sent only if it crashes"));
        crashNotes_->setEnabled(crashReports_->isChecked());
#ifdef Q_OS_ANDROID
        // d2d there is D2D_GAME_ONLY: no crash reports. Always fullscreen.
        crashReports_->setVisible(false);
        crashNotes_->setVisible(false);
        fullscreen_->setVisible(false);
#endif

        // An .mpq that stands in for patch_d2.mpq for this launcher session
        // only: d2d gets it as $D2_PATCH_INSTALLER, nothing is saved.
        overrideMpq_ = new QLabel(tr("Patch override: none"), this);
        overrideMpq_->setTextInteractionFlags(Qt::TextSelectableByMouse);
        pickOverride_ = new QPushButton(tr("Override patch_d2.mpq..."), this);
        pickOverride_->setToolTip(tr("d2d loads this .mpq instead of patch_d2.mpq. Not saved: pick it again each time the launcher starts."));
        connect(pickOverride_, &QPushButton::clicked, this, &MainWindow::pickOverride);
        clearOverride_ = new QPushButton(tr("Clear"), this);
        clearOverride_->setEnabled(false);
        connect(clearOverride_, &QPushButton::clicked, this, [this] {
            override_mpq_.clear();
            overrideMpq_->setText(tr("Patch override: none"));
            overrideMpq_->setToolTip({});
            clearOverride_->setEnabled(false);
            refresh();
        });
#ifdef Q_OS_ANDROID
        // Launch there is an intent, which can't carry the environment.
        overrideMpq_->setVisible(false);
        pickOverride_->setVisible(false);
        clearOverride_->setVisible(false);
#endif

        launch_ = new QPushButton(tr("Launch"), this);
        launch_->setDefault(true);
        connect(launch_, &QPushButton::clicked, this, &MainWindow::launch);

        // --- version + update line -----------------------------------------
        version_ = new QLabel(this);
        version_->setStyleSheet("color: gray;");
        version_->setText(QString::fromUtf8(d2::kAppVersion));   // v0.1.0-g42200f5[-dirty]
        // Asked only on a click (updater.hpp); Android's APK carries no TLS plugin.
        upgrade_ = new QPushButton(tr("Check for updates"), this);
#ifdef Q_OS_ANDROID
        upgrade_->setHidden(true);
#else
        upgrade_->setHidden(QString::fromUtf8(d2::kUpdateApiUrl).isEmpty() || qEnvironmentVariableIntValue("RECOMPLAUNCHER") == 1);   // RecompLauncher updates its own copy
#endif
        updater_ = new Updater(this);
        connect(upgrade_, &QPushButton::clicked, updater_, &Updater::check);

        // --- layout --------------------------------------------------------
        // Banner flush with the top and sides: the root layout has no
        // margins; `layout` puts them back for the controls. The width is
        // fixed so the banner always spans it (baked at 2x for retina).
        auto* root = new QVBoxLayout(this);
        root->setContentsMargins(0, 0, 0, 0);
        root->setSpacing(0);
        auto* hero = new QLabel(this);
        QPixmap banner(":/hero.png");
#ifdef Q_OS_ANDROID
        // The screen's narrow side, at its own density: a phone held upright is
        // narrower than kWindowWidth, and the banner sets the window's minimum width.
        const QScreen* screen = QGuiApplication::primaryScreen();
        const QSize available = screen->availableSize();
        banner = banner.scaledToWidth(int(std::min(available.width(), available.height()) * screen->devicePixelRatio()),
                                      Qt::SmoothTransformation);
        banner.setDevicePixelRatio(screen->devicePixelRatio());
#else
        banner = banner.scaledToWidth(2 * kWindowWidth, Qt::SmoothTransformation);
        banner.setDevicePixelRatio(2.0);
#endif
        hero->setPixmap(banner);
        root->addWidget(hero);
        auto* layout = new QVBoxLayout;
        layout->setContentsMargins(11, 8, 11, 11);
        root->addLayout(layout);

        layout->addWidget(foundBox_);
#ifdef Q_OS_ANDROID
        auto* statusRow = new QVBoxLayout;   // a phone upright has no room beside the status
#else
        auto* statusRow = new QHBoxLayout;
#endif
        statusRow->addWidget(status_, 1);
        statusRow->addWidget(fix_);
        layout->addLayout(statusRow);

        auto* line = new QFrame(this);
        line->setFrameShape(QFrame::HLine);
        line->setFrameShadow(QFrame::Sunken);
        layout->addSpacing(6);
        layout->addWidget(line);

        // Own row: beside Launch the fixed-width window squeezes the labels
        // into the next box.
        auto* optionsRow = new QHBoxLayout;
        optionsRow->addWidget(fullscreen_);
        optionsRow->addSpacing(12);
        optionsRow->addWidget(widescreen_);
        optionsRow->addSpacing(12);
        optionsRow->addWidget(skipVideo_);
        optionsRow->addStretch();
        layout->addLayout(optionsRow);
        optionsRow = new QHBoxLayout;   // the boxes on their own row: one row is wider than the window, a phone's too
        optionsRow->addWidget(new QLabel(tr("Scaling:"), this));
        optionsRow->addWidget(scaleMode_);
        optionsRow->addSpacing(12);
        optionsRow->addWidget(new QLabel(tr("Resolution:"), this));
        optionsRow->addWidget(resolution_);
        optionsRow->addStretch();
        layout->addLayout(optionsRow);
        optionsRow = new QHBoxLayout;
        optionsRow->addWidget(new QLabel(tr("Renderer:"), this));
        optionsRow->addWidget(renderer_);
        optionsRow->addStretch();
#ifdef Q_OS_ANDROID
        layout->addLayout(optionsRow);   // a phone upright has no room beside Renderer
        optionsRow = new QHBoxLayout;
#endif
        optionsRow->addWidget(gameOptions_);
        layout->addLayout(optionsRow);

#ifndef Q_OS_ANDROID
        auto* overrideRow = new QHBoxLayout;
        overrideRow->addWidget(overrideMpq_, 1);
        overrideRow->addWidget(pickOverride_);
        overrideRow->addWidget(clearOverride_);
        layout->addLayout(overrideRow);
#endif

        auto* btnRow = new QHBoxLayout;
        btnRow->addWidget(fetchBins_);
        btnRow->addWidget(addToSteam_);
        btnRow->addWidget(verify_);
        btnRow->addStretch();
        btnRow->addWidget(launch_);
        layout->addLayout(btnRow);
        layout->addWidget(crashReports_);
        layout->addWidget(crashNotes_);
        layout->addStretch();

        auto* footer = new QHBoxLayout;
        footer->addWidget(version_);
        footer->addStretch();
        footer->addWidget(upgrade_);
        layout->addLayout(footer);

#ifndef Q_OS_ANDROID   // there the window is the whole screen
        setFixedWidth(kWindowWidth);
        resize(kWindowWidth, 490);
#endif

        loadSettings();
        refresh();
        // A saved install that still classifies as usable is kept; the
        // list still shows what else is on the machine.
        const auto saved = classify_dir(path_);
        if (saved && d2d::install::usable(*saved)) persist();   // d2d.cfg follows the launcher
        scan();
        Updater::clean_leftovers();
    }

    // A scan still running posts to us: wait so it never outlives `this`
    // (Qt drops the queued call once we're gone).
    ~MainWindow() override {
        if (verify_cancel_) *verify_cancel_ = true;   // a verify of every MPQ takes a while
        QThreadPool::globalInstance()->waitForDone();
        saveSettings();
    }

    // Steam's Gaming Mode / Big Picture: no keyboard, and Steam ends the
    // session when the process it started exits. Usable data → straight
    // into d2d, no window; otherwise the launcher shows as usual, and a
    // first run's scan that finds a usable install launches once it lands.
    bool launchForSteam() {
        if (launch_->isEnabled()) return launch();
        steam_retry_ = true;
        return false;
    }

private:
    // A box that writes `key = checked_value|unchecked_value` to d2d.cfg as it's toggled.
    QCheckBox* cfgCheckBox(const QString& text, const std::string& key, const char* checked_value, const char* unchecked_value) {
        auto* box = new QCheckBox(text, this);
        connect(box, &QCheckBox::toggled, this, [this, key, checked_value, unchecked_value](bool checked) {
            const auto cfg = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(cfg, { { key, checked ? checked_value : unchecked_value } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(cfg)));
        });
        return box;
    }

    // A list that writes `choice.name = value` to d2d.cfg as one's picked; a value d2d.cfg has that isn't listed is added to it.
    QComboBox* cfgChoiceBox(const d2d::extras::Choice& choice, const std::string& now, QWidget* parent) {
        // The wheel scrolls the page it's on, never the list.
        struct StillBox : QComboBox {
            using QComboBox::QComboBox;
            void wheelEvent(QWheelEvent* event) override { event->ignore(); }
        };
        auto* box = new StillBox(parent);
        for (const auto& value : choice.values)
            box->addItem(QString::fromUtf8(value.label.data(), qsizetype(value.label.size())), QString::fromUtf8(value.saved.data(), qsizetype(value.saved.size())));
        const QString saved = QString::fromStdString(now);
        if (box->findData(saved) < 0) box->addItem(saved, saved);
        box->setCurrentIndex(box->findData(saved));
        connect(box, &QComboBox::currentIndexChanged, this, [this, box, key = std::string(choice.name)] {
            const auto file = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(file, { { key, box->currentData().toString().toStdString() } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(file)));
        });
        return box;
    }

    // Greys out the window sizes this screen has no room for, as the game does (d2d's scales_that_fit); one saved still shows.
    void allowSizes(QComboBox* sizes) {
        // SDL sizes a window in pixels on Windows and X11, in the desktop's own units elsewhere.
        const QString platform = QGuiApplication::platformName();
        const bool in_pixels = platform == "windows" || platform == "xcb";
        const QSize room = screen()->availableSize() * (in_pixels ? screen()->devicePixelRatio() : 1.0);
        const int width = widescreen_->isChecked() ? d2d::extras::kWideWindow : 800;
        auto* rows = qobject_cast<QStandardItemModel*>(sizes->model());
        for (int row = 0; rows && row < sizes->count(); ++row) {
            const int scale = sizes->itemData(row).toInt();
            rows->item(row)->setEnabled(scale == 1 || (width * scale <= room.width() && 600 * scale <= room.height()));
        }
    }

    // Greys out the renderers this computer can't use; Software always stays.
    void allowRenderers(const QStringList& usable) {
        auto* rows = qobject_cast<QStandardItemModel*>(renderer_->model());
        for (int row = 0; rows && row < renderer_->count(); ++row) {
            const QString name = renderer_->itemData(row).toString();
            rows->item(row)->setEnabled(name == "software" || usable.contains(name));
        }
    }
    // d2d knows which it can use: it's asked in the background, and until it answers there's Software alone.
    void askRenderers() {
        allowRenderers({});
#ifdef Q_OS_ANDROID
        allowRenderers({ "vulkan" });   // d2d there is an activity, which can't be asked
#else
        const QString engine = engineBinaryPath();
        if (engine.isEmpty()) return;
        auto* asked = new QProcess(this);
        connect(asked, &QProcess::finished, this, [this, asked](int exit_code, QProcess::ExitStatus) {
            if (exit_code == 0) allowRenderers(QString::fromUtf8(asked->readAllStandardOutput()).simplified().split(' '));
            asked->deleteLater();
        });
        asked->setWorkingDirectory(QFileInfo(engine).absolutePath());
        asked->start(engine, { "--list-renderers" });
#endif
    }
    // d2d.cfg as d2d reads it: its layers (global, its working dir = beside the
    // engine, user; later wins), so the boxes show what d2d will use.
    d2d::userdir::Config gameConfig() const {
        d2d::userdir::Config cfg;
        const QString engine = engineBinaryPath();
        for (const auto& dir : { d2d::userdir::global_dir("d2d"), engine.isEmpty() ? std::filesystem::path() : to_path(QFileInfo(engine).absolutePath()),
                                 d2d::userdir::user_dir("d2d") })
            if (!dir.empty()) d2d::userdir::load_cfg(dir / "d2d.cfg", cfg);
        return cfg;
    }

    // d2d's options (extras.hpp), those the game's Options > D2D Options has, less those the main window has, and the frame cap.
    // Read again at each opening: the game writes them too. Each box is kept as it's ticked.
    void showGameOptions() {
        const auto cfg = gameConfig();
        QDialog dialog(this);
        dialog.setWindowTitle(tr("Game options"));
        auto* page = new QWidget(&dialog);
        auto* pageLayout = new QVBoxLayout(page);
        std::vector<QVBoxLayout*> groups;
        for (const auto name : d2d::extras::kGroupNames) {
            auto* box = new QGroupBox(QString::fromUtf8(name.data(), qsizetype(name.size())), page);
            groups.push_back(new QVBoxLayout(box));
            pageLayout->addWidget(box);
        }
        QCheckBox* look = nullptr;             // look_3d, and the boxes it ticks
        std::vector<std::pair<QCheckBox*, std::string>> look_parts;
        for (const auto& extra : d2d::extras::kExtras) {
            const auto label = QString::fromUtf8(extra.label.data(), qsizetype(extra.label.size()));
            const bool is_look = extra.name == d2d::extras::kLook;   // saved with its parts, below
            auto* box = is_look ? new QCheckBox(label, this) : cfgCheckBox(label, std::string(extra.name), "1", "0");
            {
                const QSignalBlocker quiet(box);
                box->setChecked(d2d::extras::value(cfg, extra));
            }
            auto* tip = new QLabel(QString::fromUtf8(extra.tip.data(), qsizetype(extra.tip.size())), page);
            tip->setWordWrap(true);
            tip->setIndent(24);
            tip->setStyleSheet("color: gray;");
            box->setToolTip(tip->text());
            groups[std::size_t(extra.group)]->addWidget(box);
            groups[std::size_t(extra.group)]->addWidget(tip);
            if (is_look) look = box;
            if (d2d::extras::in_look(extra.name)) look_parts.emplace_back(box, std::string(extra.name));
        }
        // Those with a value each that the main window hasn't already; the frame cap has its own box below.
        for (const auto& choice : d2d::extras::kChoices) {
            if (choice.name != "scale" && choice.name != "view_width" && choice.name != "touch_controls") continue;
#ifdef Q_OS_ANDROID
            if (choice.name != "view_width") continue;   // no window there, and touch is how it's played
#endif
            auto* row = new QHBoxLayout;
            row->addWidget(new QLabel(QString::fromUtf8(choice.label.data(), qsizetype(choice.label.size())), page));
            auto* values = cfgChoiceBox(choice, d2d::extras::value(cfg, choice), page);
            if (choice.name == "scale") allowSizes(values);
            row->addWidget(values);
            row->addStretch();
            auto* tip = new QLabel(QString::fromUtf8(choice.tip.data(), qsizetype(choice.tip.size())), page);
            tip->setWordWrap(true);
            tip->setIndent(24);
            tip->setStyleSheet("color: gray;");
            groups[std::size_t(choice.group)]->addLayout(row);
            groups[std::size_t(choice.group)]->addWidget(tip);
        }
        for (auto* group : groups) group->parentWidget()->setVisible(group->count() > 0);   // Picture's are all on the main window
        // look_3d and its parts are one write: all kept, or none and every box stays as it was.
        if (look) connect(look, &QCheckBox::toggled, &dialog, [this, look, look_parts = std::move(look_parts)](bool checked) {
            const std::string setting = checked ? "1" : "0";
            std::vector<std::pair<std::string, std::string>> values{ { std::string(d2d::extras::kLook), setting } };
            for (const auto& [part, name] : look_parts) values.emplace_back(name, setting);
            const auto file = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(file, values)) {
                const QSignalBlocker quiet(look);
                look->setChecked(!checked);
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(file)));
                return;
            }
            for (const auto& [part, name] : look_parts) {
                const QSignalBlocker quiet(part);
                part->setChecked(checked);
            }
        });
        auto* cap = new QSpinBox(&dialog);   // below the page: a wheel that scrolls it can't turn this
        cap->setRange(0, 1000);
        cap->setSpecialValueText(tr("Display's refresh"));   // 0
        cap->setKeyboardTracking(false);                     // typing 144 doesn't write 1 and 14
        const auto set_cap = cfg.find("fps_cap");
        cap->setValue(set_cap == cfg.end() ? 0 : std::atoi(set_cap->second.c_str()));
        connect(cap, &QSpinBox::valueChanged, this, [this](int frames) {
            const auto file = d2d::userdir::user_dir("d2d") / "d2d.cfg";
            if (!d2d::userdir::save_cfg(file, { { "fps_cap", std::to_string(frames) } }))
                QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(file)));
        });
        auto* capRow = new QHBoxLayout;
        capRow->addWidget(new QLabel(tr("Frames a second at most:"), &dialog));
        capRow->addWidget(cap);
        capRow->addStretch();

        auto* scroll = new QScrollArea(&dialog);
        scroll->setWidgetResizable(true);
        scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        scroll->setWidget(page);
        auto* close = new QDialogButtonBox(QDialogButtonBox::Close, &dialog);
        connect(close, &QDialogButtonBox::rejected, &dialog, &QDialog::reject);
        auto* layout = new QVBoxLayout(&dialog);
        layout->addWidget(scroll);
        layout->addLayout(capRow);
        layout->addWidget(close);
#ifdef Q_OS_ANDROID
        dialog.setWindowState(Qt::WindowMaximized);
#else
        dialog.resize(kWindowWidth - 40, 560);
#endif
        dialog.exec();
    }

    // The window's boxes as QSettings and d2d.cfg have them.
    void loadSettings() {
        QSettings settings;
        path_ = settings.value("game/dataPath").toString();
        patch_path_ = settings.value("game/patchPath").toString();
        auto cfg = gameConfig();
        if (patch_path_.isEmpty())   // a hand-set `patch =` in d2d.cfg counts
            patch_path_ = QString::fromStdString(cfg["patch"]);
        const QSignalBlocker quiet(fullscreen_), quiet_widescreen(widescreen_), quiet_video(skipVideo_), quiet_scale(scaleMode_), quiet_renderer(renderer_), quiet_resolution(resolution_);   // loading isn't a change to write back
        fullscreen_->setChecked(cfg["fullscreen"] == "1");
        widescreen_->setChecked(cfg["widescreen"] == "1");
        skipVideo_->setChecked(cfg["video"] == "0");
        scaleMode_->setCurrentIndex(std::max(0, scaleMode_->findData(QString::fromStdString(cfg["scalemode"]))));   // unset: Pixel art, d2d's default
        renderer_->setCurrentIndex(std::max(0, renderer_->findData(QString::fromStdString(cfg["renderer"]))));   // unset: Software, d2d's default
        resolution_->setCurrentIndex(cfg.contains("resolution") && cfg["resolution"] == "0" ? 1 : 0);   // unset: 800x600
        source_ = settings.value("game/source", "manual").toString();
#ifdef Q_OS_ANDROID
        adoptLodPatch();
#endif
        const QSignalBlocker crashReportsQuiet(crashReports_);
        crashReports_->setChecked(settings.value("privacy/sendCrashReports", false).toBool());
        crashNotes_->setEnabled(crashReports_->isEnabled() && crashReports_->isChecked());
    }
    void saveSettings() const {
        QSettings settings;
        settings.setValue("game/dataPath", path_);
        settings.setValue("game/patchPath", patch_path_);
        settings.setValue("game/source", source_);
        settings.sync();   // on disk now, not at some later event-loop tick
    }
    // QSettings always; d2d.cfg's `data` / `patch` only for an install d2d
    // can use (d2d stops on a bad `data =`).
    // No patch chosen leaves d2d.cfg's `patch` as it is (a hand-set
    // LODPatch_114d.exe survives); a stale one is the user's to clear.
    bool persist() {
        saveSettings();
        const auto install = classify_dir(path_);
        if (!install || !d2d::install::usable(*install)) return true;
        const auto cfg = d2d::userdir::user_dir("d2d") / "d2d.cfg";
        std::vector<std::pair<std::string, std::string>> values{ { "data", install->dir.string() } };
        if (!patch_path_.isEmpty()) values.emplace_back("patch", to_path(patch_path_).string());
        if (d2d::userdir::save_cfg(cfg, values)) return true;
        QMessageBox::warning(this, tr("Settings"), tr("Could not write %1").arg(from_path(cfg)));
        return false;
    }

    // Look for installs off the UI thread; results land in onDetected.
    // No time budget: a slow network drive in a probed folder stalls the
    // list, never the window.
    void scan() {
        status_->setText(tr("Looking for Diablo II..."));
        status_->setStyleSheet("color: gray;");
        QThreadPool::globalInstance()->start([this] {
            auto detected = d2d::install::detect(d2d::install::system_environment(false));
#ifdef Q_OS_ANDROID
            // The app's own folder: where the copy below (or adb) puts the MPQs.
            if (auto own = d2d::install::classify(d2d::userdir::user_dir("d2d"), "app folder")) detected.push_back(std::move(*own));
#endif
            QMetaObject::invokeMethod(this, [this, found = std::move(detected)]() mutable { onDetected(std::move(found)); },
                                      Qt::QueuedConnection);
        });
    }

    // No usable install chosen yet and exactly one 1.14d found: take it.
    // The list always shows them all, the unusable ones greyed out with why.
    void onDetected(std::vector<d2d::install::Install> found) {
        installs_ = std::move(found);
        const auto is_114d = [](const auto& install) {
            return d2d::install::usable(install) && install.version == d2d::install::Version::v114d;
        };
        const auto current = classify_dir(path_);
        if (!(current && d2d::install::usable(*current))
            && std::count_if(installs_.begin(), installs_.end(), is_114d) == 1) {
            const auto& install = *std::find_if(installs_.begin(), installs_.end(), is_114d);
            choose(install, QString::fromStdString("detected:" + install.source));
        }
        fillList();
        refresh();
        if (std::exchange(steam_retry_, false) && launch_->isEnabled()) launch();
    }

    // Every install found, plus the chosen one (browsed / installed) if the
    // scan missed it; the chosen one wears the green check.
    void fillList() {
        const auto current = classify_dir(path_);
        // Same folder, any spelling (trailing slash, symlink).
        const auto is_current = [&](const auto& install) {
            std::error_code error;
            return current && std::filesystem::equivalent(install.dir, current->dir, error);
        };
        if (current && std::none_of(installs_.begin(), installs_.end(), is_current)) installs_.push_back(*current);
        found_->clear();
        for (const auto& install : installs_) {
            auto* item = new QListWidgetItem(QString::fromStdString(d2d::install::title(install)) + "  —  "
                                             + from_path(install.dir), found_);
            const auto problem = QString::fromStdString(d2d::install::problem(install));
            const auto source = QString::fromStdString(install.source);
            item->setToolTip(problem.isEmpty() ? source : problem + "\n" + source);
            if (is_current(install)) {
                item->setIcon(check_icon());
                found_->setCurrentItem(item);
            }
            if (!d2d::install::usable(install)) item->setFlags(item->flags() & ~Qt::ItemIsEnabled);
            else if (!problem.isEmpty() && !is_current(install))
                item->setIcon(style()->standardIcon(QStyle::SP_MessageBoxWarning));
        }
        if (installs_.empty()) {
            auto* item = new QListWidgetItem(tr("No Diablo II install found. Search more places, or install from the discs."), found_);
            item->setFlags(item->flags() & ~Qt::ItemIsEnabled);
        }
    }

    static QIcon check_icon() {
        QPixmap pixmap(16, 16);
        pixmap.fill(Qt::transparent);
        QPainter painter(&pixmap);
        auto font = painter.font();
        font.setBold(true);
        painter.setFont(font);
        painter.setPen(QColor(0, 160, 0));
        painter.drawText(pixmap.rect(), Qt::AlignCenter, QString::fromUtf8("✓"));
        return QIcon(pixmap);
    }

    void choose(const d2d::install::Install& install, const QString& source) {
        source_ = source;
        // The UAC VirtualStore copy of patch_d2.mpq lives outside the dir:
        // d2d only finds it as an explicit patch layer.
        const bool outside = !install.patch_mpq.empty() && install.patch_mpq.parent_path() != install.dir;
        patch_path_ = outside ? from_path(install.patch_mpq) : QString{};
        path_ = from_path(install.dir);
#ifdef Q_OS_ANDROID
        adoptLodPatch();
#endif
        persist();
        fillList();
        refresh();
    }

    // Browse: a folder, Game.exe or Diablo II.app, classified like a find.
    void browsed(const QString& picked) {
        const QString dir = normalize_pick(picked);
        const auto install = classify_dir(dir);
        if (install && !d2d::install::usable(*install)) {
            QMessageBox::warning(this, tr("Can't use this install"),
                QString::fromStdString(d2d::install::title(*install) + ": " + d2d::install::problem(*install)));
            return;
        }
        if (install) { choose(*install, "manual"); return; }
        source_ = "manual";
        patch_path_.clear();
        path_ = dir;           // not an install (yet): Install can fill it
        saveSettings();
        fillList();
        refresh();
    }

    // Writes our entry into every Steam account's shortcuts.vdf and the art
    // into its grid/. A running Steam keeps its own copy and saves it over
    // ours, so it has to be closed first.
    // Every MPQ d2d reads, plus the patch layer, read file by file
    // (mpq::verify). The report names what's damaged and the StormLib that
    // read it: damage in one archive is the data, every file failing is
    // the StormLib.
    void verifyFiles() {
        const auto install = classify_dir(path_);
        if (!install) return;
        std::vector<std::filesystem::path> archives;
        QStringList missing;   // all ten are LoD's, and d2d needs LoD
        for (const char* name : { "d2data.mpq", "d2exp.mpq", "d2char.mpq", "d2sfx.mpq", "d2speech.mpq", "d2music.mpq",
                                  "d2video.mpq", "d2xtalk.mpq", "d2xmusic.mpq", "d2xvideo.mpq" })
            if (const auto mpq = d2d::install::find_file(install->dir, name)) archives.push_back(*mpq);
            else missing << QString::fromUtf8(name);
        if (!install->patch_mpq.empty()) archives.push_back(install->patch_mpq);
        if (QFileInfo::exists(patch_path_) && to_path(patch_path_) != install->patch_mpq) archives.push_back(to_path(patch_path_));
        std::uint64_t total = 0;
        for (const auto& path : archives) {
            std::error_code error;
            const auto size = std::filesystem::file_size(path, error);
            if (!error) total += size;
        }

        auto* dialog = new QProgressDialog(tr("Verifying..."), tr("Cancel"), 0, 1000, this);
        dialog->setWindowTitle(tr("Verify files"));
        dialog->setWindowModality(Qt::WindowModal);
        dialog->setMinimumDuration(0);
        dialog->setAutoClose(false);
        dialog->setAutoReset(false);
        auto cancel = std::make_shared<std::atomic<bool>>(false);
        verify_cancel_ = cancel;
        connect(dialog, &QProgressDialog::canceled, this, [cancel, dialog] { *cancel = true; dialog->deleteLater(); });
        const QPointer<QProgressDialog> guard(dialog);
        QThreadPool::globalInstance()->start([this, archives = std::move(archives), missing = std::move(missing), total, cancel = std::move(cancel), guard] {
            QString report = tr("StormLib %1\n").arg(STORMLIB_VERSION_STRING);
            QStringList damaged = missing;
            for (const auto& name : missing) report += tr("%1: missing\n").arg(name);
            std::uint64_t done = 0;
            int shown = -1;
            for (const auto& path : archives) {
                const QString name = from_path(path.filename());
                QMetaObject::invokeMethod(this, [guard, name] { if (guard) guard->setLabelText(tr("Verifying %1...").arg(name)); },
                                          Qt::QueuedConnection);
                try {
                    const auto result = d2d::mpq::verify(path, [&](std::uint64_t packed) {
                        done += packed;
                        const int permille = total ? int(std::min<std::uint64_t>(done * 1000 / total, 1000)) : 0;
                        if (permille != std::exchange(shown, permille))
                            QMetaObject::invokeMethod(this, [guard, permille] { if (guard) guard->setValue(permille); },
                                                      Qt::QueuedConnection);
                        return !cancel->load();
                    });
                    if (result.damaged.empty()) report += tr("%1: %2 files OK\n").arg(name).arg(result.files);
                    else report += tr("%1: %2 of %3 files damaged\n").arg(name).arg(result.damaged.size()).arg(result.files);
                    for (const auto& file : result.damaged) damaged << name + ": " + QString::fromStdString(file);
                } catch (const std::exception& error) {
                    report += tr("%1: won't open (%2)\n").arg(name, QString::fromUtf8(error.what()));
                    damaged << name;
                }
                if (cancel->load()) return;
            }
            QMetaObject::invokeMethod(this, [this, guard, report, damaged] {
                delete guard;   // now: deleteLater waits out the report's exec()
                QMessageBox box(damaged.isEmpty() ? QMessageBox::Information : QMessageBox::Warning, tr("Verify files"),
                                damaged.isEmpty() ? tr("The game files are intact.")
                                                  : tr("Some game files are damaged or missing. Copy those MPQs again from the CDs or installer."),
                                QMessageBox::Ok, this);
                box.setInformativeText(report.trimmed());
                if (!damaged.isEmpty()) box.setDetailedText(damaged.join('\n'));
                box.setTextInteractionFlags(Qt::TextSelectableByMouse);
                box.exec();
            }, Qt::QueuedConnection);
        });
    }

    void addToSteam() {
        if (QMessageBox::question(this, tr("Add to Steam"),
                tr("Close Steam first (Steam → Exit): a running Steam would undo this when it quits.\n\n"
                   "Add D2Decomp to Steam now?")) != QMessageBox::Yes)
            return;
        d2d::steam::Shortcut shortcut{.name = "D2Decomp"};
        if (const QString flatpak = qEnvironmentVariable("FLATPAK_ID"); !flatpak.isEmpty()) {
            shortcut.exe = "\"/usr/bin/flatpak\"";   // the host's, as Steam runs it
            shortcut.start_dir = "\"/usr/bin/\"";
            shortcut.launch_options = "run " + flatpak.toStdString();
            shortcut.flatpak_id = flatpak.toStdString();
        } else {
            shortcut.exe = '"' + QCoreApplication::applicationFilePath().toStdString() + '"';
            shortcut.start_dir = '"' + QCoreApplication::applicationDirPath().toStdString() + '"';
        }
        static constexpr std::pair<const char*, const char*> kArt[] = {
            {":/steam-capsule.png", "p.png"}, {":/steam-wide.png", ".png"}, {":/steam-hero.png", "_hero.png"},
            {":/steam-logo.png", "_logo.png"}, {":/d2d.png", "_icon.png"},
        };
        QStringList failed;
        int added = 0;
        for (const auto& config : d2d::steam::account_configs(to_path(QDir::homePath()))) {
            try {
                const QString appid = QString::number(d2d::steam::add_to_account(config, shortcut));
                const QString grid = from_path(config / "grid");
                bool art_ok = QDir().mkpath(grid);
                for (const auto& [resource, suffix] : kArt) {
                    if (!art_ok) break;   // past a failed write, the art already there stays
                    const QString target = grid + '/' + appid + suffix;
                    const QString staged = target + ".new";   // the old art stays until the new one is whole
                    QFile::remove(staged);
                    art_ok = QFile::copy(resource, staged)
                          && QFile::setPermissions(staged, QFile::ReadOwner | QFile::WriteOwner | QFile::ReadGroup | QFile::ReadOther)
                          && (!QFile::exists(target) || QFile::remove(target)) && QFile::rename(staged, target);
                    if (!art_ok) QFile::remove(staged);
                }
                if (art_ok) ++added;
                else failed << from_path(config) + ": " + tr("the shortcut is in, but its artwork couldn't be written to %1").arg(grid);
            } catch (const std::exception& error) {
                failed << from_path(config) + ": " + QString::fromUtf8(error.what());
            }
        }
        if (!failed.isEmpty())
            QMessageBox::warning(this, tr("Add to Steam"), tr("Could not update:\n%1").arg(failed.join('\n')));
        else if (added == 0)
            QMessageBox::warning(this, tr("Add to Steam"), tr("No Steam account found under %1.").arg(QDir::homePath()));
        else
            QMessageBox::information(this, tr("Add to Steam"),
                tr("D2Decomp is in Steam's library. Start Steam (or switch to Gaming Mode) to see it."));
    }

    // Not 1.14d: point the patch layer at a 1.14d patch installer. The
    // install is never touched; d2d reads the patched tables from the .exe.
    void pickPatch() {
        QFileDialog dlg(this, tr("LODPatch_114d.exe"), QDir::homePath(), tr("Patch installer (*.exe *.mpq)"));
        dlg.setFileMode(QFileDialog::ExistingFile);
        dlg.setOptions(macos_dlg_opts() | dlg.options());
#ifdef Q_OS_ANDROID
        dlg.setNameFilters({});   // Android's picker filters by MIME type, and an .exe has none it knows
#endif
        if (dlg.exec() != QDialog::Accepted || dlg.selectedFiles().isEmpty()) return;
#ifdef Q_OS_ANDROID
        // A content:// URI: copied beside the MPQs, where d2d can open it.
        const QString picked = copyIntoApp({ dlg.selectedFiles().first() });
        if (picked.isEmpty()) return;
#else
        const QString picked = dlg.selectedFiles().first();
#endif
        if (!picked.endsWith(".mpq", Qt::CaseInsensitive)) {
            try {
                (void)d2d::mpq::Archive::installer(to_path(picked));
            } catch (const std::exception&) {
                QMessageBox::warning(this, tr("Cannot open"),
                    tr("Not a Blizzard MPQ-appended installer (or corrupt): %1").arg(picked));
                return;
            }
        }
        patch_path_ = picked;
        persist();
        refresh();
    }

    // The session-only patch_d2.mpq stand-in (see overrideMpq_). Never
    // persisted: launch() hands it to d2d as $D2_PATCH_INSTALLER.
    void pickOverride() {
        QFileDialog dlg(this, tr("Override patch_d2.mpq"), QDir::homePath(), tr("MPQ archive (*.mpq)"));
        dlg.setFileMode(QFileDialog::ExistingFile);
        dlg.setOptions(macos_dlg_opts() | dlg.options());
        if (dlg.exec() != QDialog::Accepted || dlg.selectedFiles().isEmpty()) return;
        const QString picked = QFileInfo(dlg.selectedFiles().first()).absoluteFilePath();
        try {
            const d2d::mpq::Archive archive(to_path(picked));
        } catch (const std::exception&) {
            QMessageBox::warning(this, tr("Cannot open"), tr("Not an MPQ archive (or corrupt): %1").arg(picked));
            return;
        }
        override_mpq_ = picked;
        overrideMpq_->setText(tr("Patch override: %1").arg(QFileInfo(picked).fileName()));
        overrideMpq_->setToolTip(picked);
        clearOverride_->setEnabled(true);
        refresh();
    }

    void refresh() {
        const auto install = classify_dir(path_);
        const bool ok = install && d2d::install::usable(*install);
        QString msg;
        if (!install) {
            msg = path_.isEmpty() ? tr("⚠ No game data chosen. Pick an install, Search more places, or click Install.")
                                          : tr("⚠ No game data at this path. Click Install to set it up.");
        } else {
            msg = (ok ? tr("✓ ") : tr("⚠ ")) + QString::fromStdString(d2d::install::title(*install));
            if (source_.startsWith("detected:")) msg += tr("  (found: %1)").arg(source_.mid(9));
            const auto problem = QString::fromStdString(d2d::install::problem(*install));
            if (!problem.isEmpty()) msg += "\n" + problem;
        }
        const bool patched = !patch_path_.isEmpty() && QFileInfo(patch_path_).isFile();
        if (ok && !patch_path_.isEmpty())
            msg += "\n" + (patched ? tr("Patch layer: %1").arg(patch_path_) : tr("⚠ Patch layer missing: %1").arg(patch_path_));
        // d2d's own order: $D2_PATCH_INSTALLER (the override, else what d2d
        // inherits from us) when it names a file, else `patch =`. d2d reads a
        // relative one from the engine's folder, launch()'s working directory.
        const QString engine = engineBinaryPath();
        const auto as_d2d_reads = [&engine](const QString& path) {
            return path.isEmpty() || !QDir::isRelativePath(path) || engine.isEmpty() ? path : QFileInfo(engine).dir().filePath(path);
        };
        const QString patch_env = !override_mpq_.isEmpty() ? override_mpq_ : as_d2d_reads(qEnvironmentVariable("D2_PATCH_INSTALLER"));
        const QString patch_layer = !patch_env.isEmpty() && QFileInfo(patch_env).isFile() ? patch_env : as_d2d_reads(patch_path_);
        // Launch needs 1.14d's data, which d2d refuses to start without, and the d2d binary.
        const bool has_114d = ok && d2d::install::patch_problem(install->dir, to_path(patch_layer)).empty();
        status_->setText(msg);
        status_->setStyleSheet(has_114d ? "color: green;" : "color: orange;");
        fix_->setVisible(ok && !has_114d);
        launch_->setEnabled(has_114d && !engine.isEmpty());
        verify_->setEnabled(install.has_value());
        launch_->setToolTip(
            !ok              ? tr("Install the game first.")
          : !has_114d        ? tr("Not 1.14d: click \"Fix: use LODPatch_114d.exe...\" first.")
          : engine.isEmpty() ? tr("d2d not found beside the launcher.")
          : tr("Launch %1").arg(engine));
    }

    void openInstaller() {
        InstallerWizard wiz(path_, this);
        if (wiz.exec() == QDialog::Accepted) {
            source_ = "installed";
            patch_path_.clear();
            path_ = wiz.field("dest").toString();
            persist();
            fillList();
            refresh();
        }
    }

    // d2d reads `data` / `patch` from d2d.cfg, which persist() keeps current.
    // Config is flushed first, then the launcher gets out of the way; d2d
    // raises its own window (window.hpp) so it lands in front.
    bool launch() {
        if (!persist()) return false;
#ifdef Q_OS_ANDROID
        // SDL's activity, in its own process (":game", the manifest): Back
        // after d2d quits returns here. d2d reads the rest from d2d.cfg.
        const QJniObject context = QNativeInterface::QAndroidApplication::context();
        QJniObject intent("android/content/Intent");
        intent.callObjectMethod("setClassName", "(Landroid/content/Context;Ljava/lang/String;)Landroid/content/Intent;",
                                context.object(), QJniObject::fromString("org.libsdl.app.SDLActivity").object<jstring>());
        constexpr jint kNewTask = 0x10000000;   // Intent.FLAG_ACTIVITY_NEW_TASK: the context isn't an activity
        intent.callObjectMethod("addFlags", "(I)Landroid/content/Intent;", kNewTask);
        context.callMethod<void>("startActivity", "(Landroid/content/Intent;)V", intent.object());
        if (QJniEnvironment().checkAndClearExceptions()) {
            QMessageBox::warning(this, tr("Launch"), tr("Could not start d2d."));
            return false;
        }
        return true;
#else
        const QString engine = engineBinaryPath();
        auto* process = new QProcess(qApp);
        process->setProgram(engine);
        process->setWorkingDirectory(QFileInfo(engine).absolutePath());
        auto environment = QProcessEnvironment::systemEnvironment();
        bool environment_changed = false;
        if (crashReports_->isChecked() && *d2::kSentryDsn != '\0') {
            process->setArguments({ "--send-crash-reports" });
            environment.insert("SENTRY_DSN", QString::fromUtf8(d2::kSentryDsn));
            environment.insert("D2D_CRASH_NOTES", crashNotes_->text());
            environment_changed = true;
        }
        // d2d ranks $D2_PATCH_INSTALLER above d2d.cfg's `patch =` and the
        // install's patch_d2.mpq (main.cpp), so the override needs no switch.
        if (!override_mpq_.isEmpty()) {
            environment.insert("D2_PATCH_INSTALLER", QDir::toNativeSeparators(override_mpq_));
            environment_changed = true;
        }
        if (environment_changed) process->setProcessEnvironment(environment);
        // Under Steam's gamepad UI, stay alive until d2d exits: Steam ends
        // the session (and raises its own UI) when its child exits.
        const bool wait = steam_gamepad_ui();
        bool started = false;
        if (wait) {
            process->setProcessChannelMode(QProcess::ForwardedChannels);
            connect(process, &QProcess::finished, qApp, &QApplication::quit);
            process->start();
            started = process->waitForStarted();
        } else {
            started = process->startDetached();
        }
        if (!started || !wait) process->deleteLater();
        if (!started) {
            QMessageBox::warning(this, tr("Launch"), tr("Could not start %1").arg(engine));
            return false;
        }
        if (wait) hide(); else close();
        return true;
#endif
    }

    void fetchPatch() {
        const QString url = QString::fromUtf8(d2::kPatchUrl);
        if (url.isEmpty()) return;

        const QString suggested = QDir::homePath() + "/" +
            QFileInfo(QUrl(url).path()).fileName();
        QString dst = QFileDialog::getSaveFileName(
            this, tr("Save downloaded installer"),
            suggested.isEmpty() ? QDir::homePath() + "/patch.exe" : suggested);
        if (dst.isEmpty()) return;
        auto* file = new QFile(dst, this);
        if (!file->open(QIODevice::WriteOnly)) {
            QMessageBox::warning(this, tr("Cannot write"),
                tr("Cannot open %1 for writing.").arg(dst));
            file->deleteLater();
            return;
        }

        auto* mgr = new QNetworkAccessManager(this);
        QNetworkRequest req{QUrl(url)};
        req.setRawHeader("User-Agent", "d2d-launcher");
        auto* reply = mgr->get(req);

        auto* prog = new QProgressDialog(
            tr("Downloading patch installer..."), tr("Cancel"), 0, 0, this);
        prog->setWindowModality(Qt::WindowModal);
        prog->show();

        connect(reply, &QNetworkReply::downloadProgress, prog,
                [prog](qint64 got, qint64 total) {
            if (total > 0) { prog->setMaximum(int(total)); prog->setValue(int(got)); }
        });
        connect(reply, &QIODevice::readyRead, file,
                [reply, file] { file->write(reply->readAll()); });
        connect(prog, &QProgressDialog::canceled, reply, &QNetworkReply::abort);
        connect(reply, &QNetworkReply::finished, this,
                [this, reply, file, prog, dst] {
            file->write(reply->readAll());
            file->close();
            prog->close();
            prog->deleteLater();
            file->deleteLater();
            const bool ok = reply->error() == QNetworkReply::NoError;
            reply->deleteLater();
            if (!ok) {
                QMessageBox::warning(this, tr("Download failed"),
                    tr("Could not download the installer. Try a manual download."));
                return;
            }
            QMessageBox::information(this, tr("Download complete"),
                tr("Saved to %1.\n\nNow click \"Fix: use LODPatch_114d.exe...\" "
                   "and pick this file.").arg(dst));
        });
    }

    // d2d beside the launcher, beside the macOS .app bundle, or in the
    // build tree (apps/launcher → apps/d2d, incl. MSVC's Release/ dirs).
    static QString engineBinaryPath() {
#ifdef Q_OS_ANDROID
        return QStringLiteral("d2d");   // libmain.so in this APK, started by launch()
#else
        const QDir dir(QCoreApplication::applicationDirPath());
#ifdef Q_OS_WIN
        const QString name = "d2d.exe";
#else
        const QString name = "d2d";
#endif
        for (const auto* relative : {".", "../../..", "../../../../d2d", "../d2d", "../../d2d/Release", "../../d2d/Debug"}) {
            const QFileInfo info(dir.filePath(QString(relative) + "/" + name));
            if (info.isFile() && info.isExecutable()) return info.canonicalFilePath();
        }
        return {};
#endif
    }

#ifdef Q_OS_ANDROID
    // Every D2*.MPQ and LODPatch_114d.exe under `tree` (a content:// folder
    // pick) into the app's folder, which then is the install; and the
    // D2*.MPQs of every CD ISO there, each ISO copied in for the reader
    // (a path, not a URI), its MPQs taken out, and the copy removed.
    void importFolder(const QString& tree) {
        QStringList sources, isos;
        for (QDirIterator entry(tree, QDir::Files, QDirIterator::Subdirectories); entry.hasNext();) {
            entry.next();
            const QString name = entry.fileName();
            if (!mpq_target(name.toStdString()).empty() || name.compare("LODPatch_114d.exe", Qt::CaseInsensitive) == 0)
                sources << entry.filePath();
            else if (is_iso_path(name))
                isos << entry.filePath();
        }
        if (sources.isEmpty() && isos.isEmpty()) {
            QMessageBox::warning(this, tr("No game files"), tr("No D2*.MPQ files or CD ISOs in %1.").arg(tree));
            return;
        }
        if (!sources.isEmpty() && copyIntoApp(sources).isEmpty()) return;   // cancelled or failed: already said
        int from_isos = 0;
        for (const auto& iso : isos) {                                      // one with no D2 MPQs is passed over
            const QString local = copyIntoApp({ iso });
            if (local.isEmpty()) return;
            const int taken = mpqsFromIso(local);
            QFile::remove(local);
            if (taken < 0) return;
            from_isos += taken;
        }
        if (sources.isEmpty() && from_isos == 0) {
            QMessageBox::warning(this, tr("No game files"), tr("No D2*.MPQ files in the CD ISOs in %1.").arg(tree));
            return;
        }
        browsed(from_path(d2d::userdir::user_dir("d2d")));   // choose() takes a copied LODPatch_114d.exe
    }

    // The D2*.MPQs of the ISO at `iso` (in the app's folder) beside it, as
    // the wizard installs them (collect_from_iso, copy_one); one already
    // there at its size is kept. On a pool thread; this waits. How many it
    // holds (0 when it isn't one of the CDs), or -1 when one couldn't be written (said).
    int mpqsFromIso(const QString& iso) {
        const QString name = QFileInfo(iso).fileName();
        QProgressDialog dialog(tr("Taking the game files out of %1...").arg(name), QString(), 0, 0, this);
        dialog.setWindowModality(Qt::WindowModal);
        dialog.setMinimumDuration(0);
        struct Take { std::atomic<bool> finished{ false }, failed{ false }; std::atomic<int> taken{ 0 }; };
        auto take = std::make_shared<Take>();
        const auto dest = d2d::userdir::user_dir("d2d");
        QThreadPool::globalInstance()->start([take, path = to_path(iso), dest] {
            std::vector<InstallJob> jobs;
            collect_from_iso(path, jobs);
            for (const auto& job : jobs) {
                if (mpq_target(job.out_name).empty()) continue;   // the CDs' Game.exe and DLLs: d2d's own on Android
                const auto out = dest / job.out_name;
                std::error_code error;
                if ((!std::filesystem::exists(out, error) || std::filesystem::file_size(out, error) != job.size) && !copy_one(job, out)) {
                    take->failed = true;
                    break;
                }
                ++take->taken;
            }
            take->finished = true;
        });
        QEventLoop wait;
        QTimer tick;
        connect(&tick, &QTimer::timeout, &wait, [&] { if (take->finished) wait.quit(); });
        tick.start(50);
        wait.exec();
        tick.stop();
        dialog.reset();
        dialog.hide();
        if (take->failed) {
            QMessageBox::warning(this, tr("Copy failed"), tr("Could not write the game files from %1 (is the device full?).").arg(name));
            return -1;
        }
        return take->taken;
    }

    // No patch layer yet and LODPatch_114d.exe beside the MPQs (copied or
    // pushed there): that's the one. Android only: a PC install keeps its own.
    void adoptLodPatch() {
        if (!patch_path_.isEmpty()) return;
        const QDir dir(path_);
        const auto found = dir.entryList({ "LODPatch_114d.exe" }, QDir::Files);   // any case
        if (!found.isEmpty()) patch_path_ = dir.filePath(found.first());
    }

    // Copies `sources` (content:// URIs) into the app's folder under their
    // own names, MPQs lower-cased as the wizard does; a file already there
    // at the same size is kept. The last one's copy, or empty on cancel or
    // a failed copy. The copy runs on a pool thread, the dialog on this
    // one (a slow card doesn't stall it); this waits in a local event loop.
    QString copyIntoApp(const QStringList& sources) {
        // One copy at a time: its wait keeps the window live, and a second would write the same .part files.
        if (copying_) return {};
        copying_ = true;
        const std::unique_ptr<bool, void (*)(bool*)> done_copying(&copying_, [](bool* flag) { *flag = false; });
        const QString dest = from_path(d2d::userdir::user_dir("d2d"));
        QDir().mkpath(dest);
        qint64 total = 0;
        for (const auto& source : sources) total += QFileInfo(source).size();
        QProgressDialog dialog(tr("Copying game files..."), tr("Cancel"), 0, 1000, this);
        dialog.setWindowModality(Qt::WindowModal);
        dialog.setMinimumDuration(0);
        dialog.setAutoClose(false);
        dialog.setAutoReset(false);
        // What the worker and this thread share: the worker writes, the timer reads.
        struct Copy {
            std::atomic<qint64> done{ 0 };
            std::atomic<int> file{ 0 };            // the source being copied
            std::atomic<bool> cancel{ false }, finished{ false };
            enum Outcome : std::uint8_t { copied, cancelled, unopened, unwritten };
            std::atomic<Outcome> outcome{ copied };
        };
        auto copy = std::make_shared<Copy>();
        QStringList targets;
        for (const auto& source : sources) {
            const QString name = QFileInfo(source).fileName();
            const auto lower = mpq_target(name.toStdString());
            targets << dest + '/' + (lower.empty() ? name : QString::fromStdString(lower));
        }
        QThreadPool::globalInstance()->start([copy, sources, targets] {
            const auto finish = [&copy](Copy::Outcome outcome) { copy->outcome = outcome; copy->finished = true; };
            for (qsizetype index = 0; index < sources.size(); ++index) {
                copy->file = int(index);
                const QString& target = targets[index];
                QFile input(sources[index]), output(target + ".part");
                const qint64 size = QFileInfo(sources[index]).size();
                if (QFileInfo(target).size() == size) { copy->done += size; continue; }
                if (!input.open(QIODevice::ReadOnly) || !output.open(QIODevice::WriteOnly)) return finish(Copy::unopened);
                QByteArray chunk;
                while (!(chunk = input.read(1 << 20)).isEmpty()) {
                    if (output.write(chunk) != chunk.size()) break;
                    copy->done += chunk.size();
                    if (copy->cancel) { output.remove(); return finish(Copy::cancelled); }
                }
                output.close();
                if (output.error() != QFileDevice::NoError || QFileInfo(output.fileName()).size() != size
                    || (QFile::exists(target) && !QFile::remove(target)) || !output.rename(target)) {
                    output.remove();
                    return finish(Copy::unwritten);
                }
            }
            finish(Copy::copied);
        });
        QEventLoop wait;
        QTimer tick;
        int shown = -1;
        connect(&tick, &QTimer::timeout, &wait, [&] {
            if (copy->finished) wait.quit();
            // Cancelled: the worker stops at its next chunk; the dialog isn't touched again (a setValue would show it).
            if (dialog.wasCanceled()) { copy->cancel = true; return; }
            const int file = copy->file;
            if (file != std::exchange(shown, file) && file < sources.size())
                dialog.setLabelText(tr("Copying %1...").arg(QFileInfo(sources[file]).fileName()));
            dialog.setValue(total ? int(std::min<qint64>(copy->done * 1000 / total, 1000)) : 0);
        });
        tick.start(50);
        wait.exec();
        tick.stop();
        // A Cancel the timer didn't see before the worker finished: cancelled all the same. Read before
        // reset() (it clears it); close() would emit canceled() itself, so reset() (its show timer off) and hide().
        const bool cancelled = dialog.wasCanceled();
        dialog.reset();
        dialog.hide();
        if (cancelled) return {};
        const QString name = QFileInfo(sources.value(copy->file)).fileName();
        switch (copy->outcome.load()) {
        case Copy::copied: return targets.isEmpty() ? QString{} : targets.last();
        case Copy::cancelled: return {};
        case Copy::unopened:
            QMessageBox::warning(this, tr("Copy failed"), tr("Could not copy %1.").arg(name));
            return {};
        case Copy::unwritten:
            QMessageBox::warning(this, tr("Copy failed"), tr("Could not copy %1 (is the device full?).").arg(name));
            return {};
        }
        return {};
    }
#endif

    QString path_;   // the chosen game data dir
    QLabel* status_{};
    QPushButton* fix_{};
    QListWidget* found_{};
    QWidget* foundBox_{};
    std::vector<d2d::install::Install> installs_;
    QString patch_path_, source_ = "manual";
    QString override_mpq_;   // pickOverride's .mpq, this session only; empty if none
    QLabel* overrideMpq_{};
    QPushButton* pickOverride_{};
    QPushButton* clearOverride_{};
    QLabel* version_{};
    QPushButton* install_{};
    QPushButton* fetchBins_{};
    QPushButton* addToSteam_{};
    QPushButton* verify_{};
    std::shared_ptr<std::atomic<bool>> verify_cancel_;   // the running verify's Cancel
#ifdef Q_OS_ANDROID
    bool copying_ = false;                                // copyIntoApp's worker runs
#endif
    QPushButton* launch_{};
    QCheckBox* fullscreen_{};
    QCheckBox* widescreen_{};
    QComboBox* scaleMode_{};
    QComboBox* renderer_{};
    QComboBox* resolution_{};
    QCheckBox* skipVideo_{};
    QPushButton* gameOptions_{};
    QCheckBox* crashReports_{};
    QLineEdit* crashNotes_{};
    QPushButton* upgrade_{};
    Updater* updater_{};
    bool steam_retry_{};   // launchForSteam found nothing yet: try once after the scan
    Q_OBJECT
};

// ===========================================================================
// Entry point.
// ===========================================================================
int main(int argc, char** argv) try {
    QApplication app(argc, argv);
#ifdef Q_OS_ANDROID
    // Android's own style drew the list white under the theme's white text,
    // and its checkboxes as dots: Fusion, dark, draws both readably.
    QApplication::setStyle("Fusion");
    QPalette dark;
    dark.setColor(QPalette::Window, QColor(24, 24, 24));
    dark.setColor(QPalette::WindowText, Qt::white);
    dark.setColor(QPalette::Base, QColor(40, 40, 40));
    dark.setColor(QPalette::AlternateBase, QColor(48, 48, 48));
    dark.setColor(QPalette::Text, Qt::white);
    dark.setColor(QPalette::Button, QColor(56, 56, 56));
    dark.setColor(QPalette::ButtonText, Qt::white);
    dark.setColor(QPalette::Highlight, QColor(128, 24, 24));
    dark.setColor(QPalette::HighlightedText, Qt::white);
    dark.setColor(QPalette::Disabled, QPalette::Text, Qt::gray);
    dark.setColor(QPalette::Disabled, QPalette::ButtonText, Qt::gray);
    dark.setColor(QPalette::Disabled, QPalette::WindowText, Qt::gray);
    QApplication::setPalette(dark);
#endif
    QApplication::setWindowIcon(QIcon(":/d2d.png"));
    QApplication::setOrganizationName("D2Decomp");
    QApplication::setApplicationName("D2 Launcher");

#ifdef Q_OS_ANDROID
    // d2d.cfg where d2d's main looks (components/userdir), before anything reads it.
    if (const QString files = android_files_dir(); !files.isEmpty())
        qputenv("D2D_USER_DIR", files.toUtf8());
#endif

    MainWindow window;
#ifdef Q_OS_ANDROID
    window.showMaximized();
#else
    if (!steam_gamepad_ui() || !window.launchForSteam()) window.show();
#endif
    return app.exec();
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}

#include "main.moc"
