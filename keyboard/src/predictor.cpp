/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#include "predictor.h"
#include "games.h"
#include "logging.h"
#include "typing.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLocalSocket>
#include <QRegularExpression>
#include <QStandardPaths>

#include <csignal>
#include <fcntl.h>
#include <sys/prctl.h>
#include <unistd.h>

using namespace Qt::StringLiterals;

namespace
{
constexpr int IdleMs = 5 * 60 * 1000;
constexpr int GameCheckMs = 3000;
constexpr int AnswerMs = 1500;
constexpr int MaxFailures = 3;
constexpr qint64 SpareKb = 500 * 1024; // to leave free besides the model, for its working memory and other apps

QByteArray contents(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
}

bool enoughMemory(const QString &model)
{
    static const QRegularExpression available(u"MemAvailable:\\s+(\\d+)"_s);
    const auto match = available.match(QString::fromLatin1(contents(u"/proc/meminfo"_s)));
    return !match.hasMatch() || match.captured(1).toLongLong() > QFileInfo(model).size() / 1024 + SpareKb;
}

bool isGameProcess(const QString &pid)
{
    const QString process = "/proc/"_L1 + pid;
    return Games::isCommand(contents(process + "/cmdline"_L1).split('\0'), contents(process + "/comm"_L1));
}

// Games started from the app menu, going by their category
bool isGameUnit(const QString &unit)
{
    const QString id = Games::appOfUnit(unit);
    if (id.isEmpty()) {
        return false;
    }
    static QHash<QString, bool> known;
    if (const auto it = known.constFind(id); it != known.cend()) {
        return *it;
    }
    const QString entry = QStandardPaths::locate(QStandardPaths::ApplicationsLocation, id + ".desktop"_L1);
    return *known.insert(id, Games::isApp(id, QString::fromUtf8(contents(entry))));
}
}

Predictor::Predictor(const QString &dir, QObject *parent)
    : QObject(parent)
    , m_dir(dir + "/model/"_L1)
    , m_socketPath(u"%1/legion-keyboard-%2.sock"_s.arg(QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation)).arg(getpid()))
{
    m_idle.setSingleShot(true);
    m_idle.setInterval(IdleMs);
    connect(&m_idle, &QTimer::timeout, this, &Predictor::stop);
    m_gameWatch.setInterval(GameCheckMs);
    connect(&m_gameWatch, &QTimer::timeout, this, [this] {
        if (chosenModel() != m_model) {
            stop(); // the next word starts the new one
        } else if (gameRunning()) {
            qCDebug(PlasmaKeyboard) << "A game is running, stopping word prediction";
            stop();
        }
    });
    m_server.setStandardOutputFile(QProcess::nullDevice());
    m_server.setStandardErrorFile(QProcess::nullDevice());
    m_server.setChildProcessModifier([] {
        prctl(PR_SET_PDEATHSIG, SIGKILL); // never outlive the keyboard
        // If memory runs out, this should be the first to go
        if (const int score = open("/proc/self/oom_score_adj", O_WRONLY | O_CLOEXEC); score >= 0) {
            [[maybe_unused]] const auto written = write(score, "900", 3);
            close(score);
        }
    });
    const auto failed = [this] {
        if (m_gameWatch.isActive()) { // not stopped on purpose
            ++m_failures;
            m_refused.start();
            qCWarning(PlasmaKeyboard) << "Word prediction stopped unexpectedly";
            stop();
        }
    };
    connect(&m_server, &QProcess::finished, this, failed);
    connect(&m_server, &QProcess::errorOccurred, this, [failed](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) {
            failed();
        }
    });
}

Predictor::~Predictor()
{
    stop();
    m_server.waitForFinished(500);
}

bool Predictor::gameRunning()
{
    const uint user = getuid();
    const QString units = u"/sys/fs/cgroup/user.slice/user-%1.slice/user@%1.service/app.slice"_s.arg(user);
    const QStringList apps = QDir(units).entryList({u"app-*"_s}, QDir::Dirs);
    if (std::any_of(apps.begin(), apps.end(), isGameUnit)) {
        return true;
    }
    const QFileInfoList processes = QDir(u"/proc"_s).entryInfoList({u"[1-9]*"_s}, QDir::Dirs);
    return std::any_of(processes.begin(), processes.end(), [user](const QFileInfo &process) {
        return process.ownerId() == user && isGameProcess(process.fileName());
    });
}

QString Predictor::chosenModel() const
{
    const QString name = QString::fromUtf8(contents(m_dir + "use"_L1)).trimmed();
    return name.isEmpty() || name.contains(u'/') || !QFile::exists(m_dir + name) ? QString() : m_dir + name;
}

bool Predictor::isReady() const
{
    return m_ready;
}

