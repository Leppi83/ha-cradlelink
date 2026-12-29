<img src="custom_components/cradlelink/brand/icon.png" alt="CradleLink" width="96" height="96">

# CradleLink für Home Assistant

Die Integration legt je Sender ein eigenes Gerät an. Sie verarbeitet die HTTPS-Meldungen aus CradleLink 0.1.22 (6) und benötigt weder YAML noch einen globalen HA-Zugriffstoken. Getestet mit Home Assistant Core 2026.12.4. Mindestversion für diese Ausgabe ist 2026.12.0.

## Installation

1. In HACS das Menü **Benutzerdefinierte Repositories** öffnen.
2. `https://github.com/Leppi83/ha-cradlelink` als Typ **Integration** eintragen.
3. In HACS nach **CradleLink** suchen, herunterladen und Home Assistant neu starten.
4. Unter **Einstellungen → Geräte & Dienste → Integration hinzufügen** nach **CradleLink** suchen.

Alternativ den Ordner `custom_components/cradlelink` nach `/config/custom_components/cradlelink` kopieren. Die manifest.json muss direkt in diesem Ordner liegen. Danach Home Assistant neu starten.

## Sender einrichten

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → CradleLink** öffnen. Einen Namen vergeben, etwa Kinderzimmer. „Nur lokale Anfragen“ eingeschaltet lassen, wenn die URL im Heimnetz erreichbar ist. Prüfen, ob ein vorgeschalteter Proxy die echte Clientadresse korrekt übermittelt.
2. In der iOS-App **Sender → Einstellungen → Externe Alarme → Home Assistant** öffnen. Zuerst die HTTPS-Adresse einschließlich eines eventuell benötigten Ports ohne Pfad eintragen. Danach die von HA angezeigte geheime Webhook-ID kopieren und im zweiten Feld einsetzen. Diese ID wird nur bei der Einrichtung angezeigt. Sie gehört weder in Screenshots noch in Serverlogs. Backups der HA-Konfiguration schützen.
3. Ereignisse auswählen. Für die Weiterleitung jeder erkannten Weinen-Meldung die Option „Weinen nur ohne WLAN-Bestätigung weiterleiten“ ausschalten. Die App begrenzt gleiche Ereignistypen auf eine Weiterleitung pro 30 Sekunden. Bei Bedarf die minütliche Akkuübertragung einschalten. Speichern und Einrichtung in HA abschließen.
4. In der App **Externen Testalarm senden**. Auf dem HA-Gerät das neue Ereignis vom Typ `test` und die Uhrzeit prüfen. Ein HTTP-Erfolg allein reicht als Nachweis nicht. Bei Nutzung einer öffentlichen HTTPS-Adresse zuerst internes DNS prüfen. Akzeptiert HA die Anfrage wegen der Quelladresse nicht, bei Bedarf den Eintrag neu erstellen und die lokale Einschränkung bewusst aufheben. Wer die ID kennt und den Endpunkt erreicht, kann Ereignisse auslösen.
5. Für Benachrichtigungen in HA eine Automation erstellen. Als Auslöser die Zustandsänderung der Ereignis-Entität mit geänderter Zeit verwenden und den Ereignistyp über das Attribut `event_type` prüfen. Für Weinen den Wert `cry` wählen. Weitere Werte sind `test`, `microphone`, `analysis`, `lost` und `restored`. Aktion und Zieltelefon selbst wählen. Die Integration sendet keine automatischen Push-Nachrichten.

„Letzte Meldung“ ist die Empfangszeit in HA. „Empfänger getrennt“ beschreibt die App-Verbindung. Beides ist kein Nachweis einer laufenden Mikrofonüberwachung. Akkustand und Ladezustand werden nach 150 Sekunden ohne neue Akkumeldung als nicht verfügbar markiert. Jeder Sender benötigt eine eigene ID. Zum Widerrufen den Eintrag in HA entfernen und die externe Weiterleitung in CradleLink ausschalten. Zum Ersetzen der ID neu einrichten.

## Live-Ton und Video koppeln

Ab CradleLink für iOS 0.1.24. Der bisherige Webhook bleibt für Alarme aktiv. Ein Update erteilt keine Medienfreigabe.

