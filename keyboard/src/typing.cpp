/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#include "typing.h"

#include <QDir>
#include <QFile>
#include <QRegularExpression>
#include <QFileInfo>
#include <QStringList>

#include <algorithm>
#include <cmath>
#include <limits>

namespace
{
QString withCapital(QString word, bool capital)
{
    if (capital && !word.isEmpty()) {
        word[0] = word[0].toUpper();
    }
    return word;
}

// How far, in key sizes, touches usually land from the centre of the key they were meant for
constexpr double Spread = 0.42;
// Within this distance of the centre the key pressed is always the key you get
constexpr double Core = 0.3;
constexpr double LanguageWeight = 0.5;
constexpr double FrequencyWeight = 0.17;
// These apply when it is known which words fit the sentence, as logs of their probability
constexpr double SentenceWeight = 0.35;
constexpr double SentenceFrequency = 0.12;
// A real word is only replaced by one that is far likelier here, close to certain, and nearly the same
constexpr double SwapGain = 6;
constexpr double SwapCost = 1.0;
constexpr double SwapLikely = -1;
// Words that fit may be a little further from what was typed
constexpr double LimitBonus = 0.8;
constexpr double BonusLikely = -4.5;
// Cost of having meant a letter whose key is far from the touch
constexpr float FarLetter = 2.3;
constexpr double Never = 1e9;
}

static QStringList lines(const QString &path)
{
    QFile file(path);
    return file.open(QIODevice::ReadOnly) ? QString::fromUtf8(file.readAll()).split(QLatin1Char('\n'), Qt::SkipEmptyParts) : QStringList();
}

Typing::Typing(const QString &dir, const QString &shared, QObject *parent)
    : QObject(parent)
    , m_learnedPath(dir + QStringLiteral("/learned.txt"))
{
    // word <tab> count <tab> kind
    for (const QString &line : lines(shared + QStringLiteral("/words.txt"))) {
        const QStringList f = line.split(QLatin1Char('\t'));
        if (f.size() == 3) {
            const double count = f[1].toDouble();
            m_words.push_back({f[0].toLower(), f[0], count, std::log(count + 1), f[2].toInt(), f[2] == QLatin1String("1")});
        }
    }
    std::sort(m_words.begin(), m_words.end(), [](const Entry &a, const Entry &b) {
        return a.lower < b.lower;
    });
    m_sums.push_back(0);
    for (size_t i = 0; i < m_words.size(); ++i) {
        const Entry &e = m_words[i];
        m_sums.push_back(m_sums.back() + e.count + 0.1);
        m_maxLog = std::max(m_maxLog, e.logCount);
        m_index.insert(e.lower, i);
        const QString before = i > 0 ? m_words[i - 1].lower : QString();
        const auto differs = std::mismatch(e.lower.cbegin(), e.lower.cend(), before.cbegin(), before.cend()).first;
        m_steps.push_back({quint8(differs - e.lower.cbegin()), quint8(e.target ? e.lower.size() : 0)});
    }
    // typed <tab> meant. The first file is written by hand, and wins.
    for (const QString &line : lines(shared + QStringLiteral("/fixes.txt")) + lines(shared + QStringLiteral("/misspellings.txt"))) {
        const QStringList f = line.split(QLatin1Char('\t'));
        if (f.size() == 2 && !m_fixes.contains(f[0])) {
            m_fixes.insert(f[0], f[1]);
        }
    }
    loadLearned();
}

void Typing::loadLearned()
{
    const QStringList learned = lines(m_learnedPath);
    m_learned = QSet<QString>(learned.begin(), learned.end());
    m_insisted.clear();
    m_correctionKnown = false;
}

bool Typing::isWordChar(QChar c)
{
    return c.isLetter() || c == QLatin1Char('\'');
}

QString Typing::inCaseOf(const QString &typed, QString word)
{
    const auto letters = std::count_if(typed.cbegin(), typed.cend(), [](QChar c) {
        return c.isLetter();
    });
    if (letters > 1 && typed == typed.toUpper() && typed != typed.toLower()) { // not for the start of "I'm"
        return word.toUpper();
    }
    return withCapital(std::move(word), !typed.isEmpty() && typed[0].isUpper());
}

