/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
// The parts of InputListenerItem that Legion Touch adds: suggestions, corrections, shortcuts,
// terminal keys, and when the keyboard shows itself.
#include "inputlisteneritem.h"
#include "logging.h"
#include "predictor.h"
#include "typing.h"

#include <KConfigGroup>
#include <KSharedConfig>

#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusVariant>
#include <QDateTime>
#include <QFile>
#include <QGuiApplication>
#include <QInputMethod>
#include <QRegularExpression>
#include <QStandardPaths>

#include <linux/input-event-codes.h>

namespace
{
const QString KWinService = QStringLiteral("org.kde.KWin");
const QString KWinPath = QStringLiteral("/VirtualKeyboard");
const QString KWinInterface = QStringLiteral("org.kde.kwin.VirtualKeyboard");
constexpr int TypingMs = 1200; // a key this recent means the user is typing
constexpr int LagMs = 400; // how long an app may take to report what was typed
constexpr int PredictMs = 300; // how long the suggestions wait for a prediction
constexpr int DismissMs = 1000; // an app that wants the keyboard back this soon after it was hidden wasn't tapped
constexpr int HoldOpenMs = 600; // how long to wait for a text field to come back
}

/// The files that come with the keyboard: words, corrections and emoji.
static QString sharedDir()
{
    return qEnvironmentVariable("LEGION_KEYBOARD_SHARED", QStringLiteral("/usr/share/legion-touch/keyboard"));
}

/// The user's own files: learned words and the prediction model.
static QString dataDir()
{
    return qEnvironmentVariable("LEGION_KEYBOARD_DATA", QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + QStringLiteral("/legion-keyboard"));
}

void InputListenerItem::setUpTouchTyping()
{
    m_holdTimer.setSingleShot(true);
    m_holdTimer.setInterval(HoldOpenMs);
    connect(&m_holdTimer, &QTimer::timeout, this, &InputListenerItem::fieldGone);

    auto bus = QDBusConnection::sessionBus();
    bus.connect(KWinService, KWinPath, KWinInterface, QStringLiteral("visibleChanged"), this, SLOT(compositorVisibleChanged()));
    const QString saver = QStringLiteral("org.freedesktop.ScreenSaver");
    bus.connect(saver, QStringLiteral("/ScreenSaver"), saver, QStringLiteral("ActiveChanged"), this, SLOT(setLocked(bool)));
    setLocked(false);
    // The screen may be locked already, if the keyboard has just been started again
    const auto ask = QDBusMessage::createMethodCall(saver, QStringLiteral("/ScreenSaver"), saver, QStringLiteral("GetActive"));
    connect(new QDBusPendingCallWatcher(bus.asyncCall(ask), this), &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *call) {
        if (const QDBusPendingReply<bool> reply = *call; reply.isValid()) {
            setLocked(reply.value());
        }
        call->deleteLater();
    });
    bus.registerObject(QStringLiteral("/Keyboard"), this, QDBusConnection::ExportScriptableSlots);
    bus.registerService(QStringLiteral("local.legion.Keyboard"));

    const auto hideForPhysicalKeyboard = [this] {
        m_requested = false;
        if (hidesForPhysicalKeyboard() && window()) {
            QGuiApplication::inputMethod()->setVisible(false);
            window()->setVisible(false);
        }
    };
    connect(&m_physicalKeyboard, &PhysicalKeyboard::attachedChanged, this, hideForPhysicalKeyboard);
    // The window starts out visible, and the compositor shows it whenever it is
    QTimer::singleShot(500, this, hideForPhysicalKeyboard);

    m_suggestTimer.setSingleShot(true);
    m_suggestTimer.setInterval(60);
    connect(&m_suggestTimer, &QTimer::timeout, this, &InputListenerItem::updateSuggestions);
    m_lateTimer.setSingleShot(true);
    m_lateTimer.setInterval(PredictMs);
    connect(&m_lateTimer, &QTimer::timeout, this, &InputListenerItem::updateSuggestions);
    connect(predictor(), &Predictor::predicted, this, &InputListenerItem::updateSuggestions);

    connect(&m_input, &InputPlugin::contextChanged, this, [this] {
        m_reportsText = true;
        m_wasPrivate = false;
    });
    // In this order: all the fields of one app window can share a context, and only a reset tells them apart
    connect(&m_input, &InputPlugin::resetRequested, this, [this] {
        m_wasPrivate = false;
        updateField();
    });
    connect(&m_input, &InputPlugin::contentTypeChanged, this, [this] {
        m_wasPrivate = isPrivate(); // a password that the user makes visible is still one
    });
    for (const auto signal : {&InputPlugin::contextChanged, &InputPlugin::contentTypeChanged}) {
        connect(&m_input, signal, this, &InputListenerItem::updateField);
        connect(&m_input, signal, &m_suggestTimer, qOverload<>(&QTimer::start));
    }
    connect(&m_input, &InputPlugin::surroundingTextChanged, this, [this] {
        m_replacing = false;
        m_reportsText = m_reportsText || !m_input.surroundingText().isEmpty();
        m_suggestTimer.start();
    });
    connect(QGuiApplication::inputMethod(), &QInputMethod::localeChanged, this, &InputListenerItem::updateField);

    // Written by the settings page
    loadSettings();
    m_settings = KConfigWatcher::create(KSharedConfig::openConfig(QStringLiteral("legion-keyboardrc")));
    connect(m_settings.get(), &KConfigWatcher::configChanged, this, &InputListenerItem::loadSettings);
}

