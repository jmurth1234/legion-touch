// SPDX-License-Identifier: GPL-2.0-or-later
#include "kcm.h"

#include <KConfigGroup>
#include <KLocalizedString>
#include <KPluginFactory>

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QRegularExpression>
#include <QSaveFile>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

K_PLUGIN_CLASS_WITH_JSON(LegionTouchKcm, "kcm_legiontouch.json")

static QString dataDir()
{
    return qEnvironmentVariable("LEGION_KEYBOARD_DATA", QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + u"/legion-keyboard"_s);
}

static const QString Tool = u"legion-touch-prediction"_s;

LegionTouchKcm::LegionTouchKcm(QObject *parent, const KPluginMetaData &data)
    : KQuickConfigModule(parent, data)
    , m_config(KSharedConfig::openConfig(u"legion-keyboardrc"_s))
{
    setButtons(NoAdditionalButton);
    m_poll.setInterval(300);
    connect(&m_poll, &QTimer::timeout, this, &LegionTouchKcm::progressChanged);
    connect(&m_job, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) {
        m_poll.stop();
        if (!m_cancelled && (status != QProcess::NormalExit || code != 0)) {
            m_error = i18n("The model could not be downloaded. Check the connection and try again.");
        }
        m_downloading.clear();
        refresh();
        Q_EMIT progressChanged();
    });
    refresh();
}

LegionTouchKcm::~LegionTouchKcm()
{
    m_job.disconnect(this); // the page is half gone when the job ends
    cancel();
    m_job.waitForFinished(1000);
}

void LegionTouchKcm::refresh()
{
    QProcess list;
    list.start(Tool, {u"list"_s});
    list.waitForFinished(3000);
    QFile use(dataDir() + u"/model/use"_s);
    const QString now = use.open(QIODevice::ReadOnly) ? QString::fromUtf8(use.readAll()).trimmed() : QString();
    m_models.clear();
    bool any = false;
    const QStringList lines = QString::fromUtf8(list.readAllStandardOutput()).split(u'\n', Qt::SkipEmptyParts);
    for (const QString &line : lines) {
        const QStringList f = line.split(u'|');
        if (f.size() != 7) {
            continue;
        }
        const bool used = f[1] == now && !f[6].isEmpty();
        any |= used;
        m_models << QVariantMap{{u"name"_s, f[0]}, {u"file"_s, f[1]}, {u"size"_s, f[2].toInt()}, {u"memory"_s, f[3].toInt()}, {u"about"_s, f[4]},
                                {u"suited"_s, !f[5].isEmpty()}, {u"present"_s, !f[6].isEmpty()}, {u"used"_s, used}};
    }
    m_models << QVariantMap{{u"name"_s, u"off"_s}, {u"about"_s, i18n("Off: suggest from the dictionary only")}, {u"size"_s, 0}, {u"memory"_s, 0},
                            {u"suited"_s, false}, {u"present"_s, true}, {u"used"_s, !any}};
    Q_EMIT changed();
}

void LegionTouchKcm::choose(const QString &model)
{
    if (m_job.state() != QProcess::NotRunning) {
        return;
    }
    m_error.clear();
    m_cancelled = false;
    for (const QVariant &v : std::as_const(m_models)) {
        const QVariantMap m = v.toMap();
        if (m[u"name"_s] == model && !m[u"present"_s].toBool()) {
            m_downloading = model;
            m_size = m[u"size"_s].toLongLong() * 1000000;
            m_part = dataDir() + u"/model/"_s + m[u"file"_s].toString() + u".part"_s;
            m_poll.start();
        }
    }
    m_job.start(Tool, {model});
    Q_EMIT progressChanged();
}

void LegionTouchKcm::cancel()
{
    if (m_job.state() != QProcess::NotRunning) {
        m_cancelled = true;
        // The script's own child does the downloading
        QProcess::execute(u"pkill"_s, {u"-P"_s, QString::number(m_job.processId())});
        m_job.kill();
    }
}

void LegionTouchKcm::write(const char *key, const QVariant &value)
{
    KConfigGroup(m_config, u"General"_s).writeEntry(key, value, KConfig::Notify);
    m_config->syncNow();
    Q_EMIT changed();
}

bool LegionTouchKcm::autocorrect() const
{
    return KConfigGroup(m_config, u"General"_s).readEntry("Autocorrect", true);
}

void LegionTouchKcm::setAutocorrect(bool on)
{
    write("Autocorrect", on);
}

bool LegionTouchKcm::suggestions() const
{
    return KConfigGroup(m_config, u"General"_s).readEntry("Suggestions", true);
}

void LegionTouchKcm::setSuggestions(bool on)
{
    write("Suggestions", on);
}

bool LegionTouchKcm::hideForPhysicalKeyboard() const
{
    return KConfigGroup(m_config, u"General"_s).readEntry("HideForPhysicalKeyboard", true);
}

void LegionTouchKcm::setHideForPhysicalKeyboard(bool on)
{
    write("HideForPhysicalKeyboard", on);
}

QString LegionTouchKcm::blockedWords() const
{
    return KConfigGroup(m_config, u"General"_s).readEntry("BlockedWords", u"all"_s);
}

void LegionTouchKcm::setBlockedWords(const QString &blocked)
{
    write("BlockedWords", blocked);
}

QVariantList LegionTouchKcm::models() const
{
    return m_models;
}

QStringList LegionTouchKcm::learned() const
{
    QFile file(dataDir() + u"/learned.txt"_s);
    QStringList words = file.open(QIODevice::ReadOnly) ? QString::fromUtf8(file.readAll()).split(u'\n', Qt::SkipEmptyParts) : QStringList();
    words.removeDuplicates();
    words.sort(Qt::CaseInsensitive);
    return words;
}

void LegionTouchKcm::writeLearned(const QStringList &words)
{
    QDir().mkpath(dataDir());
    QSaveFile file(dataDir() + u"/learned.txt"_s);
    if (file.open(QIODevice::WriteOnly)) {
        file.write(words.isEmpty() ? QByteArray() : words.join(u'\n').toUtf8() + '\n');
        file.commit();
    }
    // Any change to the settings makes the keyboard read the words again
    KConfigGroup(m_config, u"General"_s).writeEntry("LearnedChanged", QDateTime::currentMSecsSinceEpoch(), KConfig::Notify);
    m_config->syncNow();
    Q_EMIT changed();
}

bool LegionTouchKcm::addWord(const QString &word)
{
    static const QRegularExpression whole(u"^[\\p{L}']+$"_s);
    const QString lower = word.trimmed().toLower().replace(u'\u2019', u'\'');
    if (!lower.contains(whole)) {
        return false;
    }
    if (const QStringList words = learned(); !words.contains(lower)) {
        writeLearned(words + QStringList{lower});
    }
    return true;
}

void LegionTouchKcm::removeWord(const QString &word)
{
    QStringList words = learned();
    words.removeAll(word);
    writeLearned(words);
}

bool LegionTouchKcm::canPredict() const
{
    return !QStandardPaths::findExecutable(u"llama-server"_s).isEmpty();
}

QString LegionTouchKcm::downloading() const
{
    return m_downloading;
}

double LegionTouchKcm::progress() const
{
    return m_downloading.isEmpty() || m_size == 0 ? 0 : std::min(1.0, double(QFileInfo(m_part).size()) / m_size);
}

QString LegionTouchKcm::error() const
{
    return m_error;
}

#include "kcm.moc"
#include "moc_kcm.cpp"