void Typing::setBlocked(Blocked blocked)
{
    if (blocked == m_blocked) {
        return;
    }
    m_blocked = blocked;
    m_correctionKnown = false;
    for (size_t i = 0; i < m_words.size(); ++i) {
        Entry &e = m_words[i];
        e.target = e.kind > 0 && e.kind <= blocked;
        m_steps[i].length = e.target ? e.lower.size() : 0;
    }
}

double Typing::weightBetween(const QString &prefix) const
{
    const auto less = [](const Entry &e, const QString &p) {
        return e.lower < p;
    };
    const auto from = std::lower_bound(m_words.begin(), m_words.end(), prefix, less);
    const auto to = std::lower_bound(from, m_words.end(), prefix + QChar(0xffff), less);
    return m_sums[to - m_words.begin()] - m_sums[from - m_words.begin()];
}

int Typing::pick(const QVariantList &letters)
{
    m_lastTouch.clear();
    const int n = letters.size() / 3;
    if (n == 0) {
        return -1;
    }
    const QString prefix = word().toLower();
    const double total = m_known && !m_literal ? weightBetween(prefix) : 0;

    int best = 0;
    int core = -1;
    double bestScore = Never;
    std::vector<double> distance(n);
    for (int i = 0; i < n; ++i) {
        const QString letter = letters[i * 3].toString().toLower();
        const double dx = letters[i * 3 + 1].toDouble();
        const double dy = letters[i * 3 + 2].toDouble();
        distance[i] = (dx * dx + dy * dy) / (2 * Spread * Spread);
        if (std::abs(dx) < Core && std::abs(dy) < Core) {
            core = i;
        }
        double score = distance[i];
        if (total > 0) {
            score -= LanguageWeight * std::log(weightBetween(prefix + letter) / total + 0.01);
        }
        if (score < bestScore) {
            bestScore = score;
            best = i;
        }
    }
    if (core >= 0) {
        best = core;
    }
    for (int i = 0; i < n; ++i) {
        const QString letter = letters[i * 3].toString().toLower();
        if (!letter.isEmpty()) {
            m_lastTouch.insert(letter[0], float(distance[i] - distance[best]));
        }
    }
    return best;
}

void Typing::setLiteral(bool literal)
{
    if (literal != m_literal) {
        m_literal = literal;
        reset(false);
    }
}

bool Typing::midWord() const
{
    if (m_literal) {
        return false;
    }
    const QString prefix = word().toLower();
    if (prefix.isEmpty()) {
        return m_known; // a word is about to start, so a second space is unlikely
    }
    if (m_learned.contains(prefix)) {
        return false;
    }
    const auto whole = m_index.constFind(prefix);
    if (whole == m_index.constEnd()) {
        return weightBetween(prefix) > 1;
    }
    // Whether a letter from the row above the space bar is much likelier here than a space
    double longer = 0;
    for (const QChar letter : QStringLiteral("zxcvbnm")) {
        longer += weightBetween(prefix + letter);
    }
    return m_words[*whole].count < 0.12 * longer;
}

void Typing::typed(const QString &text)
{
    if (m_literal) {
        return; // what goes into a password field or a terminal is not kept
    }
    m_correctionKnown = false;
    const bool opensQuote = m_known && m_word.empty() && text == QLatin1String("'");
    if (text.size() == 1 && isWordChar(text[0]) && (m_known || !m_word.empty()) && !opensQuote) {
        m_word.emplace_back(text[0], m_lastTouch);
    } else {
        reset(opensQuote || (!text.isEmpty() && (text.back().isSpace() || QStringLiteral("(\"").contains(text.back()))));
    }
    m_lastTouch.clear();
}

void Typing::backspace()
{
    m_correctionKnown = false;
    if (!m_word.empty()) {
        m_word.pop_back();
    } else {
        reset(false);
    }
}

void Typing::reset(bool atWordStart)
{
    m_correctionKnown = false;
    m_word.clear();
    m_known = atWordStart && !m_literal;
}

QString Typing::word() const
{
    QString result;
    for (const Letter &l : m_word) {
        result += l.c;
    }
    return result;
}