Typing *InputListenerItem::typing()
{
    static auto *typing = new Typing(dataDir(), sharedDir(), qGuiApp);
    return typing;
}

Predictor *InputListenerItem::predictor()
{
    static auto *predictor = new Predictor(dataDir(), qGuiApp);
    return predictor;
}

bool InputListenerItem::hidesForPhysicalKeyboard() const
{
    return m_hideForPhysicalKeyboard && m_physicalKeyboard.attached();
}

bool InputListenerItem::staysHidden() const
{
    return dismissed() || (hidesForPhysicalKeyboard() && !m_requested);
}

bool InputListenerItem::dismissed() const
{
    return m_dismissed.isValid() && m_dismissed.elapsed() < DismissMs;
}

void InputListenerItem::deactivate()
{
    auto message = QDBusMessage::createMethodCall(KWinService, KWinPath, QStringLiteral("org.freedesktop.DBus.Properties"), QStringLiteral("Set"));
    message << KWinInterface << QStringLiteral("active") << QVariant::fromValue(QDBusVariant(false));
    QDBusConnection::sessionBus().asyncCall(message);
}

void InputListenerItem::show()
{
    m_requested = true;
    m_dismissed.invalidate();
    if (m_input.hasContext()) {
        QGuiApplication::inputMethod()->show();
    }
    forceActivate();
}

void InputListenerItem::forceActivate()
{
    QDBusConnection::sessionBus().asyncCall(QDBusMessage::createMethodCall(KWinService, KWinPath, KWinInterface, QStringLiteral("forceActivate")));
}

bool InputListenerItem::holdOpen()
{
    if (dismissed() || !window() || !window()->isVisible() || !m_lastKey.isValid() || m_lastKey.elapsed() > TypingMs) {
        m_holding = false;
        return false;
    }
    if (!m_holding) {
        m_holding = true;
        m_reopened = 0;
        m_holdTimer.start();
    }
    if (++m_reopened > 5) {
        m_holding = false;
        m_holdTimer.stop();
        m_heldKeys.clear();
        return false;
    }
    qCDebug(PlasmaKeyboard) << "Text field went away while typing, holding the keyboard open";
    forceActivate();
    return true;
}

void InputListenerItem::fieldReturned()
{
    if (!m_holding) {
        return;
    }
    m_holding = false;
    m_holdTimer.stop();
    qCDebug(PlasmaKeyboard) << "Text field is back, typing" << m_heldKeys.size() << "held keys";
    typeHeldKeys();
}

bool InputListenerItem::holdsKeys() const
{
    return m_holding || m_returnPostponed;
}

void InputListenerItem::typeHeldKeys()
{
    // One of them can be a Return that is postponed, and then the rest is held again
    const auto held = std::exchange(m_heldKeys, {});
    for (const QVariant &key : held) {
        if (key.typeId() == QMetaType::QString) {
            typeText(key.toString());
        } else {
            sendKeysym(key.toUInt(), true);
            sendKeysym(key.toUInt(), false);
        }
    }
}