1. Am iPad **Sender**, **Live** und eine **neue WLAN-Kopplung** wählen. Das Kopplungsfenster geöffnet lassen. iPad und Home Assistant müssen sich im lokalen Netz über IPv4 und Bonjour erreichen. Bei Proxmox eine Netzwerkbrücke mit Multicast verwenden.
2. In HA unter **Einstellungen → Geräte & Dienste → CradleLink** das Menü des vorhandenen Eintrags öffnen. **Neu konfigurieren** wählen, die Medienoption aktiviert lassen und die CL-Kennung des iPads auswählen.
3. Alle sechs Codegruppen vergleichen. Nur bei Übereinstimmung am iPad **Home Assistant · Ton und Bild**, **Nur Ton** oder **Nur Bild** wählen und auf beiden Seiten innerhalb einer Minute bestätigen. Das bisherige Sensorprofil allein erlaubt keine Medien.
4. Die HA-Kopplung am Sender aktiv lassen und für Video die Kamera am iPad einschalten. Später HA als gespeicherten Empfänger auswählen oder zusätzlich zum Telefon aktivieren. HA kann der einzige Empfänger sein. Bis zur Abnahme den Alarmweg über das Telefon beibehalten.
5. In HA die neue Kamera öffnen und bei Bedarf den Ton im Player aktivieren. Bei reiner Tonfreigabe enthält WebRTC keine Videospur. Sperren des iPads beendet die Kamera. Nach dem Abspielen gepufferter Bilder bleibt das Bild schwarz. Die Medienanforderung endet mit der HA-Stream-Sitzung, bei Vorladen oder während des Nachlaufs kann sie weiterlaufen.

HA darf keine Einstellungen des Senders ändern. Die Verbindung nutzt gegenseitiges TLS 1.3. Kamerazugriffe und HA-Sicherungen schützen. Der Eintrag enthält die Empfängeridentität. Berechtigte Nutzer können Medien über HA weitergeben oder aufzeichnen. Zum Widerrufen die Kopplung am Sender löschen und die Medienoption über **Neu konfigurieren** abschalten.

## WebRTC im Dashboard

Ab 0.4.0 verwendet die bestehende Kamera für Livebilder im Dashboard WebRTC. In HACS aktualisieren, HA neu starten und das Dashboard neu laden. Kopplung und YAML bleiben erhalten. Es ist kein zusätzliches Add-on nötig. Eine Live-Kamerakarte verwenden und den Ton im Player aktivieren. Der Browser verlangt dafür eventuell einen Klick. Pro Kamera sind bis zu vier gleichzeitige Dashboard-Sitzungen möglich. Jede erhält nur die am Sender erlaubten Medien.

HA empfängt den authentifizierten Senderstream und kodiert für jeden Betrachter eine eigene verschlüsselte WebRTC-Verbindung. Die Integration konfiguriert keinen externen Vermittlungsdienst oder TURN-Server. HA kann eigene ICE-Einstellungen an den Browser übergeben. Zwischen Browser und HA muss die ausgehandelte Verbindung möglich sein, üblicherweise über UDP auf dynamischen Ports. HTTPS allein reicht bei VLANs, VPNs oder einem Reverse Proxy eventuell nicht aus. Das Dashboard wechselt nicht automatisch auf HLS. Bei Problemen zuerst im Netz der HA-VM testen. Keine UDP-Ports ins Internet freigeben.

Die Aktion `camera.play_stream` nutzt weiterhin HLS und kann parallel laufen. Pufferung und Nachlaufzeit von HLS gelten weiterhin für Cast. Wenn du das Dashboard schließt, laufen andere Wiedergaben weiter. Livebild und Alarmweg getrennt testen.

## Videoqualität und Kopplung

Ab iOS-App 0.1.30 und Integration 0.3.0 zeigt der Sender bei erkannten HA-Anfragen nur die drei passenden Medienprofile. Vor der Freigabe den Prüfcode vergleichen. Fehlt der Bonjour-Hinweis, das HA-Medienprofil manuell wählen. Bestehende Kopplungen bleiben gültig.

