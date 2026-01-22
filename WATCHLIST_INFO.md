# Watchlist-Funktion - Dokumentation

## ✅ Funktioniert die Watchlist?

**Ja, die Watchlist-Funktion funktioniert!** Hier ist wie:

## Funktionen

### 1. Titel zur Watchlist hinzufügen
```
!watch Kreator: Hate & Hope
```
- Fügt den Titel zur persönlichen Watchlist hinzu
- Sucht sofort auf xREL nach vorhandenen Releases
- Zeigt Debug-Informationen an

### 2. Watchlist anzeigen
```
!watchlist
```
- Zeigt alle Titel auf deiner persönlichen Watchlist
- Mit Datum wann sie hinzugefügt wurden

### 3. Titel entfernen
```
!unwatch Kreator: Hate & Hope
```
- Entfernt einen Titel von deiner Watchlist

## Automatische Benachrichtigungen

### Hintergrundaufgabe
- Läuft **alle 10 Minuten** automatisch
- Prüft alle Titel in der Watchlist
- Sucht auf xREL nach neuen Releases
- Sendet **private Discord-Nachricht** wenn neuer Release gefunden wird

### Wie funktioniert es?

1. **Beim Hinzufügen:**
   - Titel wird in Datenbank gespeichert
   - Sofortige Suche auf xREL (zeigt Debug-Info)
   - Wenn bereits Releases existieren → Hinweis wird angezeigt

2. **Hintergrundprüfung (alle 10 Minuten):**
   - Bot durchsucht alle Watchlist-Titel
   - Sucht auf xREL nach neuen Releases
   - Vergleicht Release-IDs mit bereits notierten Releases
   - Wenn neuer Release gefunden:
     - Sendet private Discord-Nachricht an alle User die diesen Titel beobachten
     - Speichert Release-ID um Duplikate zu vermeiden

## Beispiel-Ablauf

```
User: !watch Kreator: Hate & Hope
Bot: [xREL Debug Info]
Bot: ✅ 'Kreator: Hate & Hope' wurde zu deiner Watchlist hinzugefügt.

[10 Minuten später - automatisch]
Bot prüft Watchlist...
Bot findet neuen Release auf xREL
Bot sendet private Nachricht:
  "Neuer Release gefunden für 'Kreator: Hate & Hope'
   Kreator.Hate.and.Hope.2024.1080p.WEB.h264-GROUP
   [Zum Release](https://...)"

[Weitere 10 Minuten später]
Bot prüft erneut...
Release-ID bereits notiert → keine neue Nachricht
```

## Wichtige Hinweise

### xREL API
- Die Suche verwendet: `https://xrel-api.nfos.to/v2/search/releases.json`
- Sucht in `scene=true` und `p2p=true`
- Limit: 5 Ergebnisse pro Suche

### Benachrichtigungen
- Werden als **private Discord-Nachricht** gesendet
- Nur wenn **neue** Releases gefunden werden (nicht bereits notierte)
- Jeder User bekommt nur Benachrichtigungen für seine eigenen Watchlist-Titel

### Fehlerbehandlung
- Wenn xREL API nicht erreichbar → Fehler wird geloggt, aber Watchlist läuft weiter
- Wenn User nicht gefunden wird → Fehler wird geloggt, andere User bekommen trotzdem Benachrichtigungen
- Wenn Bot nicht berechtigt ist, private Nachrichten zu senden → Fehler wird geloggt

## Prüfen ob Watchlist läuft

### Bot-Logs prüfen:
```bash
sudo journalctl -u soanetapp-discordbot.service -f | grep -i watchlist
```

### Erwartete Log-Ausgaben:
```
INFO - Watchlist-Checker gestartet.
INFO - Starte Watchlist-Prüfung...
INFO - Neuer Release für 'Kreator: Hate & Hope' gefunden: ...
INFO - Benachrichtigung an User Soa666 gesendet.
INFO - Watchlist-Prüfung abgeschlossen.
```

## Troubleshooting

### Problem: Keine Benachrichtigungen erhalten

**Mögliche Ursachen:**
1. Bot kann keine privaten Nachrichten senden
   - Lösung: Prüfe Bot-Berechtigungen im Discord Server
   
2. Watchlist-Checker läuft nicht
   - Lösung: Prüfe Bot-Logs auf "Watchlist-Checker gestartet"
   - Lösung: Bot neu starten: `sudo systemctl restart soanetapp-discordbot.service`

3. Keine neuen Releases gefunden
   - Normal: xREL hat noch keine neuen Releases für diesen Titel
   - Die Watchlist prüft weiterhin alle 10 Minuten

4. Release wurde bereits notiert
   - Normal: Jeder Release wird nur einmal benachrichtigt
   - Um erneut benachrichtigt zu werden: Titel entfernen und neu hinzufügen

### Problem: Debug-Nachricht zeigt keine Ergebnisse

**Normal wenn:**
- Titel ist noch nicht auf xREL verfügbar
- Suche findet keine passenden Releases
- xREL API hat keine Treffer

**Die Watchlist funktioniert trotzdem:**
- Titel wird gespeichert
- Hintergrundprüfung läuft weiter
- Benachrichtigung kommt, sobald Release verfügbar ist

## Erweiterte Funktionen (zukünftig)

- [ ] Benachrichtigungen in bestimmten Channels statt privat
- [ ] Konfigurierbare Prüfintervalle
- [ ] Mehrere Suchbegriffe pro Titel
- [ ] Watchlist-Statistiken
- [ ] Export/Import der Watchlist