void InputListenerItem::fieldGone()
{
    qCDebug(PlasmaKeyboard) << "Text field did not come back, closing";
    m_holding = false;
    m_returnPostponed = false;
    m_heldKeys.clear();
    m_lastKey.invalidate();
    typing()->reset(false);
    if (m_input.hasContext()) {
        deactivate();
    } else {
        QGuiApplication::inputMethod()->setVisible(false);
        QGuiApplication::inputMethod()->reset();
    }
}

void InputListenerItem::setLocked(bool locked)
{
    const bool compact = locked || qEnvironmentVariableIsSet("LEGION_KEYBOARD_COMPACT");
    if (compact != m_compact) {
        m_compact = compact;
        Q_EMIT compactChanged();
        updateField();
    }
}

void InputListenerItem::compositorVisibleChanged()
{
    // Some apps ask for the keyboard to be hidden, and straight back, without leaving the field
    if (dismissed() || m_holding || !m_input.hasContext() || !window()->isVisible() || !m_lastKey.isValid() || m_lastKey.elapsed() > TypingMs) {
        return;
    }
    auto message = QDBusMessage::createMethodCall(KWinService, KWinPath, QStringLiteral("org.freedesktop.DBus.Properties"), QStringLiteral("Get"));
    message << KWinInterface << QStringLiteral("visible");
    auto watcher = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(message), this);
    connect(watcher, &QDBusPendingCallWatcher::finished, this, [this, watcher] {
        watcher->deleteLater();
        const QDBusPendingReply<QDBusVariant> reply = *watcher;
        if (reply.isError() || reply.value().variant().toBool() || m_holding || !m_input.hasContext()) {
            return;
        }
        if (m_lastReopen.isValid() && m_lastReopen.elapsed() < 300) {
            return; // the app insists
        }
        m_lastReopen.start();
        qCDebug(PlasmaKeyboard) << "Keyboard was hidden while typing, showing it again";
        forceActivate();
    });
}

QString InputListenerItem::textBeforeCursor() const
{
    const QByteArray text = m_input.surroundingText().toUtf8();
    const int start = std::min(int(m_input.cursorPos()), int(m_input.anchorPos())); // what is selected is about to be replaced
    return QString::fromUtf8(text.first(qBound(0, start, int(text.size()))));
}

void InputListenerItem::loadSettings()
{
    const auto config = KSharedConfig::openConfig(QStringLiteral("legion-keyboardrc"));
    config->reparseConfiguration();
    const KConfigGroup group = config->group(QStringLiteral("General"));
    m_autocorrect = group.readEntry("Autocorrect", true);
    m_showSuggestions = group.readEntry("Suggestions", true);
    m_hideForPhysicalKeyboard = group.readEntry("HideForPhysicalKeyboard", true);
    const QString blocked = group.readEntry("BlockedWords", QStringLiteral("all"));
    typing()->setBlocked(blocked == QLatin1String("none") ? Typing::Nothing : blocked == QLatin1String("slurs") ? Typing::Slurs : Typing::SwearWordsAndSlurs);
    typing()->loadLearned();
    m_suggestTimer.start();
}

/// The hints for completion and correction are of no use here. GTK sends none, and Chromium leaves correction out for
/// ordinary text, so obeying them would turn correction off in most chat apps.
bool InputListenerItem::isPlainEnglish() const
{
    // The login screen has a field for the user name, and nothing says that it is one
    if (m_compact || QGuiApplication::inputMethod()->locale().language() != QLocale::English) {
        return false;
    }
    const auto purpose = m_input.contentPurpose();
    return !isPrivate() && (purpose == InputPlugin::content_purpose_normal || purpose == InputPlugin::content_purpose_alpha);
}

bool InputListenerItem::isPrivate() const
{
    constexpr int Private = InputPlugin::content_hint_hidden_text | InputPlugin::content_hint_sensitive_data;
    return m_wasPrivate || m_input.contentHint() & Private || m_input.contentPurpose() == InputPlugin::content_purpose_password;
}

bool InputListenerItem::canCorrect() const
{
    return !m_terminal && isPlainEnglish() && !hasSelection();
}

bool InputListenerItem::hasSelection() const
{
    return m_input.cursorPos() != m_input.anchorPos();
}