Bei ausgeschaltetem Video am Sender Sparsam (320 × 240, bis 4 fps), Standard (640 × 480, bis 8 fps, voreingestellt) oder HD (1280 × 720, bis 10 fps) wählen. Video vor dem Dashboard starten. Ältere aktive Empfänger begrenzen die gemeinsame Quelle auf 320 Pixel. HA legt das HLS-Ausgabeformat beim Wiedergabestart fest. Nach einem Wechsel alle Wiedergaben stoppen, die HA-Sitzung auslaufen lassen und das Dashboard neu öffnen. Kamera, Bandbreite und die Grenze von 256 KiB pro JPEG können Qualität und Bildrate begrenzen.

## Getrennte VLANs

Ab CradleLink für iOS 0.1.27 funktionieren Kopplung und signierte Verbindungen automatisch über VLAN-Grenzen hinweg. Dafür ist keine Einstellung in der App nötig. Für einen Nest Hub **Home Assistant · Ton und Bild** auswählen. Bestehende signierte Kopplungen behalten ihre Rechte. Bei Version 0.1.26 das iPad aktualisieren oder vor der Kopplung **Home Assistant in anderem lokalen Netz** einschalten.

Beide Seiten brauchen private IPv4-Adressen (RFC 1918). Bonjour für `_cradlepair._tcp` und `_cradlelive._tcp` weiterleiten. HA muss die angekündigten, wechselnden TCP-Ports am iPad erreichen können, einschließlich Rückverkehr. Firewallregeln auf diese beiden Geräte begrenzen. Sichtbarkeit allein belegt keine TCP-Verbindung. Keine Internet-Portfreigaben einrichten. Bei Kopplungsfehlern zeigt das HA-Protokoll Schritt (`resolve`, `tcp_connect`, `exchange`, `confirm`) und Fehlertyp ohne Fehlertext oder Schlüssel.

Dashboard und Nest Hub teilen sich eine Verbindung zum Sender. In der Live-Kamerakarte und der Aktion dieselbe Kamera auswählen. Der Hub muss die Medien-URL von HA erreichen können.

## Google Nest

### Empfohlen für den Nest Hub – WebRTC über eine Dashboard-Ansicht

Auf einem Nest Hub der ersten Generation funktionierten Bild und Ton mit HA Core 2026.12.3, CradleLink 0.4.0 und Advanced Camera Card 8.3.0. Das Bild erschien nahezu in Echtzeit. Die Tonverzögerung wurde nicht gemessen. Die Standardkarte blieb bei diesem Test stumm.

1. Google Cast und eine für den Hub erreichbare HA-HTTPS-URL einrichten. Advanced Camera Card über HACS installieren. Auf dem iPad „Live“, Mikrofon und Video einschalten und „Home Assistant · Ton und Bild“ freigeben.
2. Eine eigene Ansicht nur für die Kamera anlegen. Beispielpfad `/dashboard-cradlelink/live`. Den folgenden Code im YAML-Editor einer manuellen Karte einsetzen und die Kamera-ID ersetzen. Der Ton startet automatisch, sobald die Karte sichtbar und ausgewählt ist. Diese Ansicht nur auf vertrauenswürdigen Displays öffnen.

```yaml
type: custom:advanced-camera-card
cameras:
  - camera_entity: camera.cradlelink
    live_provider: ha
view:
  default: live
live:
  auto_unmute: [selected, visible]
  auto_mute: []
```

3. Unter Einstellungen → Automationen & Szenen → Skripte ein Skript anlegen und im YAML-Editor einfügen. Player-ID und beide Pfade anpassen. Das Skript beendet die bisherige Wiedergabe. Die drei Sekunden gehören zum Startvorgang. Die Live-Verzögerung wird separat gemessen.

```yaml
alias: CradleLink Nest Hub
mode: restart
sequence:
  - action: media_player.turn_off
    target:
      entity_id: media_player.nest_hub
  - delay: "00:00:03"
  - action: cast.show_lovelace_view
    data:
      entity_id: media_player.nest_hub
      dashboard_path: dashboard-cradlelink
      view_path: live
```

Zum Beenden `media_player.turn_off` für den Hub aufrufen. Das Skript kann auch ein Dashboard-Button starten. Bei fehlendem Ton zuerst die folgenden Werte prüfen.

### Verbindung, Ton und Alarmende