void Typing::learn(const QString &word)
{
    const QString lower = word.toLower();
    if (lower.isEmpty() || m_learned.contains(lower)) {
        return;
    }
    // Once is often just a slip
    if (!m_insisted.contains(lower)) {
        m_insisted.insert(lower);
        return;
    }
    m_learned.insert(lower);
    m_correctionKnown = false;
    QDir().mkpath(QFileInfo(m_learnedPath).path());
    QFile file(m_learnedPath);
    if (file.open(QIODevice::Append)) {
        file.write(lower.toUtf8() + '\n');
    }
}

QString Typing::suggestable(const QString &word) const
{
    const QString lower = word.toLower();
    const auto it = m_index.constFind(lower);
    if (it == m_index.cend() || !m_words[*it].target || (lower.size() == 1 && lower != QLatin1String("a") && lower != QLatin1String("i"))) {
        return {};
    }
    return m_words[*it].shown;
}

QStringList Typing::completions(int count) const
{
    const QString typed = word();
    const QString prefix = typed.toLower();
    if (prefix.isEmpty()) {
        return {};
    }
    std::vector<const Entry *> best;
    auto it = std::lower_bound(m_words.begin(), m_words.end(), prefix, [](const Entry &e, const QString &p) {
        return e.lower < p;
    });
    for (; it != m_words.end() && it->lower.startsWith(prefix); ++it) {
        if (!it->target || it->lower == prefix || it->count < 2) {
            continue;
        }
        const auto place = std::find_if(best.begin(), best.end(), [&](const Entry *e) {
            return e->count < it->count;
        });
        best.insert(place, &*it);
        if (int(best.size()) > count) {
            best.pop_back();
        }
    }
    QStringList result;
    for (const Entry *e : best) {
        result << inCaseOf(typed, e->shown);
    }
    return result;
}

Typing::Letter::Letter(QChar typed, const QHash<QChar, float> &touch)
    : c(typed)
    , lower(typed.toLower())
{
    costs.fill(FarLetter);
    for (auto it = touch.cbegin(); it != touch.cend(); ++it) {
        if (it.key().unicode() < costs.size()) {
            costs[it.key().unicode()] = std::clamp(0.45f + 0.4f * *it, 0.45f, FarLetter);
        }
    }
}

double Typing::Letter::cost(QChar meant) const
{
    return meant == lower ? 0 : meant.unicode() < costs.size() ? costs[meant.unicode()] : FarLetter;
}

/**
 * Damerau-Levenshtein distance from the typed letters to a word, with substitutions priced by how close the touch was
 * to the other key. It takes the word letter by letter, so words that start the same can share the work.
 */
class Typing::EditCost
{
public:
    explicit EditCost(const std::vector<Letter> &typed)
        : m_typed(typed)
        , m_width(typed.size() + 1)
        , m_extra(typed.size())
        , m_cost(m_width, 0)
        , m_lowest(1, 0)
    {
        for (size_t i = 0; i < typed.size(); ++i) {
            m_extra[i] = i > 0 && typed[i].lower == typed[i - 1].lower ? 0.7 : 1.2;
            m_cost[i + 1] = m_cost[i] + m_extra[i];
        }
    }

    /// Forgets all but the first @p count letters.
    void keep(int count)
    {
        m_letters = std::min(m_letters, count);
    }

    /// The number of letters that were added.
    int letters() const
    {
        return m_letters;
    }

    /// Adds the rest of @p word. Stops and returns false when no word that starts like this can cost @p limit or less.
    bool addRest(const QString &word, double limit)
    {
        while (m_letters < word.size()) {
            if (!add(word, m_letters++, limit)) {
                return false;
            }
        }
        return true;
    }

    /// The cost of the word whose letters were added.
    double total() const
    {
        return m_cost[(m_letters + 1) * m_width - 1];
    }

private:
    bool add(const QString &word, int j, double limit)
    {
        m_cost.resize((j + 2) * m_width);
        m_lowest.resize(j + 2);
        double *row = &m_cost[(j + 1) * m_width];
        const double *above = row - m_width;
        const double missing = missingCost(word, j);
        row[0] = above[0] + missing + (j == 0 ? 0.5 : 0);
        double lowest = row[0];
        for (size_t i = 1; i < m_width; ++i) {
            const Letter &letter = m_typed[i - 1];
            const double first = i == 1 && j == 0 && letter.lower != word[j] ? 0.4 : 0;
            row[i] = std::min({above[i - 1] + letter.cost(word[j]) + first, above[i] + missing, row[i - 1] + m_extra[i - 1]});
            if (swapped(word, j, i)) {
                row[i] = std::min(row[i], (above - m_width)[i - 2] + 0.8);
            }
            lowest = std::min(lowest, row[i]);
        }
        m_lowest[j + 1] = lowest;
        // Two swapped letters look two rows back
        return std::min(lowest, m_lowest[j]) <= limit;
    }