/// Whether this key replaces the selection. Only the first one does, though the app can report the selection a little longer.
bool InputListenerItem::startsReplacing()
{
    return hasSelection() && !std::exchange(m_replacing, true);
}

bool InputListenerItem::typedJustNow() const
{
    return m_lastKey.isValid() && m_lastKey.elapsed() < LagMs;
}

bool InputListenerItem::wordIsBeforeCursor() const
{
    const QString word = typing()->word();
    const QString before = textBeforeCursor();
    const int lag = typedJustNow() ? 2 : 0; // letters that the app may not have reported yet
    for (int late = 0; late <= lag && late < word.size(); ++late) {
        const QString seen = word.chopped(late);
        const auto start = before.size() - seen.size();
        if (before.endsWith(seen) && (start == 0 || QStringLiteral(" \n\t\u00a0(\"'").contains(before[start - 1]))) {
            return true;
        }
    }
    return false;
}

static bool endsSentence(const QString &text)
{
    static const QRegularExpression end(QStringLiteral("[.!?\u2026][\"'\u201d\u2019)\\]]*\\s*$"));
    return text.contains(end);
}

/// Whether @p word is a capital in the middle of a sentence, so probably a name.
static bool looksLikeName(const QString &word, const QString &before)
{
    if (word.size() < 2 || !word[0].isUpper()) {
        return false;
    }
    static const QRegularExpression space(QStringLiteral("\\s"));
    const auto gap = before.lastIndexOf(space);
    const QString earlier = before.left(std::max<qsizetype>(0, gap)).trimmed(); // left(-1) would be all of it
    const bool newLine = before.mid(earlier.size(), gap + 1 - earlier.size()).contains(QLatin1Char('\n'));
    return !earlier.isEmpty() && !newLine && !earlier.endsWith(QLatin1Char(':')) && !endsSentence(earlier);
}

/// "I'm" and the like have a capital anywhere, so in "Im" it does not mean a name.
static bool mayReplace(const QString &word, const QString &correction, const QString &before)
{
    return correction.startsWith(QLatin1String("I'")) || !looksLikeName(word, before);
}

bool InputListenerItem::correctWord(const QString &separator)
{
    const QString word = typing()->word();
    if (word.isEmpty() || !m_autocorrect || !canCorrect()) {
        return false;
    }
    // "i.e." and "(i)", which have to stay in lower case
    if (word == QLatin1String("i") && (separator == QLatin1String(".") || separator == QLatin1String(")"))) {
        return false;
    }
    // Only touch text the app has confirmed
    if (!wordIsBeforeCursor()) {
        return false;
    }
    const QString correction = typing()->correction(predictor()->likelihoods(textBeforeWord()));
    if (correction.isEmpty() || !mayReplace(word, correction, textBeforeCursor())) {
        return false;
    }
    const int length = word.toUtf8().size();
    m_input.deleteSurroundingText(-length, length);
    m_input.commit(correction + separator);
    m_typedWord = word;
    m_correctedWord = correction + separator;
    return true;
}

QString InputListenerItem::textBeforeWord() const
{
    const QString before = textBeforeCursor();
    const QString word = typing()->word();
    for (int lag = 0; lag <= 2 && lag <= word.size(); ++lag) {
        const QString earlier = before.endsWith(word.chopped(lag)) ? before.chopped(word.size() - lag) : QString();
        if (!earlier.isEmpty() && earlier.back().isSpace()) {
            return earlier;
        }
    }
    return {};
}

QStringList InputListenerItem::predictedWords(const QString &context)
{
    const QString word = typing()->word();
    const bool startsSentence = word.isEmpty() && (context.endsWith(QLatin1Char('\n')) || endsSentence(context));
    QStringList words;
    const QStringList tokens = predictor()->after(context);
    for (const QString &token : tokens) {
        QString shown = typing()->suggestable(token);
        if (shown.size() <= word.size() || !shown.startsWith(word, Qt::CaseInsensitive)) {
            continue;
        }
        shown = Typing::inCaseOf(startsSentence ? QStringLiteral("A") : word, shown);
        if (!words.contains(shown)) {
            words << shown;
        }
        if (words.size() == 3) {
            break;
        }
    }
    return words;
}

