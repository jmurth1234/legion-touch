// SPDX-License-Identifier: GPL-3.0-only
// Corrections, suggestions and key picking, with the word list that is shipped.
#include "typing.h"

#include <QElapsedTimer>
#include <QFile>
#include <QTemporaryDir>
#include <QTest>

using namespace Qt::StringLiterals;

class TypingTest : public QObject
{
    Q_OBJECT

    QTemporaryDir m_dir;
    std::unique_ptr<Typing> m_typing;

    void type(const QString &word)
    {
        m_typing->reset(true);
        for (const QChar c : word) {
            m_typing->typed(c);
        }
    }

    QString correct(const QString &word, const Likelihoods &likely = {})
    {
        type(word);
        return m_typing->correction(likely);
    }

    static QStringList listed(const QString &name)
    {
        QFile file(QStringLiteral(KEYBOARD_DIR "/") + name);
        if (!file.open(QIODevice::ReadOnly)) {
            return {};
        }
        QStringList words = QString::fromUtf8(file.readAll()).split(u'\n', Qt::SkipEmptyParts);
        words.removeIf([](const QString &line) {
            return line.startsWith(u'#');
        });
        return words;
    }

    static QStringList offensive()
    {
        return listed(u"slurs.txt"_s) + listed(u"swear-words.txt"_s);
    }

    QStringList offered(const QString &start)
    {
        type(start);
        return m_typing->completions(1000);
    }

private Q_SLOTS:
    void init()
    {
        QFile::remove(m_dir.filePath(u"learned.txt"_s));
        m_typing = std::make_unique<Typing>(m_dir.path(), QStringLiteral(KEYBOARD_DIR));
    }

    void correction_data()
    {
        QTest::addColumn<QString>("typed");
        QTest::addColumn<QString>("expected"); // empty: left alone
        const QList<std::pair<QString, QString>> words{
            {u"recieve"_s, u"receive"_s}, {u"definately"_s, u"definitely"_s}, {u"suprize"_s, u"surprise"_s}, {u"I'v"_s, u"I've"_s}, {u"Iv'e"_s, u"I've"_s}, {u"Il'l"_s, u"I'll"_s},
            {u"wat's"_s, u"what's"_s},     {u"your's"_s, u"yours"_s},         {u"her's"_s, u"hers"_s},         {u"agust"_s, u"August"_s},
            {u"romaina"_s, u"Romania"_s},     {u"centimetr"_s, u"centimetre"_s}, {u"fibreglas"_s, u"fibreglass"_s}, {u"harbourng"_s, u"harbouring"_s},
            {u"untill"_s, u"until"_s}, {u"disapear"_s, u"disappear"_s}, {u"expain"_s, u"explain"_s}, {u"wouldnt've"_s, u"wouldn't've"_s},
            {u"speach"_s, u"speech"_s},     {u"grammer"_s, u"grammar"_s},     {u"noone"_s, u"no one"_s},       {u"childrens"_s, u"children's"_s},
            {u"wheres"_s, u"where's"_s}, {u"surprize"_s, u"surprise"_s},
            {u"afterall"_s, u"after all"_s}, {u"inacse"_s, u"in case"_s}, {u"helllo"_s, u"hello"_s},       {u"commmittee"_s, u"committee"_s}, {u"tomorow"_s, u"tomorrow"_s}, {u"becuase"_s, u"because"_s},
            {u"freind"_s, u"friend"_s},   {u"wierd"_s, u"weird"_s},           {u"seperate"_s, u"separate"_s}, {u"thier"_s, u"their"_s},
            {u"teh"_s, u"the"_s},         {u"dont"_s, u"don't"_s},            {u"i"_s, u"I"_s},               {u"Recieve"_s, u"Receive"_s},
            {u"engliish"_s, u"English"_s}, {u"gemran"_s, u"German"_s},     {u"english"_s, u"English"_s},  {u"dman"_s, u"man"_s},
            {u"organisse"_s, u"organise"_s}, {u"recogize"_s, u"recognize"_s},
            {u"london"_s, u"London"_s},   {u"hello"_s, {}},                   {u"colour"_s, {}},              {u"color"_s, {}},
            {u"iPhone"_s, {}},            {u"HDMI"_s, {}},                    {u"linux"_s, {}},              {u"xq"_s, {}},
        };
        // Words that people use and the dictionaries lack
        for (const QString &word : u"sudo distro distros flatpak systemd json yaml readme tmux async bool pacman Radeon Starmer Keir Waitrose Monzo "
                                   "Lidl Sainsbury Priya Farage houmous biryani paneer doner gyoza café naïve résumé touché "
                                   "Konsole KWrite konsole kwrite kpat protonup 'hello' 'the dogs' parents' students' 'cause recognize organized prizes seized sizes will polish bday vid vids probs defo ick Theo Evie Tilly Calum Reece theo mb eu js xs nan eco tomorrow's yesterday's tonight's Steam's Isla's Conor's sooo nooo loool lolll heyyy brrr coool byeee longgg colored honor mold savior "
                                   "untrusted unbanned unmedicated unmute deregister debloated disinvited exboyfriend cohosted reremembered nondairy upvoted ebike rewatch upscaled untag Worthing Healy Milner "
                                   "cunt fuck shit rape wanker Hitler"_s.split(u' ')) {
            QTest::newRow(qPrintable(word)) << word << QString();
        }
        for (const auto &[typed, expected] : words) {
            QTest::newRow(qPrintable(typed)) << typed << expected;
        }
    }