    static double missingCost(const QString &word, int j)
    {
        if (word[j] == QLatin1Char('\'')) {
            return 0.4;
        }
        return j > 0 && word[j] == word[j - 1] ? 0.7 : 1.1; // a doubled letter is easily missed
    }

    bool swapped(const QString &word, int j, size_t i) const
    {
        return i > 1 && j > 0 && m_typed[i - 1].lower == word[j - 1] && m_typed[i - 2].lower == word[j] && word[j] != word[j - 1];
    }

    const std::vector<Letter> &m_typed;
    const size_t m_width;
    std::vector<double> m_extra; // of each typed letter that is not in the word
    std::vector<double> m_cost; // a row for each letter of the word, and one before them
    std::vector<double> m_lowest; // in each row
    int m_letters = 0;
};

double Typing::editCost(const QString &target, double limit) const
{
    EditCost cost(m_word);
    return cost.addRest(target, limit) ? cost.total() : Never;
}

namespace
{
/// Accents take a long press, so they are never a slip. The dictionary has no words with them.
bool hasAccent(const QString &lower)
{
    return std::any_of(lower.cbegin(), lower.cend(), [](QChar c) {
        return c.unicode() > 127;
    });
}

/// How much a word of @p size letters may differ from what was typed.
double editLimit(qsizetype size)
{
    return size == 3 ? 1.15 : size == 4 ? 1.4 : size <= 6 ? 2.0 : 2.6;
}
}

QString Typing::correction(const Likelihoods &likely) const
{
    // The bar and the space after it ask the same question
    if (!m_correctionKnown || m_correctionLikely != likely) {
        m_correction = findCorrection(likely);
        m_correctionLikely = likely;
        m_correctionKnown = true;
    }
    return m_correction;
}

/// The word list does not have "'s" for each word: "Steam's" is right if "Steam" is.
bool Typing::isPossessive(const QString &lower) const
{
    const QString owner = lower.chopped(std::min<qsizetype>(2, lower.size()));
    return lower.endsWith(QLatin1String("'s")) && (m_index.contains(owner) || m_learned.contains(owner));
}

/// Without this, "unbanned" would turn into "banned". The word list cannot have each word with each prefix.
bool Typing::losesPrefix(const QString &lower, const QString &result) const
{
    if (result.isEmpty()) {
        return false;
    }
    static const QStringList prefixes{QStringLiteral("un"), QStringLiteral("re"), QStringLiteral("de"), QStringLiteral("dis"), QStringLiteral("non"),
                                      QStringLiteral("mis"), QStringLiteral("pre"), QStringLiteral("co"), QStringLiteral("ex"), QStringLiteral("bi"), QStringLiteral("up"),
                                      QStringLiteral("in"), QStringLiteral("im"), QStringLiteral("il"), QStringLiteral("ir")};
    return std::any_of(prefixes.cbegin(), prefixes.cend(), [&](const QString &prefix) {
        const QString rest = lower.mid(prefix.size());
        return lower.startsWith(prefix) && rest.size() >= 4 && m_index.contains(rest)
            && (!result.startsWith(prefix, Qt::CaseInsensitive) || result.compare(rest, Qt::CaseInsensitive) == 0);
    });
}

/// "sooo", "heyyy" and "coool" are meant that way. In "helllo" the finger only slipped.
static bool isStretched(const QString &lower)
{
    static const QRegularExpression stretched(QStringLiteral("([aeiouy])\\1\\1|(.)\\2\\2$"));
    return lower.contains(stretched);
}