QStringList InputListenerItem::nextWords(const QStringList &predicted)
{
    const QString before = textBeforeCursor();
    if (!before.isEmpty() && !before.back().isSpace()) {
        return {}; // a word here would join what is before it
    }
    if (!predicted.isEmpty()) {
        return predicted;
    }
    if (predictor()->isReady() && m_lastKey.isValid() && m_lastKey.elapsed() < PredictMs && !before.isEmpty()) {
        m_lateTimer.start(); // nothing for a moment is calmer than words that change right away
        return {};
    }
    const QString sentence = before.trimmed();
    const bool starts = sentence.isEmpty() || before.endsWith(QLatin1Char('\n')) || endsSentence(sentence);
    return starts ? QStringList{QStringLiteral("I"), QStringLiteral("The"), QStringLiteral("I'm")}
                  : QStringList{QStringLiteral("the"), QStringLiteral("and"), QStringLiteral("to")};
}

void InputListenerItem::forgetMovedWord()
{
    if (typing()->word().isEmpty() || wordIsBeforeCursor()) {
        return;
    }
    if (typedJustNow()) {
        m_suggestTimer.start(); // give the app time to report it
        return;
    }
    typing()->reset(false);
    m_reportsText = !m_input.surroundingText().isEmpty();
}

/// The text that the model gets, if any. Corrections use its answers too, so it does not depend on the suggestions.
QString InputListenerItem::suggestionContext() const
{
    const bool wanted = m_showSuggestions || m_autocorrect;
    return wanted && window() && window()->isVisible() && !staysHidden() ? textBeforeWord() : QString();
}

void InputListenerItem::updateSuggestions()
{
    if (!m_holding) {
        forgetMovedWord();
    }
    QStringList words;
    int preferred = -1;
    const bool usable = m_reportsText && m_input.hasContext() && canCorrect();
    const QString context = usable ? suggestionContext() : QString();
    const bool predicts = !context.trimmed().isEmpty();
    if (predicts) {
        predictor()->ask(context);
    }
    if (usable && m_showSuggestions) {
        const QString word = typing()->word();
        const bool unreported = !word.isEmpty() && m_input.surroundingText().isEmpty(); // so it can be a password
        const QStringList predicted = predicts ? predictedWords(context) : QStringList();
        if (word.isEmpty()) {
            words = nextWords(predicted);
        } else if (!unreported) {
            words << word;
            if (const QString correction = typing()->correction(predictor()->likelihoods(context)); !correction.isEmpty()) {
                words << correction;
                preferred = m_autocorrect && mayReplace(word, correction, textBeforeCursor()) ? 1 : -1;
            }
            words += predicted + typing()->completions(3);
            words.removeDuplicates();
            words = words.first(std::min<qsizetype>(3, words.size()));
        }
    }
    if (words != m_suggestions || preferred != m_preferredSuggestion) {
        m_suggestions = words;
        m_preferredSuggestion = preferred;
        Q_EMIT suggestionsChanged();
    }
}

void InputListenerItem::chooseSuggestion(const QString &chosen)
{
    if (holdsKeys() || chosen.isEmpty()) {
        return;
    }
    const QString word = typing()->word();
    if (!word.isEmpty()) {
        // Never delete text that isn't the word being typed
        if (!wordIsBeforeCursor()) {
            typing()->reset(false);
            m_suggestTimer.start();
            return;
        }
        if (chosen == word && m_preferredSuggestion >= 0) {
            typing()->learn(word); // insisted on their own spelling
        }
        const int length = word.toUtf8().size();
        m_input.deleteSurroundingText(-length, length);
    }
    m_lastKey.start();
    m_input.commit(chosen + QLatin1Char(' '));
    m_correctedWord.clear();
    m_restoredWord.clear();
    m_autoSpaced = chosen + QLatin1Char(' ');
    typing()->reset(true);
    m_suggestTimer.start();
}

/// Where a letter is on a US keyboard, or 0 for anything else.
static quint32 usScancode(uint32_t sym)
{
    constexpr std::pair<const char *, quint32> rows[] = {{"qwertyuiop", KEY_Q}, {"asdfghjkl", KEY_A}, {"zxcvbnm", KEY_Z}};
    for (const auto &[letters, first] : rows) {
        if (const auto column = QByteArrayView(letters).indexOf(char(sym)); sym < 0x80 && column >= 0) {
            return first + column;
        }
    }
    return 0;
}

