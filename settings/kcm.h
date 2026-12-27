// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <KQuickConfigModule>
#include <KSharedConfig>

#include <QProcess>
#include <QTimer>
#include <QVariantList>

/// Every change takes effect at once, so there is no Apply button.
class LegionTouchKcm : public KQuickConfigModule
{
    Q_OBJECT
    Q_PROPERTY(bool autocorrect READ autocorrect WRITE setAutocorrect NOTIFY changed)
    Q_PROPERTY(bool suggestions READ suggestions WRITE setSuggestions NOTIFY changed)
    Q_PROPERTY(bool hideForPhysicalKeyboard READ hideForPhysicalKeyboard WRITE setHideForPhysicalKeyboard NOTIFY changed)
    /// The offensive words that are not suggested: "all", "slurs" or "none"
    Q_PROPERTY(QString blockedWords READ blockedWords WRITE setBlockedWords NOTIFY changed)
    Q_PROPERTY(QVariantList models READ models NOTIFY changed)
    Q_PROPERTY(QStringList learned READ learned NOTIFY changed)
    /// Whether llama-server is installed
    Q_PROPERTY(bool canPredict READ canPredict CONSTANT)
    /// The model being downloaded, how far that is, and what went wrong the last time
    Q_PROPERTY(QString downloading READ downloading NOTIFY progressChanged)
    Q_PROPERTY(double progress READ progress NOTIFY progressChanged)
    Q_PROPERTY(QString error READ error NOTIFY progressChanged)

public:
    LegionTouchKcm(QObject *parent, const KPluginMetaData &data);
    ~LegionTouchKcm() override;

    bool autocorrect() const;
    void setAutocorrect(bool on);
    bool suggestions() const;
    void setSuggestions(bool on);
    bool hideForPhysicalKeyboard() const;
    void setHideForPhysicalKeyboard(bool on);
    QString blockedWords() const;
    void setBlockedWords(const QString &blocked);
    QVariantList models() const;
    QStringList learned() const;
    bool canPredict() const;
    QString downloading() const;
    double progress() const;
    QString error() const;

    Q_INVOKABLE void choose(const QString &model);
    Q_INVOKABLE void cancel();
    /// Returns whether it is a word that the keyboard can learn.
    Q_INVOKABLE bool addWord(const QString &word);
    Q_INVOKABLE void removeWord(const QString &word);

Q_SIGNALS:
    void changed();
    void progressChanged();

private:
    void write(const char *key, const QVariant &value);
    void writeLearned(const QStringList &words);
    void refresh();

    KSharedConfig::Ptr m_config;
    QVariantList m_models;
    QProcess m_job;
    QTimer m_poll;
    QString m_downloading;
    QString m_part;
    QString m_error;
    qint64 m_size = 0;
    bool m_cancelled = false;
};