Ab Integration 0.5.0 beim gekoppelten Gerät unter Einstellungen → Geräte & Dienste die Entitäten öffnen. Die Messwerte benötigen keine zweite Kopplung.

| Anzeige | Bedeutung |
|---|---|
| Senderverbindung | Authentifizierte Mediensitzung mit empfangenem Heartbeat, auch im Alarmmodus. Webhooks allein liefern diesen Status nicht. |
| Mikrofoneingang | Im Live-Modus in den letzten zwei Sekunden Pegel oder Ton vom Sender erhalten. Kein direkter Zugriff auf den iOS-Mikrofonschalter. |
| Tonempfang | Frische Audiopakete inklusive gemeldeter Stille. Ein Pegel allein oder in HA aufgefüllte Stille zählt nicht. |
| Audiopegel | Digitaler RMS-Pegel in dBFS. −96 ist die Untergrenze, 0 die Vollaussteuerung. Keine Messung des Schalldrucks im Raum. |
| Empfangene Auflösung | Pixelmaße des aktuellen JPEGs vor der Umwandlung für das Dashboard. Ohne frische Bilder nicht verfügbar. |

Das iPad sendet Ton nur im Live-Modus mit laufender Mikrofonaufnahme, passender Freigabe und einer Tonanforderung. Ohne Anforderung sendet es nur Pegel. Die Tonanzeigen gibt es nur bei Tonfreigabe. Bei aktivem Tonempfang und hörbarem Pegel Stummschaltung, Lautstärke und Karteneinstellungen prüfen. Den Pegel bei Bedarf vom Recorder ausschließen, um keine langfristige Geräuschhistorie zu speichern.

Ab iOS-App 0.1.32 folgt auf ein von HA angenommenes `cry` das Ereignis `cry_ended`, sobald die Analyse 1,5 Sekunden lang durchgehend kein Weinen mehr erkannt hat. Ausfall, Abbruch und Testalarm zählen nicht als Ruhe. Für Automationen den Zeitstempel der Alarm-Entität beobachten und nach `event_type` filtern. Für jeden erkannten Alarm die Option „Weinen nur ohne Empfangsbestätigung weiterleiten“ deaktivieren. Eine maximale Laufzeit vorsehen, falls das Endereignis ausbleibt.

### Langsamerer Rückweg über HLS

Ab 0.4.1 nutzt die gewohnte Aktion `camera.play_stream` für CradleLink HLS-Segmente von etwa einer Sekunde. Bei aktiviertem Low-Latency-HLS enthält die Wiedergabeliste zusätzlich Teilsegmente von einer halben Sekunde. Der Nest Hub bestimmt die Größe seines eigenen Puffers. Das Dashboard verwendet weiterhin WebRTC. Nach dem Update HA neu starten und eine neue Cast-Sitzung starten. Die globalen Stream-Einstellungen und die Kopplung bleiben erhalten.

Zum Messen eine Uhr mit Sekundenanzeige filmen und nach 30 Sekunden Wiedergabe die Anzeige auf dem Hub mit dem Original vergleichen. Die Startzeit separat messen. Wächst der Abstand während der Wiedergabe, Standard mit HD vergleichen und die Auslastung der HA-VM prüfen.

Google Cast in HA einrichten. Unter **Entwicklerwerkzeuge → Aktionen** die [Beispiele für Nest Hub und Nest-Lautsprecher](README.md#play-on-google-nest) mit den eigenen Entity-IDs ausführen. Für Bild und Ton auf dem Hub dient `camera.play_stream`, für reinen Ton `cradlelink.play_audio`. Letzteres erfordert Administratorrechte, eine erreichbare HA-HTTPS-Adresse mit gültigem Zertifikat und einen Player für MP3-Livestreams. Der einmalige Link ist 45 Sekunden zum Start gültig. Zum Beenden `media_player.media_stop` am Player ausführen.

Cast kann Musik oder eine Kiosk-Anzeige ersetzen. Die vorherige Wiedergabe wird nicht automatisch wiederhergestellt. Es startet keine automatische Übertragung. HLS hat eine Verzögerung. Den Stream nie als einzigen Alarmweg verwenden. Die HA-Verbindung hat keinen Bluetooth-Rückfall.