/// Letters move between keyboard layouts, and layouts for other scripts may lack them: apps then go by the US place.
bool InputListenerItem::pressWith(quint32 modifiers, uint32_t sym)
{
    if (m_input.shortcutFor(sym, modifiers)) {
        return true;
    }
    const uint32_t lower = xkb_keysym_to_lower(sym);
    const quint32 scancode = usScancode(lower);
    if (scancode != 0) {
        m_input.shortcut(scancode, modifiers | (lower != sym ? 1 : 0));
    }
    return scancode != 0;
}

void InputListenerItem::sendShortcut(uint32_t sym, bool shift)
{
    if (holdsKeys() || !m_input.hasContext()) {
        return;
    }
    m_lastKey.start();
    m_correctedWord.clear();
    m_restoredWord.clear();
    m_autoSpaced.clear();
    typing()->reset(false);
    constexpr quint32 Shift = 1;
    constexpr quint32 Control = 4;
    pressWith(Control | (shift ? Shift : 0), sym);
    m_suggestTimer.start();
}

void InputListenerItem::undo()
{
    sendShortcut(XKB_KEY_z);
}

void InputListenerItem::redo()
{
    sendShortcut(XKB_KEY_z, true);
}

void InputListenerItem::paste()
{
    sendShortcut(XKB_KEY_v, m_terminal);
}

void InputListenerItem::backspace()
{
    sendKeysym(XKB_KEY_BackSpace, true);
    sendKeysym(XKB_KEY_BackSpace, false);
}

void InputListenerItem::insertText(const QString &text)
{
    typeText(text);
}

void InputListenerItem::pressKey(int key)
{
    static const QHash<int, uint32_t> syms{{Qt::Key_Escape, XKB_KEY_Escape}, {Qt::Key_Tab, XKB_KEY_Tab},   {Qt::Key_Left, XKB_KEY_Left},
                                           {Qt::Key_Right, XKB_KEY_Right},   {Qt::Key_Up, XKB_KEY_Up},     {Qt::Key_Down, XKB_KEY_Down}};
    if (const uint32_t sym = syms.value(key)) {
        sendKeysym(sym, true);
        sendKeysym(sym, false);
    }
}

void InputListenerItem::setApp(const QString &id)
{
    static QHash<QString, bool> known;
    if (!known.contains(id)) {
        QFile entry(QStandardPaths::locate(QStandardPaths::ApplicationsLocation, id + QStringLiteral(".desktop")));
        static const QRegularExpression category(QStringLiteral("^Categories=(.*;)?TerminalEmulator(;|$)"), QRegularExpression::MultilineOption);
        known.insert(id, !id.isEmpty() && entry.open(QIODevice::ReadOnly) && QString::fromUtf8(entry.readAll()).contains(category));
    }
    m_terminalApp = known.value(id);
    updateField();
}

void InputListenerItem::updateField()
{
    // A password field here is the lock screen's or a dialog's, over the terminal
    const auto purpose = m_input.contentPurpose();
    const bool terminal = (m_terminalApp && purpose != InputPlugin::content_purpose_password)
        || (m_input.hasContext() && purpose == InputPlugin::content_purpose_terminal);
    typing()->setLiteral(terminal || !isPlainEnglish());
    if (isPrivate() != std::exchange(m_private, isPrivate())) {
        Q_EMIT privateChanged();
    }
    if (terminal == m_terminal) {
        return;
    }
    m_terminal = terminal;
    m_modifiers = 0;
    m_correctedWord.clear();
    m_restoredWord.clear();
    m_autoSpaced.clear();
    QGuiApplication::inputMethod()->update(Qt::ImHints);
    m_suggestTimer.start();
    Q_EMIT modifiersChanged();
    Q_EMIT terminalChanged();
}

bool InputListenerItem::sendModified(uint32_t sym)
{
    if (m_modifiers == 0) {
        return false;
    }
    if (pressWith(m_modifiers, sym)) { // or it stays held, to show that nothing was sent
        m_modifiers = 0;
        Q_EMIT modifiersChanged();
    }
    return true;
}

QStringList InputListenerItem::emojiCategories() const
{
    QFile file(sharedDir() + QStringLiteral("/emoji.txt"));
    return file.open(QIODevice::ReadOnly) ? QString::fromUtf8(file.readAll()).split(QLatin1Char('\n'), Qt::SkipEmptyParts) : QStringList();
}

