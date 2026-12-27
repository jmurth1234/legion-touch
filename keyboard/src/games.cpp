/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#include "games.h"

#include <QRegularExpression>

#include <algorithm>

using namespace Qt::StringLiterals;

namespace
{
/// Any Windows program, except the ones that come with Wine. controller/focus.py has the same list.
bool isWindowsGame(const QByteArray &path)
{
    static const QList<QByteArray> wine{"services.exe", "explorer.exe", "winedevice.exe", "plugplay.exe", "svchost.exe", "rpcss.exe",
                                        "tabtip.exe",   "conhost.exe",  "wineboot.exe",   "start.exe",    "steam.exe",
                                        "winecfg.exe",  "regedit.exe",  "notepad.exe",    "wordpad.exe",  "msiexec.exe", "control.exe",
                                        "taskmgr.exe",  "winefile.exe", "uninstaller.exe", "iexplore.exe", "winhlp32.exe"};
    const QByteArray program = path.mid(std::max(path.lastIndexOf('\\'), path.lastIndexOf('/')) + 1).toLower();
    return program.endsWith(".exe") && !wine.contains(program);
}
}

bool Games::isCommand(const QList<QByteArray> &command, const QByteArray &name)
{
    // Steam starts every game with "reaper SteamLaunch AppId=...", Lutris with its wrapper
    const auto start = command.first(std::min<qsizetype>(3, command.size()));
    const bool lutris = command.value(0).startsWith("lutris-wrapper") || std::any_of(start.begin(), start.end(), [](const QByteArray &part) {
        return part.endsWith("lutris-wrapper");
    });
    return lutris || command.contains("SteamLaunch") || isWindowsGame(command.value(0)) || name.startsWith("gamescope");
}

QString Games::appOfUnit(const QString &unit)
{
    static const QRegularExpression name(u"^app-(?:flatpak-)?(.+?)(@[^@]*\\.service|-\\d+\\.scope)$"_s);
    QString id = name.match(unit).captured(1);
    static const QRegularExpression escaped(u"\\\\x([0-9a-f]{2})"_s);
    for (auto e = escaped.match(id); e.hasMatch(); e = escaped.match(id)) {
        id.replace(e.capturedStart(), 4, QChar(e.captured(1).toInt(nullptr, 16)));
    }
    return id;
}

bool Games::isApp(const QString &id, const QString &entry)
{
    // controller/focus.py has the same list
    static const QRegularExpression launchers(u"steam|lutris|heroic|faugus|goverlay|bottles|protontricks|protonplus|pupgui|"
                                              "prismlauncher|minigalaxy|cartridges|\\bitch\\b"_s,
                                              QRegularExpression::CaseInsensitiveOption);
    static const QRegularExpression category(u"^Categories=(.*;)?Game(;|$)"_s, QRegularExpression::MultilineOption);
    static const QRegularExpression throughSteam(u"^Exec=.*steam://"_s, QRegularExpression::MultilineOption);
    return !id.contains(launchers) && entry.contains(category) && !entry.contains(throughSteam);
}