    void correction()
    {
        QFETCH(QString, typed);
        QFETCH(QString, expected);
        QCOMPARE(correct(typed), expected);
    }

    void sentenceDecidesBetweenRealWords()
    {
        QCOMPARE(correct(u"form"_s), QString());
        QCOMPARE(correct(u"form"_s, {{u"from"_s, -0.2f}, {u"the"_s, -9.f}}), u"from"_s);
        QCOMPARE(correct(u"form"_s, {{u"from"_s, -3.f}, {u"the"_s, -9.f}}), QString());
    }

    void correctionFollowsTheWord()
    {
        QCOMPARE(correct(u"recieve"_s), u"receive"_s);
        m_typing->backspace();
        m_typing->backspace();
        QCOMPARE(m_typing->word(), u"recie"_s);
        QVERIFY(m_typing->correction() != u"receive"_s);
    }

    void learnsOnTheSecondTime()
    {
        m_typing->learn(u"recieve"_s);
        QCOMPARE(correct(u"recieve"_s), u"receive"_s);
        m_typing->learn(u"recieve"_s);
        QCOMPARE(correct(u"recieve"_s), QString());
        const Typing restarted(m_dir.path(), QStringLiteral(KEYBOARD_DIR));
        QFile file(m_dir.filePath(u"learned.txt"_s));
        QVERIFY(file.open(QIODevice::ReadOnly));
        QCOMPARE(file.readAll(), "recieve\n");
    }

    void completesWithCommonWords()
    {
        type(u"Tomo"_s);
        QCOMPARE(m_typing->completions(1), QStringList{u"Tomorrow"_s});
    }

    void neverOffersSlurs()
    {
        const QStringList words = offensive();
        QVERIFY(words.size() > 200);
        for (const QString &word : words) {
            QVERIFY2(correct(word).isEmpty(), qPrintable(word)); // it may be typed
            QVERIFY2(m_typing->suggestable(word).isEmpty(), qPrintable(word));
            type(word.chopped(1));
            const QString correction = m_typing->correction().toLower();
            QVERIFY2(!words.contains(correction), qPrintable(correction));
            for (const QString &completion : m_typing->completions(3)) {
                QVERIFY2(!words.contains(completion.toLower()), qPrintable(completion));
            }
        }
        for (const QString &typo : {u"pki"_s, u"nigerr"_s, u"fagott"_s, u"homoo"_s, u"sheeney"_s, u"quadron"_s, u"kiek"_s, u"retared"_s}) {
            QVERIFY2(!words.contains(correct(typo).toLower()), qPrintable(typo));
        }
    }

    void neverOffersOffence()
    {
        const QStringList words = offensive();
        for (const QString &start : u"rap cun cunn cunnt shi shitt twa coc fuc fukc bitc wan por dman dam godd shitl jacka"_s.split(u' ')) {
            type(start);
            const QStringList offered = m_typing->completions(3) << m_typing->correction();
            for (const QString &word : offered) {
                QVERIFY2(!words.contains(word.toLower()), qPrintable(start + u" gives "_s + word));
            }
        }
    }

    void blockedWordsCanBeChosen()
    {
        m_typing->setBlocked(Typing::Slurs);
        QVERIFY(offered(u"shi"_s).contains(u"shit"_s));
        QCOMPARE(correct(u"fukcing"_s), u"fucking"_s);
        QVERIFY(!offered(u"rap"_s).contains(u"rape"_s));
        const QStringList slurs = listed(u"slurs.txt"_s);
        QVERIFY(slurs.size() > 150);
        for (const QString &word : slurs) {
            QVERIFY2(m_typing->suggestable(word).isEmpty(), qPrintable(word));
        }
        m_typing->setBlocked(Typing::Nothing);
        QVERIFY(offered(u"rap"_s).contains(u"rape"_s));
        QVERIFY(offered(u"shi"_s).contains(u"shit"_s));
        // A real word stays as it is, however well an offensive one fits the sentence
        QVERIFY(correct(u"ship"_s, {{u"shit"_s, -0.01f}, {u"ship"_s, -12.f}}).isEmpty());
        m_typing->setBlocked(Typing::SwearWordsAndSlurs);
        QVERIFY(!offered(u"shi"_s).contains(u"shit"_s));
        QVERIFY(correct(u"shit"_s).isEmpty());
    }

