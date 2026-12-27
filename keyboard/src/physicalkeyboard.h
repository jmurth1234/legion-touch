/*
    SPDX-FileCopyrightText: 2026 Jessica Murthick
    SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only
*/
#pragma once

#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>

/**
 * Tells whether a real keyboard is attached. Handheld controllers also present themselves
 * as keyboards, so those, the built-in buttons and virtual devices are left out.
 */
class PhysicalKeyboard : public QObject
{
    Q_OBJECT

public:
    explicit PhysicalKeyboard(QObject *parent = nullptr);

    bool attached() const
    {
        return m_attached;
    }

Q_SIGNALS:
    void attachedChanged();

private:
    void scan();

    QFileSystemWatcher m_watcher;
    QTimer m_settle;
    bool m_attached = false;
};
