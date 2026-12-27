/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#pragma once

#include <QHash>
#include <QObject>
#include <QSet>
#include <QStringList>
#include <QVariantList>

#include <array>
#include <vector>

/// Words that fit the sentence, in lower case, with the log of their probability.
using Likelihoods = QHash<QString, float>;

/**
 * Word model shared by key picking (which key did this touch mean?) and autocorrect.
 */
class Typing : public QObject
{
    Q_OBJECT

public:
    /// The offensive words that are not suggested, completed or corrected to.
    enum Blocked {
        SwearWordsAndSlurs = 1,
        Slurs,
        Nothing,
    };

    /// @p dir holds the user's own files, @p shared the ones that come with the keyboard.
    explicit Typing(const QString &dir, const QString &shared, QObject *parent = nullptr);

    /**
     * Picks the intended letter for a touch. @p letters holds the nearby keys as a flat list of
     * character, dx, dy; the offsets run from the key's centre to the touch, in key sizes.
     * Returns the index of the chosen key.
     */
    Q_INVOKABLE int pick(const QVariantList &letters);

    /// Whether the letters so far are most likely part of a longer word, so a space is unlikely.
    Q_INVOKABLE bool midWord() const;

    void typed(const QString &text);
    void backspace();
    /// Reads the learned words again, after the settings page has changed them.
    void loadLearned();
    void setBlocked(Blocked blocked);
    /// Takes touches as they are, without guessing at words or keeping them. For passwords, terminals and other languages.
    void setLiteral(bool literal);
    /// Forgets the current word. @p atWordStart: whether the next letter is known to begin a word.
    void reset(bool atWordStart);

    QString word() const;
    /**
     * The replacement for the current word, or a null string to leave it alone.
     * If @p likely is empty, only general word frequency counts.
     */
    QString correction(const Likelihoods &likely = {}) const;
    /// The most likely words that start with the current one.
    QStringList completions(int count) const;
    /// How to write @p word if it is one that may be suggested, or a null string.
    QString suggestable(const QString &word) const;
    /// The user insisted on this spelling. The second time, it is never corrected again.
    void learn(const QString &word);

    static bool isWordChar(QChar c);
    /// @p word with a capital, or all in capitals, if @p typed is.
    static QString inCaseOf(const QString &typed, QString word);

private:
    struct Entry {
        QString lower;
        QString shown;
        double count;
        double logCount;
        int kind; // 0: never suggested, 1: ordinary, 2: swear word, 3: slur
        bool target; // whether it may be suggested
    };
    struct Letter {
        Letter(QChar typed, const QHash<QChar, float> &touch);
        double cost(QChar meant) const;

        QChar c;
        QChar lower;
        std::array<float, 128> costs; // of having meant another letter; a table, as each search reads it very often
    };

    /// What a search through all words needs to know of each, small so that it stays in the processor's cache.
    struct Step {
        quint8 shared; // how many of its first letters are the same as in the word before it
        quint8 length; // 0 if it may not be suggested
    };
    class EditCost;

    double weightBetween(const QString &prefix) const;
    double editCost(const QString &target, double limit) const;
    bool isPossessive(const QString &lower) const;
    bool losesPrefix(const QString &lower, const QString &result) const;
    QString findCorrection(const Likelihoods &likely) const;
    /// A real word was typed, but perhaps not the one meant: "form" for "from".
    QString likelierWord(const QString &lower, const Likelihoods &likely) const;
    /// The dictionary word closest to the @p size letters typed, or a null string.
    QString nearestWord(int size, const Likelihoods &likely) const;

    std::vector<Entry> m_words; // sorted by lower
    std::vector<double> m_sums;
    QHash<QString, int> m_index;
    std::vector<Step> m_steps; // one for each of m_words
    QHash<QString, QString> m_fixes;
    QSet<QString> m_learned;
    QSet<QString> m_insisted;
    QString m_learnedPath;
    std::vector<Letter> m_word;
    QHash<QChar, float> m_lastTouch;
    bool m_known = true;
    bool m_literal = false;
    double m_maxLog = 0;
    Blocked m_blocked = SwearWordsAndSlurs;

    // The last answer of correction()
    mutable bool m_correctionKnown = false;
    mutable Likelihoods m_correctionLikely;
    mutable QString m_correction;
};