QString Typing::findCorrection(const Likelihoods &likely) const
{
    const QString typed = word();
    const QString lower = typed.toLower();
    // Leave names and codes such as iPhone or HDMI alone
    const bool mixedCase = std::any_of(typed.cbegin() + std::min<qsizetype>(1, typed.size()), typed.cend(), [](QChar c) {
        return c.isUpper();
    });
    // An apostrophe at the end closes a quote, or belongs to a plural such as "dogs'"
    if (typed.isEmpty() || mixedCase || m_learned.contains(lower) || typed.back() == QLatin1Char('\'')) {
        return {};
    }
    QString result;
    if (const auto fix = m_fixes.constFind(lower); fix != m_fixes.constEnd()) {
        result = *fix;
    } else if (const auto known = m_index.constFind(lower); known != m_index.constEnd()) {
        result = likelierWord(lower, likely);
        if (result.isEmpty()) {
            result = m_words[*known].shown; // at most adds the capital of a name
        }
    } else if (typed.size() >= 3 && !hasAccent(lower) && !isStretched(lower)) {
        result = nearestWord(typed.size(), likely);
        if (isPossessive(lower) && !result.endsWith(QLatin1String("'s"))) {
            result.clear(); // but "wat's" can still become "what's"
        } else if (losesPrefix(lower, result)) {
            result.clear();
        }
    }
    result = withCapital(result, typed[0].isUpper());
    return result == typed ? QString() : result;
}

/// Stands in for the words that aren't among the likely ones.
static float leastLikely(const Likelihoods &likely)
{
    return likely.isEmpty() ? 0 : std::min(0.f, *std::min_element(likely.cbegin(), likely.cend()));
}

QString Typing::likelierWord(const QString &lower, const Likelihoods &likely) const
{
    if (lower.size() < 2) {
        return {};
    }
    QString result;
    const float own = likely.value(lower, leastLikely(likely));
    double bestScore = Never;
    for (auto it = likely.cbegin(); it != likely.cend(); ++it) {
        if (*it < SwapLikely || *it - own < SwapGain || std::abs(it.key().size() - lower.size()) > 1) {
            continue;
        }
        // A word that is spelled right never turns into an offensive one
        const auto entry = m_index.constFind(it.key());
        const QString shown = entry != m_index.cend() && m_words[*entry].kind == 1 ? suggestable(it.key()) : QString();
        const double cost = shown.isEmpty() ? Never : editCost(it.key(), SwapCost);
        if (cost <= SwapCost && cost - SentenceWeight * *it < bestScore) {
            bestScore = cost - SentenceWeight * *it;
            result = shown;
        }
    }
    return result;
}

QString Typing::nearestWord(int size, const Likelihoods &likely) const
{
    const Entry *best = nullptr;
    double bestScore = Never;
    const double limit = editLimit(size);
    const double weight = likely.isEmpty() ? FrequencyWeight : SentenceFrequency;
    const auto consider = [&](const Entry &e, double cost, double unlikely) {
        const double score = cost + weight * (m_maxLog - e.logCount) + unlikely;
        if (score < bestScore) {
            bestScore = score;
            best = &e;
        }
    };

    for (auto it = likely.cbegin(); it != likely.cend(); ++it) {
        const auto entry = m_index.constFind(it.key());
        if (entry != m_index.cend() && m_words[*entry].target && std::abs(it.key().size() - size) <= 2) {
            const double allowed = limit + (*it > BonusLikely ? LimitBonus : 0);
            const double cost = editCost(it.key(), allowed);
            if (cost <= allowed) {
                consider(m_words[*entry], cost, -SentenceWeight * *it);
            }
        }
    }

    const double unlikely = -SentenceWeight * leastLikely(likely);
    EditCost cost(m_word);
    int hopeless = std::numeric_limits<int>::max(); // no word that shares this many letters with the last one can win
    for (size_t i = 0; i < m_steps.size(); ++i) {
        const Step &step = m_steps[i];
        cost.keep(step.shared);
        if (step.shared >= hopeless) {
            continue;
        }
        hopeless = std::numeric_limits<int>::max();
        if (step.length == 0 || std::abs(step.length - size) > 2) {
            continue;
        }
        const Entry &e = m_words[i];
        if (!cost.addRest(e.lower, std::min(limit, bestScore - unlikely))) {
            hopeless = cost.letters();
        } else if (cost.total() <= limit && !likely.contains(e.lower)) {
            consider(e, cost.total(), unlikely);
        }
    }
    return best ? best->shown : QString();
}

#include "moc_typing.cpp"
