import QtQuick 2.15

// SDDM's embedded user picker cannot select non-enumerated accounts.
// Use only the QtQuick module already present on Blue Mess.
Rectangle {
    id: screen
    color: "#174b88"
    property bool busy: false
    property string message: ""

    function submit() {
        if (busy || !account.text.length || !secret.text.length)
            return
        busy = true
        message = ""
        sddm.login(account.text, secret.text, sessionModel.lastIndex)
        secret.clear()
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            screen.busy = false
            screen.message = qsTr("Sign-in failed. Check your account and password.")
            secret.field.forceActiveFocus()
        }
    }

    component Entry: Rectangle {
        property alias field: editor
        property alias text: editor.text
        property alias echoMode: editor.echoMode
        signal accepted()
        function clear() { editor.clear() }
        width: form.width
        height: 46
        radius: 4
        color: "#ffffff"
        border.width: 3
        border.color: editor.activeFocus ? "#80d9ff" : "#ffffff"
        TextInput {
            id: editor
            anchors.fill: parent
            anchors.margins: 10
            verticalAlignment: TextInput.AlignVCenter
            font.pixelSize: 18
            color: "#102e50"
            clip: true
            activeFocusOnTab: true
            enabled: !screen.busy
            onAccepted: parent.accepted()
        }
    }

    component Action: Rectangle {
        property string label
        signal clicked()
        height: 42
        width: caption.implicitWidth + 32
        radius: 4
        color: activeFocus || mouse.containsMouse ? "#3274b9" : "#103964"
        activeFocusOnTab: true
        Keys.onReturnPressed: clicked()
        Keys.onSpacePressed: clicked()
        Text {
            id: caption
            anchors.centerIn: parent
            color: "white"
            text: parent.label
            font.pixelSize: 16
        }
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: parent.clicked()
        }
    }

    Column {
        id: form
        width: Math.min(420, parent.width - 48)
        anchors.centerIn: parent
        spacing: 12
        Text { text: "Blue Mess Edition"; font.pixelSize: 29; color: "white" }
        Text { text: qsTr("Local username or user@domain"); font.pixelSize: 16; color: "white" }
        Entry {
            id: account
            Component.onCompleted: field.forceActiveFocus()
            onAccepted: secret.field.forceActiveFocus()
        }
        Text { text: qsTr("Password"); font.pixelSize: 16; color: "white" }
        Entry {
            id: secret
            echoMode: TextInput.Password
            onAccepted: screen.submit()
        }
        Text {
            width: parent.width
            wrapMode: Text.Wrap
            text: screen.message
            color: "white"
            font.pixelSize: 15
        }
        Row {
            spacing: 10
            Action {
                label: screen.busy ? qsTr("Signing in…") : qsTr("Sign in")
                enabled: !screen.busy
                onClicked: screen.submit()
            }
            Action { label: qsTr("Restart"); visible: sddm.canReboot; onClicked: sddm.reboot() }
            Action { label: qsTr("Shut down"); visible: sddm.canPowerOff; onClicked: sddm.powerOff() }
        }
    }
}
