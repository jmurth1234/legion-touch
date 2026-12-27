/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#pragma once

#include <QByteArray>
#include <QList>
#include <QString>

/// Tells games from other programs, so that word prediction leaves the memory to them.
namespace Games
{
/// Whether a process belongs to a game, from the parts of its command line and its short name.
bool isCommand(const QList<QByteArray> &command, const QByteArray &name);

/// The app that a systemd unit was started for, such as "org.kde.kpat", or an empty string.
QString appOfUnit(const QString &unit);

/// Whether an app is a game, from the contents of its .desktop file. Launchers are not, though they say so.
bool isApp(const QString &id, const QString &entry);
}
