import QtQuick
import QtQuick.Layouts
import QtQuick.Effects
import org.kde.plasma.plasmoid
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as Plasma5Support

PlasmoidItem {
    id: root

    // --- Paleta de FLACo! (modern.html) ---
    readonly property color cBg: "#131018"
    readonly property color cS1: "#1b1722"
    readonly property color cS2: "#262030"
    readonly property color cS3: "#342c40"
    readonly property color cTx: "#f5f1f9"
    readonly property color cMu: "#a69cb3"
    readonly property color cAcc: "#8f8bff"   // cambialo a "#4fd1c5" para usar tu teal
    readonly property color cLike: "#ff5d8f"

    // --- Estado (lo llena flaco.py) ---
    property string src: "none"      // "api" (FLACo! Local o Desktop), "mpris" o "none"
    property bool playing: false
    property string artist: ""
    property string title: ""
    property string album: ""
    property string artUrl: ""
    property string coverSource: ""
    property real position: 0        // segundos
    property real length: 0          // segundos
    property bool liked: false
    property bool shuffle: false
    property int repeat: 0           // 0 = no, 1 = cola, 2 = tema
    property real vol: 1

    property bool compactHover: false
    property bool popupHover: false
    property bool edgeHover: false
    readonly property int edgeZone: 10   // alto (px) de la franja inferior que abre el popup

    readonly property string scriptPath: decodeURIComponent(Qt.resolvedUrl("../scripts/flaco.py").toString().replace("file://", ""))
    readonly property string ctlBase: "python3 '" + scriptPath + "' "
    readonly property string pollCmd: ctlBase + "status"
    // Chrome manda una duración "infinita" cuando no sabe cuánto dura
    readonly property bool hasLength: length > 0 && length < 1e7
    readonly property bool hasApi: src === "api"

    preferredRepresentation: compactRepresentation
    hideOnWindowDeactivate: false

    toolTipMainText: root.title !== "" ? root.title : "Nada reproduciéndose"
    toolTipSubText: root.artist

    function fmt(sec) {
        var s = Math.max(0, Math.floor(sec))
        var m = Math.floor(s / 60)
        var r = s % 60
        return m + ":" + (r < 10 ? "0" : "") + r
    }

    function send(cmd) {
        exec.connectSource(root.ctlBase + cmd)
    }

    // --- Botón redondo al estilo FLACo! (.rb / .play) ---
    component RoundBtn: Item {
        id: btn
        property string icon: ""
        property bool primary: false
        property int size: 32
        signal clicked()

        implicitWidth: size
        implicitHeight: size

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: btn.primary ? root.cTx : (ma.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent")
            scale: ma.pressed ? 0.94 : (btn.primary && ma.containsMouse ? 1.06 : 1.0)
            Behavior on scale { NumberAnimation { duration: 150 } }
            Behavior on color { ColorAnimation { duration: 200 } }
        }
        Kirigami.Icon {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            // tamaño par: así el margen a cada lado es entero y no queda borroso/descentrado
            width: Math.round(btn.size * 0.55 / 2) * 2
            height: width
            // centrado óptico: el triángulo de "play" pesa del lado de la base plana (su centroide está a 1/3
            // desde la base, no en el centro de la caja). Se corre hacia la punta ~1/9 del ícono (2px en el de 18px)
            anchors.horizontalCenterOffset: btn.icon === "media-playback-start" ? Math.round(width / 9) : 0
            source: btn.icon
            isMask: true
            color: btn.primary ? root.cBg : root.cTx
        }
        MouseArea {
            id: ma
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: btn.clicked()
        }
    }

    // --- Botón chico de acción rápida: solo ícono (o un glifo), se prende si está activo ---
    component QuickBtn: Item {
        id: qb
        property string icon: ""
        property string glyph: ""
        property bool active: false
        property color activeColor: root.cAcc
        signal clicked()

        implicitWidth: 28
        implicitHeight: 28

        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: qma.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent"
            Behavior on color { ColorAnimation { duration: 150 } }
        }
        Kirigami.Icon {
            visible: qb.icon !== ""
            anchors.centerIn: parent
            width: 16
            height: 16
            source: qb.icon
            isMask: true
            color: qb.active ? qb.activeColor : root.cMu
        }
        Text {
            visible: qb.glyph !== ""
            anchors.centerIn: parent
            text: qb.glyph
            font.pixelSize: 18
            color: qb.active ? qb.activeColor : root.cMu
        }
        MouseArea {
            id: qma
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: qb.clicked()
        }
    }

    // --- Barra al estilo FLACo! (.seek): sirve para progreso y volumen ---
    component Seek: Item {
        id: sk
        property real ratio: 0
        property bool dragging: false
        property real dragRatio: 0
        readonly property real shown: dragging ? dragRatio : ratio
        signal seekTo(real r)

        implicitHeight: 16

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width
            height: 4
            radius: 2
            color: Qt.rgba(1, 1, 1, 0.14)

            Rectangle {
                width: parent.width * sk.shown
                height: parent.height
                radius: 2
                color: root.cAcc
                Behavior on width {
                    enabled: !sk.dragging
                    NumberAnimation { duration: 900; easing.type: Easing.Linear }
                }
            }
        }
        Rectangle {
            width: 12
            height: 12
            radius: 6
            color: "white"
            anchors.verticalCenter: parent.verticalCenter
            x: sk.shown * (sk.width - width)
            opacity: (skMa.containsMouse || sk.dragging) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 150 } }
        }
        MouseArea {
            id: skMa
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            function r(mx) { return Math.max(0, Math.min(1, mx / width)) }
            onPressed: (m) => { sk.dragging = true; sk.dragRatio = r(m.x) }
            onPositionChanged: (m) => { if (pressed) sk.dragRatio = r(m.x) }
            onReleased: (m) => { sk.dragging = false; sk.seekTo(r(m.x)) }
        }
    }

    Plasma5Support.DataSource {
        id: exec
        engine: "executable"
        connectedSources: []

        onNewData: (sourceName, data) => {
            disconnectSource(sourceName)
            if (sourceName !== root.pollCmd) {
                pollSoon.restart()
                return
            }
            var s
            try {
                s = JSON.parse((data["stdout"] || "").trim())
            } catch (e) {
                s = { src: "none" }
            }
            root.src = s.src || "none"
            if (root.src === "none") {
                root.playing = false
                root.artist = ""
                root.title = ""
                root.album = ""
                root.artUrl = ""
                root.coverSource = ""
                root.position = 0
                root.length = 0
                root.liked = false
                root.shuffle = false
                root.repeat = 0
                return
            }
            var newTitle = s.title || ""
            var art = s.cover || ""
            if (art !== root.artUrl || newTitle !== root.title) {
                root.artUrl = art
                root.coverSource = ""
                root.coverSource = art
            }
            root.playing = !!s.playing
            root.artist = s.artist || ""
            root.title = newTitle
            root.album = s.album || ""
            root.position = s.pos || 0
            root.length = s.dur || 0
            root.liked = !!s.liked
            root.shuffle = !!s.shuffle
            root.repeat = s.repeat || 0
            root.vol = (s.vol === undefined || s.vol === null) ? 1 : s.vol
        }
    }

    Timer {
        interval: 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: exec.connectSource(root.pollCmd)
    }

    Timer {
        id: pollSoon
        interval: 250
        onTriggered: exec.connectSource(root.pollCmd)
    }

    // Cerrado: solo abre si el mouse está en la franja inferior del widget.
    // Abierto: se queda mientras el mouse esté sobre el widget o el popup.
    Timer {
        id: hoverTimer
        interval: 300
        onTriggered: {
            if (root.expanded)
                root.expanded = (root.compactHover || root.popupHover)
            else
                root.expanded = root.edgeHover
        }
    }

    compactRepresentation: Item {
        id: compactRoot
        Layout.minimumWidth: row.implicitWidth
        Layout.preferredWidth: row.implicitWidth
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight

        HoverHandler {
            id: hh
            onHoveredChanged: {
                root.compactHover = hovered
                if (!hovered) root.edgeHover = false
                hoverTimer.restart()
            }
            onPointChanged: {
                var e = hovered && point.position.y >= compactRoot.height - root.edgeZone
                if (e !== root.edgeHover) {
                    root.edgeHover = e
                    hoverTimer.restart()
                }
            }
        }

        // Rueda del mouse sobre los botones = volumen
        WheelHandler {
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: (event) => {
                root.send("voldelta " + (event.angleDelta.y > 0 ? "0.05" : "-0.05"))
            }
        }

        RowLayout {
            id: row
            // centrado exacto, redondeado al pixel (anchors.centerIn deja posiciones fraccionarias)
            x: Math.round((parent.width - width) / 2)
            y: Math.round((parent.height - height) / 2)
            spacing: 2

            RoundBtn {
                size: 28
                icon: "media-skip-backward"
                Layout.alignment: Qt.AlignVCenter
                onClicked: root.send("prev")
            }
            RoundBtn {
                size: 32
                primary: true
                icon: root.playing ? "media-playback-pause" : "media-playback-start"
                Layout.alignment: Qt.AlignVCenter
                onClicked: root.send("toggle")
            }
            RoundBtn {
                size: 28
                icon: "media-skip-forward"
                Layout.alignment: Qt.AlignVCenter
                onClicked: root.send("next")
            }
        }
    }

    fullRepresentation: Item {
        Layout.minimumWidth: 380
        Layout.preferredWidth: 380
        Layout.minimumHeight: 284
        Layout.preferredHeight: 284
        implicitWidth: 380
        implicitHeight: 284

        HoverHandler {
            onHoveredChanged: {
                root.popupHover = hovered
                hoverTimer.restart()
            }
        }

        ColumnLayout {
            id: content
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 16

                // Portada redondeada (o disco de vinilo si no hay)
                Item {
                    id: coverBox
                    Layout.preferredWidth: 112
                    Layout.preferredHeight: 112
                    Layout.alignment: Qt.AlignVCenter

                    Rectangle {
                        anchors.fill: parent
                        radius: 14
                        color: root.cS2
                        visible: coverImg.status !== Image.Ready    // sin tapa: el vinilo

                        Rectangle {
                            anchors.centerIn: parent
                            width: parent.width * 0.78
                            height: width
                            radius: width / 2
                            color: root.cS3
                            border.width: 3
                            border.color: root.cS2

                            Rectangle {
                                anchors.centerIn: parent
                                width: parent.width * 0.5
                                height: width
                                radius: width / 2
                                color: Qt.rgba(143 / 255, 139 / 255, 1, 0.35)

                                Rectangle {
                                    anchors.centerIn: parent
                                    width: parent.width * 0.3
                                    height: width
                                    radius: width / 2
                                    color: root.cS1
                                }
                            }
                        }
                    }

                    Image {
                        id: coverImg
                        anchors.fill: parent
                        visible: false
                        source: root.coverSource
                        cache: false
                        asynchronous: true
                        fillMode: Image.PreserveAspectCrop
                        sourceSize: Qt.size(256, 256)
                    }
                    Item {
                        id: coverMask
                        anchors.fill: parent
                        visible: false
                        layer.enabled: true
                        Rectangle {
                            anchors.fill: parent
                            radius: 14
                        }
                    }
                    MultiEffect {
                        anchors.fill: parent
                        source: coverImg
                        visible: root.coverSource !== ""
                        maskEnabled: true
                        maskSource: coverMask
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    spacing: 3

                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        text: root.title !== "" ? root.title : "Nada reproduciéndose"
                        color: root.cTx
                        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.3
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        visible: root.artist !== ""
                        text: root.artist
                        color: root.cMu
                        elide: Text.ElideRight
                    }
                    PlasmaComponents3.Label {
                        Layout.fillWidth: true
                        visible: root.album !== ""
                        text: root.album
                        color: root.cMu
                        opacity: 0.7
                        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.9
                        elide: Text.ElideRight
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                visible: root.hasLength
                spacing: 10

                PlasmaComponents3.Label {
                    text: root.fmt(root.position)
                    color: root.cMu
                    font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
                }
                Seek {
                    Layout.fillWidth: true
                    ratio: root.hasLength ? Math.min(1, root.position / root.length) : 0
                    onSeekTo: (r) => root.send("seek " + Math.round(r * root.length))
                }
                PlasmaComponents3.Label {
                    text: "-" + root.fmt(root.length - root.position)
                    color: root.cMu
                    font.pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 10

                RoundBtn {
                    size: 40
                    icon: "media-skip-backward"
                    onClicked: root.send("prev")
                }
                RoundBtn {
                    size: 46
                    primary: true
                    icon: root.playing ? "media-playback-pause" : "media-playback-start"
                    onClicked: root.send("toggle")
                }
                RoundBtn {
                    size: 40
                    icon: "media-skip-forward"
                    onClicked: root.send("next")
                }
            }

            // Acciones rápidas, solo íconos. Me gusta / aleatorio / repetir solo con la API de FLACo!.
            RowLayout {
                Layout.fillWidth: true
                spacing: 4

                QuickBtn {
                    visible: root.hasApi
                    glyph: root.liked ? "\u2665" : "\u2661"
                    active: root.liked
                    activeColor: root.cLike
                    onClicked: root.send("like")
                }
                QuickBtn {
                    visible: root.hasApi
                    icon: "media-playlist-shuffle"
                    active: root.shuffle
                    onClicked: root.send("shuffle")
                }
                QuickBtn {
                    visible: root.hasApi
                    icon: root.repeat === 2 ? "media-playlist-repeat-song" : "media-playlist-repeat"
                    active: root.repeat > 0
                    onClicked: root.send("repeat")
                }

                Item { Layout.fillWidth: true }

                QuickBtn {
                    icon: root.vol <= 0 ? "audio-volume-muted"
                        : root.vol < 0.34 ? "audio-volume-low"
                        : root.vol < 0.67 ? "audio-volume-medium" : "audio-volume-high"
                    onClicked: root.send("volume " + (root.vol > 0 ? "0" : "0.5"))
                }
                Seek {
                    Layout.preferredWidth: 96
                    ratio: root.vol
                    onSeekTo: (r) => root.send("volume " + r.toFixed(2))
                }
            }
        }
    }
}
