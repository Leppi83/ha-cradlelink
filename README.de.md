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

## Grenzen dieser Version

Die App benötigt für die laufende Überwachung weiterhin eine direkte CradleLink-Verbindung. Die Integration nimmt keine Medien entgegen und kann den Sender nicht steuern. Wer wechselt, verwendet die neu generierte ID und kann die alte Automation nach erfolgreichem Test deaktivieren. Bei Ausfall des Netzwegs werden Ereignisse nicht nachgeliefert. Die direkte Alarmierung beibehalten.
