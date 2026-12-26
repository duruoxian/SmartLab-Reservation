pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import SmartLab.ui

Dialog {
    id: form
    property var fields: []
    property var action: null
    property string hint: ""
    modal: true
    anchors.centerIn: parent
    width: Math.min(620, parent ? parent.width - 40 : 620)
    standardButtons: Dialog.Ok | Dialog.Cancel

    function updateValidity() {
        const submit = standardButton(Dialog.Ok)
        if (!submit)
            return
        for (let index = 0; index < editors.count; index++) {
            const row = editors.itemAt(index)
            if (row.modelData.kind === "date" && (!row.input || !row.input.valid)) {
                submit.enabled = false
                return
            }
        }
        submit.enabled = true
    }

    onOpened: updateValidity()

    function edit(heading, definitions, apply, instructions) {
        title = heading
        fields = definitions
        action = apply
        hint = instructions || ""
        open()
    }

    onAccepted: {
        let values = {}
        for (let index = 0; index < editors.count; index++) {
            let row = editors.itemAt(index)
            values[row.modelData.key] = row.input.text.trim()
        }
        if (action)
            action(values)
    }

    contentItem: ScrollView {
        implicitHeight: Math.min(450, inputs.implicitHeight + 12)
        contentWidth: availableWidth

        ColumnLayout {
            id: inputs
            width: parent.width
            spacing: 8

            Label {
                Layout.fillWidth: true
                visible: form.hint.length > 0
                text: form.hint
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
            Repeater {
                id: editors
                model: form.fields
                delegate: ColumnLayout {
                    id: field
                    required property var modelData
                    readonly property var input: editor.item
                    Layout.fillWidth: true
                    Label { text: field.modelData.label; textFormat: Text.PlainText }
                    Loader {
                        id: editor
                        Layout.fillWidth: true
                        sourceComponent: field.modelData.kind === "date" ? dateEditor
                                       : field.modelData.multiline ? longEditor : shortEditor
                    }
                    Component {
                        id: dateEditor
                        DateInput {
                            label: field.modelData.label
                            text: String(field.modelData.value ?? "")
                            optional: field.modelData.optional === true
                            onValidChanged: Qt.callLater(form.updateValidity)
                        }
                    }
                    Component {
                        id: longEditor
                        AppTextArea {
                            implicitHeight: 120
                            text: String(field.modelData.value ?? "")
                            placeholderText: field.modelData.placeholder || ""
                            Accessible.name: field.modelData.label
                        }
                    }
                    Component {
                        id: shortEditor
                        AppTextField {
                            text: String(field.modelData.value ?? "")
                            placeholderText: field.modelData.placeholder || ""
                            Accessible.name: field.modelData.label
                        }
                    }
                }
            }
        }
    }
}