    void neverOffersMistakes()
    {
        QFile file(QStringLiteral(KEYBOARD_DIR "/fixes.txt"));
        QVERIFY(file.open(QIODevice::ReadOnly));
        const QStringList fixes = QString::fromUtf8(file.readAll()).split(u'\n', Qt::SkipEmptyParts);
        for (const QString &fix : fixes) {
            const QString mistake = fix.section(u'\t', 0, 0);
            if (mistake != fix.section(u'\t', 1).toLower()) {
                QVERIFY2(m_typing->suggestable(mistake).isEmpty(), qPrintable(mistake));
            }
        }
        type(u"iv"_s);
        QVERIFY(!m_typing->completions(3).contains(u"ive"_s));
    }

    void keepsCapitals()
    {
        type(u"HEL"_s);
        QCOMPARE(m_typing->completions(1), QStringList{u"HELP"_s});
        type(u"Hel"_s);
        QCOMPARE(m_typing->completions(1), QStringList{u"Help"_s});
        type(u"I'"_s);
        QCOMPARE(m_typing->completions(1), QStringList{u"I'm"_s});
        type(u"I"_s);
        QVERIFY(m_typing->completions(1).constFirst() != m_typing->completions(1).constFirst().toUpper());
    }

    void namesHaveACapital()
    {
        QFile file(QStringLiteral(KEYBOARD_DIR "/names.txt"));
        QVERIFY(file.open(QIODevice::ReadOnly));
        const QStringList lines = QString::fromUtf8(file.readAll()).split(u'\n', Qt::SkipEmptyParts);
        for (const QString &line : lines) {
            for (const QString &name : line.startsWith(u'#') ? QStringList() : line.split(u' ')) {
                QCOMPARE(m_typing->suggestable(name.toLower()), name);
            }
        }
    }

    void prefersBritishSpelling()
    {
        type(u"recog"_s);
        QCOMPARE(m_typing->completions(3).constFirst(), u"recognise"_s);
        type(u"seiz"_s);
        QVERIFY(m_typing->completions(3).contains(u"seize"_s));
        type(u"henr"_s);
        QCOMPARE(m_typing->completions(3).constFirst(), u"Henry"_s);
    }

    void quoteStartsAWord()
    {
        type(u"'recieve"_s);
        QCOMPARE(m_typing->word(), u"recieve"_s);
        QCOMPARE(m_typing->correction(), u"receive"_s);
    }

    // A touch near the edge of W, towards E
    static QVariantList betweenWAndE()
    {
        return {u"w"_s, 0.35, 0.0, u"e"_s, -0.65, 0.0};
    }

    void picksTheLetterThatFits()
    {
        type(u"th"_s);
        QCOMPARE(m_typing->pick(betweenWAndE()), 1);
        type(u"t"_s);
        QCOMPARE(m_typing->pick({u"w"_s, 0.1, 0.0, u"e"_s, -0.9, 0.0}), 0); // well inside W
    }

    void accentsAreNoSlip()
    {
        // Where the finger was on the last key makes no difference
        type(u"caf"_s);
        m_typing->pick({u"é"_s, 0.45, 0.0, u"r"_s, -0.55, 0.0});
        m_typing->typed(u"é"_s);
        QCOMPARE(m_typing->correction(), QString());
    }

    void literalModeGuessesAndKeepsNothing()
    {
        m_typing->setLiteral(true);
        type(u"th"_s);
        QCOMPARE(m_typing->word(), QString());
        QCOMPARE(m_typing->pick(betweenWAndE()), 0);
        type(u"passwor"_s);
        QVERIFY(!m_typing->midWord());
        QCOMPARE(m_typing->correction(), QString());
        m_typing->setLiteral(false);
        type(u"passwor"_s);
        QVERIFY(m_typing->midWord());
    }

    void spaceAfterAWord()
    {
        for (const QString &word : {u"an"_s, u"per"_s, u"the"_s, u"a"_s}) {
            type(word);
            QVERIFY2(!m_typing->midWord(), qPrintable(word));
        }
        for (const QString &start : {u"co"_s, u"becaus"_s}) {
            type(start);
            QVERIFY2(m_typing->midWord(), qPrintable(start));
        }
    }

    void correctionIsQuick()
    {
        QElapsedTimer timer;
        timer.start();
        for (int i = 0; i < 20; ++i) {
            type(u"definately"_s);
            m_typing->correction();
        }
        QCOMPARE_LT(timer.elapsed(), 20 * 16); // less than a frame each; it takes 1 ms on a desktop computer
    }
};

QTEST_GUILESS_MAIN(TypingTest)
#include "typingtest.moc"
