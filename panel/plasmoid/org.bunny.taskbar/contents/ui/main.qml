/*
 * main.qml - Bunny taskbar, the NATIVE panel applet (pre30).
 *
 * Ava's rule (Dec 5 2026): the Bunny taskbar is a real native taskbar built
 * from the same technology as the actual Plasma panel - a QML applet living
 * ON the stock panel, never a browser or a Chromium window dressed up as
 * one. The stock panel stays enabled and gets skinned; this applet rides it
 * and carries Bun Bun herself: her icon, her native popup (speech bubble +
 * chat to the local MAM brain), the app launchers and the clock.
 *
 * Everything talks to the headless dock server on 127.0.0.1 (the same API
 * the old dock used): /api/state, /api/bunny-state, /api/launch, /api/greet,
 * /api/chat, /api/say. No browser, no webview, no window rules.
 */
import QtQuick 2.15
import QtQuick.Layouts 1.15
import QtQuick.Controls 2.15
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid

Item {
    id: root

    readonly property string apiBase: "http://127.0.0.1:" + serverPort
    property int serverPort: 8433
    // The bunny palette (bunny-cute v2.2 family) on the galaxy bar.
    // Bar chrome is Ava's galaxy purple/blue and translucent; the pink stays
    // on Bun Bun herself (her chip, her bubble, her accents).
    readonly property color bunnyPink: "#FF9ABF"
    readonly property color bunnyPinkSoft: "#F7D6E0"
    readonly property color bunnyInk: "#4A2338"
    readonly property color bunnyMint: "#8FBFAF"
    readonly property color galaxyInk: "#EDE9FF"
    readonly property color galaxyBlue: "#8FA8FF"
    readonly property color galaxyPurple: "#B48FFF"

    implicitWidth: row.implicitWidth + 2 * 4
    implicitHeight: row.implicitHeight + 2 * 2

    Component.onCompleted: {
        try {
            var p = Plasmoid.configuration.port
            if (p > 0) { serverPort = p }
        } catch (e) { serverPort = 8433 }
        pollTimer.start()
        brainTimer.start()
        updateTimer.start()
    }

    // ---- tiny HTTP helper (loopback only) --------------------------------
    function api(method, path, body, onDone) {
        var xhr = new XMLHttpRequest()
        xhr.open(method, apiBase + path)
        xhr.setRequestHeader("Content-Type", "application/json")
        xhr.onreadystatechange = function () {
            if (xhr.readyState === XMLHttpRequest.Done) {
                var parsed = null
                try { parsed = JSON.parse(xhr.responseText) } catch (e) {}
                if (onDone) { onDone(xhr.status, parsed) }
            }
        }
        xhr.send(body || "")
    }

    // ---- dock buttons -----------------------------------------------------
    ListModel {
        id: appsModel
        ListElement { appId: "steam";    label: "Steam";    icon: "steam.svg" }
        ListElement { appId: "files";    label: "Files";    icon: "files.svg" }
        ListElement { appId: "browser";  label: "Browser";  icon: "browser.svg" }
        ListElement { appId: "terminal"; label: "Terminal"; icon: "terminal.svg" }
        ListElement { appId: "settings"; label: "Settings"; icon: "settings.svg" }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        // Bun Bun herself: the first item, like the dock always had it.
        Item {
            width: root.height > 0 ? Math.max(40, root.height - 6) : 40
            height: parent.height - 4
            anchors.verticalCenter: parent.verticalCenter

            Image {
                id: bunIcon
                anchors.centerIn: parent
                width: Math.min(parent.width, parent.height)
                height: width
                source: Qt.resolvedUrl("../images/bunbun-avatar.png")
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }

            Rectangle {  // her heartbeat: pink while the brain is alive
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                width: 9; height: 9; radius: 4.5
                color: root.brainAlive ? "#7BD88F" : "#D88F7B"
                border.color: "#FFFFFF"; border.width: 1
            }

            Rectangle {  // her update flag: a pink ! when a new build is live
                anchors.right: parent.right
                anchors.top: parent.top
                width: 14; height: 14; radius: 7
                visible: root.updateAvail && root.updateRun !== "running"
                color: root.bunnyPink
                border.color: "#FFFFFF"; border.width: 1
                Text {
                    anchors.centerIn: parent
                    text: "!"
                    color: root.bunnyInk
                    font.pixelSize: 10
                    font.bold: true
                }
            }

            MouseArea {
                id: bunArea
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.toggleBunny()
            }

            PlasmaCore.ToolTipArea {
                anchors.fill: parent
                mainText: i18n("Bun Bun - tap to summon her")
                subText: root.brainAlive ? i18n("Brain awake, right here on the Deck")
                                         : i18n("Brain asleep; she wakes when you call")
                icon: "org.bunny.taskbar"
            }
        }

        Rectangle { width: 1; height: parent.height - 10; color: "#8FA8FF"; opacity: 0.35 }

        Repeater {
            model: appsModel
            Item {
                width: Math.max(36, root.height - 10)
                height: parent.height - 4
                anchors.verticalCenter: parent.verticalCenter
                scale: root.magFor(x + width / 2, glyph.width)
                Behavior on scale { NumberAnimation { duration: 100 } }

                Image {
                    id: glyph
                    anchors.centerIn: parent
                    width: Math.min(parent.width, parent.height) - 8
                    height: width
                    source: Qt.resolvedUrl("../images/" + icon)
                    fillMode: Image.PreserveAspectFit
                    mipmap: true
                    opacity: appMouse.containsMouse ? 1.0 : 0.92
                }

                Rectangle {  // the little running dot under each app
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    width: 6; height: 6; radius: 3
                    visible: root.running[appId] === true
                    color: root.galaxyBlue
                }

                MouseArea {
                    id: appMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.api("POST", "/api/launch",
                                        JSON.stringify({ id: appId }))
                }

                PlasmaCore.ToolTipArea {
                    anchors.fill: parent
                    mainText: label
                }
            }
        }

    }

    // the hover tracker for the dock magnification: NoButton, so it never
    // eats a click; the icons' own MouseAreas keep working underneath
    MouseArea {
        anchors.fill: row
        acceptedButtons: Qt.NoButton
        hoverEnabled: true
        z: 10
        onPositionChanged: function (mouse) { root.hoverX = mouse.x }
        onExited: root.hoverX = -1
    }

    // ---- Bun Bun's popup: a native Plasma dialog, panel-anchored ----------
    PlasmaCore.Dialog {
        id: bunnyPopup
        location: PlasmaCore.Types.BottomEdge
        type: PlasmaCore.Dialog.Normal
        flags: PlasmaCore.Dialog.Normal
        visible: false
        hideOnWindowDeactivate: true

        mainItem: Item {
            width: 340
            height: 590

            // her speech bubble + chat, all native
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 8

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Rectangle {  // the speech bubble
                        Layout.fillWidth: true
                        radius: 12
                        color: root.bunnyPinkSoft
                        border.color: root.bunnyPink
                        border.width: 1
                        implicitHeight: bubbleText.implicitHeight + 16
                        Text {
                            id: bubbleText
                            anchors.fill: parent
                            anchors.margins: 8
                            text: root.bubbleText
                            color: root.bunnyInk
                            wrapMode: Text.WordWrap
                            font.pixelSize: 12
                        }
                    }
                    Text {
                        text: root.brainAlive ? "brain: awake" : "brain: asleep"
                        color: root.brainAlive ? "#5B9E6B" : "#B25B5B"
                        font.pixelSize: 9
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    visible: root.updateAvail
                             || root.updateRun === "running"
                             || root.updateRun === "failed"
                    Text {
                        Layout.fillWidth: true
                        text: root.updateRun === "running"
                              ? "updating... I'll hop right back!"
                              : (root.updateRun === "failed"
                                 ? "the update stumbled; try again?"
                                 : "a new Bun Bun update is ready!")
                        color: root.bunnyInk
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                    Button {
                        visible: root.updateAvail
                                 && root.updateRun !== "running"
                        text: i18n("Update now")
                        font.pixelSize: 11
                        onClicked: {
                            root.updateRun = "running"
                            root.api("POST", "/api/update-apply", "",
                                function (status, body) {
                                    if (status !== 200 || !body
                                        || body.started === false) {
                                        root.updateRun = "failed"
                                    }
                                })
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                Image {  // Bun Bun herself, standing in her popup
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: 190
                    Layout.preferredHeight: 352
                    source: Qt.resolvedUrl("../images/" + root.bodyPose)
                    fillMode: Image.PreserveAspectFit
                    mipmap: true
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    TextField {
                        id: chatInput
                        Layout.fillWidth: true
                        placeholderText: i18n("Say something to Bun Bun...")
                        font.pixelSize: 12
                        onAccepted: root.sendChat()
                    }
                    Button {
                        text: i18n("Send")
                        font.pixelSize: 11
                        onClicked: root.sendChat()
                    }
                }
            }
        }
    }

    // ---- state ------------------------------------------------------------
    property bool brainAlive: false
    property string bubbleText: "Hi hi! I'm right here. What are we getting into?"
    property var running: ({})
    property string bodyPose: "bunbun-body-idle.png"

    // The one-click update flow (pre53, Ava's Steam-overlay ask): the badge
    // lights up when the channel has a new build; her popup carries the
    // Update now button. No terminal, ever.
    property bool updateAvail: false
    property string updateRun: "idle"
    property string updateLatest: ""

    // Dock magnification (pre50, the Mac dock look): the icon under the
    // pointer grows, its neighbours ride the falloff, and everything is
    // capped so nothing pokes out of the panel. hoverX is tracked by a
    // NoButton MouseArea so real clicks always reach the icons.
    property real hoverX: -1

    function magFor(centerX, baseSize) {
        if (hoverX < 0) { return 1 }
        var d = Math.abs(centerX - hoverX)
        var t = Math.max(0, 1 - d / 110)
        if (t <= 0) { return 1 }
        var cap = (baseSize > 0 && root.height > 8)
                  ? Math.min(1.6, (root.height - 4) / baseSize) : 1.6
        return 1 + (cap - 1) * t * t
    }

    function toggleBunny() {
        bunnyPopup.visible = !bunnyPopup.visible
        if (bunnyPopup.visible) {
            root.bodyPose = "bunbun-body-wave.png"
            waveReset.restart()
            // Her voice greets out loud through the brain's own pipeline.
            api("POST", "/api/greet", "", function (status, body) {
                if (status === 200 && body) {
                    if (body.greet) { bubbleText = body.greet }
                    brainAlive = !!body.alive
                }
            })
        }
    }

    function sendChat() {
        var text = chatInput.text.trim()
        if (!text) { return }
        chatInput.text = ""
        bubbleText = "..."
        api("POST", "/api/chat", JSON.stringify({ text: text }),
            function (status, body) {
                if (status === 200 && body && body.reply) {
                    bubbleText = body.reply
                } else {
                    bubbleText = "Mmm, my brain didn't answer. Try again in a bit."
                }
            })
    }

    Timer {  // her wave settles back into idle
        id: waveReset
        interval: 1400
        onTriggered: root.bodyPose = "bunbun-body-idle.png"
    }

    Timer {
        id: pollTimer
        interval: 5000
        repeat: true
        triggeredOnStart: true
        onTriggered: root.api("GET", "/api/state", "", function (status, body) {
            if (status === 200 && body && body.apps) {
                var map = {}
                for (var i = 0; i < body.apps.length; i++) {
                    map[body.apps[i].id] = body.apps[i].running
                }
                root.running = map
            }
        })
    }

    Timer {  // update availability: a slow poll; quick while applying
        id: updateTimer
        interval: root.updateRun === "running" ? 5000 : 600000
        repeat: true
        triggeredOnStart: true
        onTriggered: root.api("GET", "/api/update-state", "",
            function (status, body) {
                if (status === 200 && body) {
                    root.updateAvail = body.available === true
                    root.updateRun = (body.update && body.update.state) || "idle"
                    root.updateLatest = body.latest || ""
                }
            })
    }

    Timer {
        id: brainTimer
        interval: 15000
        repeat: true
        triggeredOnStart: true
        onTriggered: root.api("GET", "/api/bunny-state", "", function (status, body) {
            root.brainAlive = (status === 200 && body && body.alive === true)
        })
    }

}
