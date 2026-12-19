/*
 * main.qml - Bunny top bar, the system menu bar (pre50).
 *
 * Ava's two-bar design (Dec 19 2026): Bunny OS wears a real Mac-style pair
 * of bars. This applet is the TOP menu bar. Bun Bun herself is the system
 * menu button on the left - the Apple-logo spot is hers now - and the
 * status and the clock live on the right. The app dock stays on the bottom
 * panel (org.bunny.taskbar).
 *
 * Everything talks to the headless dock server on 127.0.0.1 (the same API
 * the dock uses): /api/state, /api/bunny-state, /api/system, /api/launch,
 * /api/greet. No browser, no webview, no window rules.
 */
import QtQuick 2.15
import QtQuick.Layouts 1.15
import QtQuick.Controls 2.15
import org.kde.plasma.core 2.0 as PlasmaCore
import org.kde.plasma.plasmoid 2.0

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
    readonly property color galaxyInk: "#EDE9FF"
    readonly property color galaxyBlue: "#8FA8FF"
    readonly property color galaxyPurple: "#B48FFF"

    Layout.fillWidth: true
    implicitWidth: 320
    implicitHeight: 28

    Component.onCompleted: {
        try {
            var p = Plasmoid.configuration.port
            if (p > 0) { serverPort = p }
        } catch (e) { serverPort = 8433 }
        brainTimer.start()
        systemTimer.start()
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

    // ---- the bar ----------------------------------------------------------
    Row {
        id: barRow
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 12
        spacing: 8

        // LEFT: Bun Bun is the system menu button. The Apple-logo spot is
        // hers: tap her face and the Bunny menu drops down.
        Item {
            id: bunButton
            width: Math.max(24, Math.min(34, parent.height - 8))
            height: Math.max(24, Math.min(34, parent.height - 6))
            anchors.verticalCenter: parent.verticalCenter

            Image {
                anchors.centerIn: parent
                width: parent.width + 8   // her ears may kiss the top edge, like on the mockup
                height: width
                source: Qt.resolvedUrl("../images/bunbun-avatar.png")
                fillMode: Image.PreserveAspectFit
                mipmap: true
            }

            Rectangle {  // her heartbeat: green while the brain is awake
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                width: 8; height: 8; radius: 4
                color: root.brainAlive ? "#7BD88F" : "#D88F7B"
                border.color: "#FFFFFF"; border.width: 1
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.toggleMenu()
            }

            PlasmaCore.ToolTipArea {
                anchors.fill: parent
                mainText: i18n("Bun Bun - the Bunny menu")
                subText: root.brainAlive ? i18n("Brain awake, right here on the Deck")
                                         : i18n("Brain asleep; she wakes when you call")
                icon: "org.bunny.taskbar"
            }
        }

        // the filler that pushes the status to the right edge
        Item {
            width: Math.max(8, barRow.width - bunButton.width
                                - statusRow.width - 2 * barRow.spacing - 22)
            height: 1
        }

        // RIGHT: status + the clock.
        Row {
            id: statusRow
            spacing: 10
            anchors.verticalCenter: parent.verticalCenter

            // the little battery, drawn with rects so it never depends on a
            // font glyph, and hidden entirely when the system has none
            Row {
                id: batteryRow
                visible: batteryRow.batteryPercent >= 0
                spacing: 4

                property int batteryPercent: -1
                property bool plugged: false

                Item {
                    width: 20; height: 10
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle {
                        anchors.fill: parent
                        radius: 2
                        color: "transparent"
                        border.color: root.galaxyInk
                        border.width: 1
                        opacity: 0.85
                    }
                    Rectangle {
                        x: parent.width - 1
                        y: 3
                        width: 2; height: 4
                        radius: 1
                        color: root.galaxyInk
                        opacity: 0.85
                    }
                    Rectangle {
                        x: 2; y: 2
                        width: Math.max(2, (parent.width - 6) * batteryRow.batteryPercent / 100)
                        height: parent.height - 4
                        radius: 1
                        color: batteryRow.batteryPercent <= 15 ? "#E88787"
                             : (batteryRow.plugged ? "#7BD88F" : root.galaxyBlue)
                    }
                }
                Text {
                    text: batteryRow.batteryPercent + "%"
                    color: root.galaxyInk
                    font.pixelSize: 11
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            // the network dot: blue while a real interface is up
            Rectangle {
                id: networkDot
                visible: networkDot.networkSeen
                width: 9; height: 9; radius: 4.5
                color: networkDot.networkOk ? root.galaxyBlue : "#9A8FA0"
                border.color: "#FFFFFF"; border.width: 1
                anchors.verticalCenter: parent.verticalCenter

                property bool networkSeen: false
                property bool networkOk: false
            }

            // the clock, Mac-menu-bar style, two lines
            Item {
                width: clockDay.implicitWidth + 10
                height: 24
                anchors.verticalCenter: parent.verticalCenter

                Column {
                    anchors.centerIn: parent
                    spacing: 0
                    Text {
                        id: clockDay
                        text: root.dayText
                        color: root.galaxyPurple
                        font.pixelSize: 8
                        font.capitalization: Font.AllUppercase
                        horizontalAlignment: Text.AlignHCenter
                        anchors.horizontalCenter: parent.horizontalCenter
                    }
                    Text {
                        text: root.timeText
                        color: root.galaxyInk
                        font.pixelSize: 12
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        anchors.horizontalCenter: parent.horizontalCenter
                    }
                }
            }
        }
    }

    // ---- Bun Bun's system menu: a native Plasma dialog, panel-anchored ----
    PlasmaCore.Dialog {
        id: bunnyMenu
        location: PlasmaCore.Types.TopEdge
        type: PlasmaCore.Dialog.Normal
        flags: PlasmaCore.Dialog.Normal
        visible: false
        hideOnWindowDeactivate: true
        visualParent: bunButton

        mainItem: Item {
            width: 280
            height: menuCol.implicitHeight + 24

            Column {
                id: menuCol
                anchors.fill: parent
                anchors.margins: 12
                spacing: 8

                Row {  // her face and the greeting bubble
                    spacing: 8
                    Image {
                        width: 34; height: 34
                        source: Qt.resolvedUrl("../images/bunbun-avatar.png")
                        fillMode: Image.PreserveAspectFit
                        mipmap: true
                    }
                    Rectangle {
                        width: menuCol.width - 42
                        radius: 12
                        color: root.bunnyPinkSoft
                        border.color: root.bunnyPink
                        border.width: 1
                        implicitHeight: greetText.implicitHeight + 14
                        anchors.verticalCenter: parent.verticalCenter
                        Text {
                            id: greetText
                            anchors.fill: parent
                            anchors.margins: 7
                            text: root.menuGreet
                            color: root.bunnyInk
                            wrapMode: Text.WordWrap
                            font.pixelSize: 11
                        }
                    }
                }

                Text {
                    text: root.brainAlive ? "brain: awake" : "brain: asleep"
                    color: root.brainAlive ? "#5B9E6B" : "#B25B5B"
                    font.pixelSize: 9
                }

                Repeater {
                    model: menuModel
                    Rectangle {
                        width: menuCol.width
                        height: 30
                        radius: 8
                        color: rowMouse.containsMouse ? root.bunnyPinkSoft : "transparent"
                        Text {
                            text: label
                            color: root.bunnyInk
                            font.pixelSize: 12
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                        }
                        MouseArea {
                            id: rowMouse
                            hoverEnabled: true
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                root.api("POST", "/api/launch",
                                         JSON.stringify({ id: appId }))
                                bunnyMenu.visible = false
                            }
                        }
                    }
                }
            }
        }
    }

    ListModel {
        id: menuModel
        ListElement { appId: "control-panel";    label: "Control Panel" }
        ListElement { appId: "return-to-gaming"; label: "Return to Gaming Mode" }
    }

    // ---- state ------------------------------------------------------------
    property bool brainAlive: false
    property string menuGreet: "Hi hi! What are we getting into?"

    function toggleMenu() {
        bunnyMenu.visible = !bunnyMenu.visible
        if (bunnyMenu.visible) {
            // Her voice greets out loud through the brain's own pipeline.
            api("POST", "/api/greet", "", function (status, body) {
                if (status === 200 && body) {
                    if (body.greet) { menuGreet = body.greet }
                    brainAlive = !!body.alive
                }
            })
        }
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

    Timer {
        id: systemTimer
        interval: 5000
        repeat: true
        triggeredOnStart: true
        onTriggered: root.api("GET", "/api/system", "", function (status, body) {
            if (status !== 200 || !body) { return }
            if (body.battery && body.battery.present) {
                batteryRow.batteryPercent = Math.round(body.battery.percent)
                batteryRow.plugged = body.battery.plugged === true
            } else {
                batteryRow.batteryPercent = -1
            }
            networkDot.networkSeen = !!(body.network && body.network.seen)
            networkDot.networkOk = !!(body.network && body.network.up)
        })
    }

    // The clock, ticked every 10 seconds.
    property string dayText: ""
    property string timeText: "--:--"
    Timer {
        interval: 10000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: {
            var d = new Date()
            root.dayText = Qt.formatDate(d, "ddd")
            root.timeText = Qt.formatTime(d, "h:mm ap")
        }
    }
}