void InputListenerItem::hideKeyboard()
{
    m_dismissed.start();
    m_requested = false;
    fieldGone();
}

void InputListenerItem::typeText(const QString &text)
{
    if (!holdsKeys()) {
        forgetMovedWord(); // the suggestions may not have been updated since the text changed
    }
    m_lastKey.start();
    m_suggestTimer.start();
    if (holdsKeys()) {
        m_heldKeys << text;
        return;
    }
    if (text.size() == 1 && sendModified(xkb_utf32_to_keysym(text[0].unicode()))) {
        return;
    }
    m_correctedWord.clear();
    if (startsReplacing()) {
        typing()->reset(false); // the word can be a part of the selection
    }
    const QString before = textBeforeCursor();
    const bool startsWord = typing()->word().isEmpty() && (before.isEmpty() || before.back().isSpace());
    static const QString separators = QStringLiteral(" .,!?;:)");
    const bool separates = text.size() == 1 && separators.contains(text[0]);
    // These may also open something, so they leave a space before them alone. Hyphens and slashes are part of names and paths.
    static const QString closing = QStringLiteral("\"\u201d\u2026]}");
    const bool ends = separates || (text.size() == 1 && closing.contains(text[0]));
    if (const QString restored = std::exchange(m_restoredWord, QString()); separates && !restored.isEmpty() && before.endsWith(restored)) {
        typing()->learn(restored);
    }
    const QString spaced = std::exchange(m_autoSpaced, QString());
    if (separates && text != QLatin1String(" ") && !spaced.isEmpty() && !hasSelection() && before.endsWith(spaced)) {
        m_input.deleteSurroundingText(-1, 1);
    }
    if (!ends || !correctWord(text)) {
        m_input.commit(text);
    }
    if (startsWord) {
        typing()->reset(true);
    }
    typing()->typed(text);
}

bool InputListenerItem::backspaceUndoesCorrection()
{
    const QString corrected = std::exchange(m_correctedWord, QString());
    if (corrected.isEmpty() || hasSelection() || !textBeforeCursor().endsWith(corrected)) {
        return false;
    }
    const int length = corrected.toUtf8().size();
    m_input.deleteSurroundingText(-length, length);
    m_input.commit(m_typedWord);
    m_restoredWord = m_typedWord;
    typing()->reset(false);
    return true;
}

void InputListenerItem::sendPostponedReturn()
{
    if (!std::exchange(m_returnPostponed, false)) {
        return;
    }
    m_heldKeys.prepend(QVariant::fromValue<uint>(XKB_KEY_Return));
    if (!m_holding) { // or it waits for the field, like the others
        typeHeldKeys();
    }
}

void InputListenerItem::sendKeysym(uint32_t sym, bool pressed)
{
    m_lastKey.start();
    m_suggestTimer.start();
    m_autoSpaced.clear();
    if (holdsKeys()) {
        if (pressed) {
            m_heldKeys << QVariant::fromValue<uint>(sym);
        }
        return;
    }
    if (pressed && sendModified(sym)) {
        m_modifiedKey = sym;
        return;
    }
    if (!pressed && sym == std::exchange(m_modifiedKey, 0)) {
        return;
    }
    const auto send = [this, sym, pressed] {
        m_input.keysym(QDateTime::currentMSecsSinceEpoch(), sym, pressed ? InputPlugin::Pressed : InputPlugin::Released, 0);
    };
    if (sym == XKB_KEY_BackSpace && pressed) {
        if (backspaceUndoesCorrection()) {
            return;
        }
        if (startsReplacing()) {
            typing()->reset(false);
        } else {
            typing()->backspace();
        }
    } else if (sym == XKB_KEY_Return && pressed) {
        const bool corrected = correctWord(QString());
        m_correctedWord.clear();
        typing()->reset(true);
        if (corrected) {
            // Let the app take in the corrected word before it acts on Return
            m_returnPostponed = true;
            QTimer::singleShot(40, this, &InputListenerItem::sendPostponedReturn);
            return;
        }
    } else if (pressed && sym < XKB_KEY_Shift_L) {
        m_correctedWord.clear();
        typing()->reset(false);
    }
    send();
}