void Predictor::start()
{
    if (m_server.state() != QProcess::NotRunning) {
        return;
    }
    // Asked on every key, so don't look again each time
    if (m_refused.isValid() && m_refused.elapsed() < GameCheckMs) {
        return;
    }
    if (const QString model = chosenModel(); model != m_model) {
        m_model = model;
        m_failures = 0;
    }
    if (m_program.isEmpty()) { // it can be installed at any time
        m_program = QStandardPaths::findExecutable(u"llama-server"_s);
    }
    if (m_program.isEmpty() || m_model.isEmpty() || m_failures >= MaxFailures || !enoughMemory(m_model) || gameRunning()) {
        m_refused.start();
        return;
    }
    m_refused.invalidate();
    QFile::remove(m_socketPath);
    ++m_session;
    m_gameWatch.start();
    m_server.start(m_program,
                   {u"-m"_s, m_model, u"--host"_s, m_socketPath, u"-c"_s, u"512"_s, u"-np"_s, u"1"_s, u"-t"_s, u"2"_s, u"-ngl"_s, u"0"_s,
                    u"--no-slots"_s, u"--no-ui"_s, u"--offline"_s, u"--cache-ram"_s, u"0"_s, u"--log-disable"_s});
    checkHealth();
}

void Predictor::stop()
{
    m_idle.stop();
    m_gameWatch.stop();
    ++m_session;
    m_ready = false;
    m_busy = false;
    m_wanted.clear();
    m_known.clear();
    m_answer.clear();
    m_likelihoods.clear();
    if (m_server.state() != QProcess::NotRunning) {
        m_server.kill(); // it has nothing to save
    }
    QFile::remove(m_socketPath);
}

void Predictor::request(const QByteArray &http, int timeout, const std::function<void(const QByteArray &)> &done)
{
    auto socket = new QLocalSocket(this);
    auto finish = [this, socket, done, session = m_session] {
        if (socket->property("done").toBool()) {
            return;
        }
        socket->setProperty("done", true);
        const QByteArray reply = socket->readAll();
        socket->deleteLater();
        if (session == m_session) {
            const qsizetype body = reply.indexOf("\r\n\r\n");
            done(body > 0 && reply.startsWith("HTTP/1.1 200") ? reply.mid(body + 4) : QByteArray());
        }
    };
    connect(socket, &QLocalSocket::disconnected, this, finish);
    connect(socket, &QLocalSocket::errorOccurred, this, finish, Qt::QueuedConnection);
    QTimer::singleShot(timeout, socket, finish);
    connect(socket, &QLocalSocket::connected, socket, [socket, http] {
        socket->write(http);
    });
    socket->connectToServer(m_socketPath);
}

void Predictor::checkHealth()
{
    request("GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n", 1000, [this](const QByteArray &body) {
        if (!body.isEmpty()) {
            m_ready = true;
            sendNext();
        } else {
            QTimer::singleShot(100, this, [this, session = m_session] {
                if (session == m_session) {
                    checkHealth();
                }
            });
        }
    });
}

void Predictor::ask(const QString &text)
{
    m_idle.start();
    start();
    m_wanted = text;
    sendNext();
}

QStringList Predictor::after(const QString &text) const
{
    return text == m_known ? m_answer : QStringList();
}

Likelihoods Predictor::likelihoods(const QString &text) const
{
    return text == m_known ? m_likelihoods : Likelihoods();
}

void Predictor::sendNext()
{
    if (!m_ready || m_busy || m_wanted.isEmpty() || m_wanted == m_known) {
        return;
    }
    m_busy = true;
    const QString text = m_wanted;
    // Moving the start in steps lets the server reuse most of its work from word to word
    QString recent = text.mid(std::max<qsizetype>(0, (text.size() - 300 + 149) / 150 * 150));
    if (recent.size() < text.size()) {
        recent = recent.mid(recent.indexOf(u' ') + 1);
    }
    const bool newLine = recent.endsWith(u'\n');
    while (!recent.isEmpty() && recent.back().isSpace()) {
        recent.chop(1);
    }
    const QJsonObject question{{u"prompt"_s, QString("Chat messages between friends:\n"_L1 + recent + (newLine ? "\n"_L1 : ""_L1))},
                               {u"n_predict"_s, 1},
                               {u"n_probs"_s, 2000},
                               {u"cache_prompt"_s, true},
                               {u"temperature"_s, 0}};
    const QByteArray body = QJsonDocument(question).toJson(QJsonDocument::Compact);
    request("POST /completion HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: "
                + QByteArray::number(body.size()) + "\r\n\r\n" + body,
            AnswerMs,
            [this, text, newLine](const QByteArray &reply) {
                m_busy = false;
                m_known = text; // even without an answer, so that it isn't asked over and over
                m_answer.clear();
                m_likelihoods.clear();
                const QJsonArray tokens =
                    QJsonDocument::fromJson(reply)[u"completion_probabilities"_s][0][u"top_logprobs"_s].toArray();
                if (!tokens.isEmpty()) {
                    m_failures = 0; // it works, so memory may just have run out before
                }
                for (const QJsonValue &token : tokens) {
                    const QString word = token[u"token"_s].toString();
                    // A token without a space would carry on the word before it
                    if (word.startsWith(u' ') != newLine && !word.trimmed().isEmpty()) {
                        m_answer << word.trimmed();
                        const QString lower = word.trimmed().toLower();
                        if (!m_likelihoods.contains(lower) && std::all_of(lower.begin(), lower.end(), Typing::isWordChar)) {
                            m_likelihoods.insert(lower, token[u"logprob"_s].toDouble());
                        }
                    }
                }
                Q_EMIT predicted();
                sendNext();
            });
}

#include "moc_predictor.cpp"
