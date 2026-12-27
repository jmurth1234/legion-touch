// SPDX-License-Identifier: GPL-2.0-or-later
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kcmutils as KCM
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

KCM.SimpleKCM {
    id: root

    leftPadding: 0
    rightPadding: 0

    ColumnLayout {
        spacing: 0

        FormCard.FormHeader { title: i18n("Typing") }
        FormCard.FormCard {
            FormCard.FormSwitchDelegate {
                text: i18n("Correct mistakes")
                description: i18n("Fixes a word when you type a space or full stop. Backspace brings back what you typed.")
                checked: kcm.autocorrect
                onToggled: kcm.autocorrect = checked
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormSwitchDelegate {
                text: i18n("Show suggestions")
                description: i18n("Offers words above the keys.")
                checked: kcm.suggestions
                onToggled: kcm.suggestions = checked
            }
        }

        FormCard.FormHeader { title: i18n("Word prediction") }
        FormCard.FormCard {
            Repeater {
                model: kcm.models
                delegate: ColumnLayout {
                    id: entry
                    required property var modelData
                    readonly property bool busy: kcm.downloading === modelData.name
                    Layout.fillWidth: true
                    spacing: 0
                    FormCard.FormRadioDelegate {
                        text: entry.modelData.about
                        description: [
                            entry.modelData.memory ? i18n("Uses about %1 MB of memory", entry.modelData.memory) : "",
                            entry.modelData.present ? "" : i18n("%1 MB download", entry.modelData.size),
                            entry.modelData.suited ? i18n("Suits this device") : ""
                        ].filter(Boolean).join(" · ")
                        checked: entry.modelData.used
                        enabled: kcm.downloading === "" && (kcm.canPredict || entry.modelData.name === "off")
                        // Keep showing what is really in use until the choice has taken effect
                        onClicked: { kcm.choose(entry.modelData.name); checked = Qt.binding(() => entry.modelData.used) }
                    }
                    RowLayout {
                        visible: entry.busy
                        Layout.margins: Kirigami.Units.largeSpacing
                        QQC2.ProgressBar { Layout.fillWidth: true; value: kcm.progress }
                        QQC2.Button { text: i18n("Cancel"); onClicked: kcm.cancel() }
                    }
                }
            }
            FormCard.FormTextDelegate {
                visible: !kcm.canPredict || kcm.error !== ""
                text: kcm.canPredict ? kcm.error : i18n("Prediction needs the llama-cpp package.")
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormTextDelegate {
                text: i18n("Runs on this device")
                description: i18n("What you type is never sent anywhere. Prediction pauses while a game is running, and never sees passwords.")
            }
        }

        FormCard.FormHeader { title: i18n("Learned words") }
        FormCard.FormCard {
            Repeater {
                model: kcm.learned
                delegate: FormCard.FormTextDelegate {
                    required property string modelData
                    text: modelData
                    trailing: QQC2.ToolButton {
                        icon.name: "edit-delete-remove"
                        text: i18n("Forget %1", modelData)
                        display: QQC2.AbstractButton.IconOnly
                        onClicked: kcm.removeWord(modelData)
                    }
                }
            }
            FormCard.FormTextDelegate {
                visible: kcm.learned.length === 0
                text: i18n("None yet")
                description: i18n("A word is learned when you undo its correction twice.")
            }
            RowLayout {
                Layout.margins: Kirigami.Units.largeSpacing
                QQC2.TextField {
                    id: newWord
                    Layout.fillWidth: true
                    placeholderText: i18n("Add a word")
                    inputMethodHints: Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase
                    onAccepted: { kcm.addWord(text); clear() }
                }
                QQC2.Button { text: i18n("Add"); enabled: newWord.text.trim() !== ""; onClicked: newWord.accepted() }
            }
        }
    }
}
