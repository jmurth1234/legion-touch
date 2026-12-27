/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#pragma once

#include "typing.h"

#include <QElapsedTimer>
#include <QByteArray>
#include <QObject>
#include <QProcess>
#include <QStringList>
#include <QTimer>

class QLocalSocket;

/**
 * Predicts words with a small language model, run by llama-server in a process of its own.
 *
 * It starts when the keyboard is used and stops when that ends or a game runs. Text only goes over
 * a socket in the user's runtime directory, and none of it is written down. Without llama-server or
 * the model file, this does nothing.
 */
class Predictor : public QObject
{
    Q_OBJECT

public:
    explicit Predictor(const QString &dir, QObject *parent = nullptr);
    ~Predictor() override;

    /// Asks which words may follow @p text, unless that is known already. predicted() follows.
    void ask(const QString &text);
    /// Tokens that may follow @p text, likeliest first; empty while unknown.
    QStringList after(const QString &text) const;
    /// The same in lower case, with the log of each one's probability.
    Likelihoods likelihoods(const QString &text) const;
    /// Whether an answer can be expected shortly.
    bool isReady() const;

    static bool gameRunning();

Q_SIGNALS:
    void predicted();

private:
    void start();
    void stop();
    void checkHealth();
    void sendNext();
    void request(const QByteArray &http, int timeout, const std::function<void(const QByteArray &body)> &done);

    /// The model that legion-touch-prediction has chosen, or nothing if prediction is off.
    QString chosenModel() const;

    const QString m_dir;
    QString m_model;
    QString m_program;
    QString m_socketPath;
    QProcess m_server;
    QTimer m_idle;
    QTimer m_gameWatch;
    bool m_ready = false;
    bool m_busy = false;
    int m_failures = 0; ///< in a row, of m_model
    QElapsedTimer m_refused; ///< since the server was last not started, or failed
    int m_session = 0;
    QString m_wanted;
    QString m_known;
    QStringList m_answer;
    Likelihoods m_likelihoods;
};
