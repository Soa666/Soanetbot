# Troubleshooting

## Web-UI startet nicht (Exit Code 1)

### Problem: `ModuleNotFoundError: No module named 'bcrypt'`

**Lösung:**
```bash
cd /home/soa/discordbot
source venv/bin/activate  # Falls venv verwendet wird
pip install bcrypt
```

Oder installiere alle Dependencies:
```bash
pip install -r requirements.txt
```

## Port bereits in Verwendung

### Problem: `Address already in use` / `Port 8666 is in use`

**Ursache:** Ein anderer Prozess verwendet bereits Port 8666.

**Lösung 1: Prüfe welcher Prozess den Port verwendet**
```bash
sudo lsof -i :8666
# oder
sudo netstat -tulpn | grep 8666
```

**Lösung 2: Beende den alten Prozess**
```bash
# Finde die PID
sudo lsof -i :8666

# Beende den Prozess (ersetze PID)
sudo kill -9 <PID>
```

**Lösung 3: Ändere den Port in der Konfiguration**

1. In `.env` ändern:
   ```
   IRC_WEBHOOK_PORT=8667  # Anderen Port verwenden
   ```

2. Datenbank aktualisieren:
   ```bash
   python3 init_db.py
   ```

3. Services neu starten:
   ```bash
   sudo systemctl restart soanetapp-discordbot.service
   ```

## Watchlist-Fehler: `'list' object has no attribute 'get'`

**Problem:** Die `search_xrel()` Funktion gibt ein Tuple zurück `(results, debug_msg)`, aber der Code erwartet nur eine Liste.

**Status:** ✅ Behoben in der neuesten Version

**Falls der Fehler weiterhin auftritt:**
- Bot neu starten: `sudo systemctl restart soanetapp-discordbot.service`
- Prüfe ob die neueste Version läuft

## Import-Fehler in web_ui_app.py

### Problem: `ModuleNotFoundError: No module named 'utils.password'`

**Lösung:**
1. Prüfe ob `utils/password.py` existiert:
   ```bash
   ls -la /home/soa/discordbot/utils/
   ```

2. Falls nicht vorhanden, erstelle das Verzeichnis:
   ```bash
   mkdir -p /home/soa/discordbot/utils
   ```

3. Installiere bcrypt:
   ```bash
   pip install bcrypt
   ```

## Service-Logs prüfen

### Discord Bot Logs:
```bash
sudo journalctl -u soanetapp-discordbot.service -f
```

### Web-UI Logs:
```bash
sudo journalctl -u discordbot-webui.service -f
```

### Letzte 50 Zeilen:
```bash
sudo journalctl -u soanetapp-discordbot.service -n 50
sudo journalctl -u discordbot-webui.service -n 50
```

## Datenbank-Probleme

### Problem: `sqlite3.OperationalError: no such table`

**Lösung:** Datenbank neu initialisieren
```bash
cd /home/soa/discordbot
python3 init_db.py
```

### Problem: Commands-Konfiguration fehlt

**Lösung:** Web-UI starten (initialisiert automatisch Standard-Commands)
```bash
sudo systemctl restart discordbot-webui.service
```

## Häufige Probleme

### 1. Bot startet nicht - "DISCORD_TOKEN nicht gefunden"
- Prüfe `.env` Datei existiert
- Prüfe `DISCORD_BOT_TOKEN` ist gesetzt (nicht `DISCORD_TOKEN`!)
- Führe `python3 init_db.py` aus

### 2. Web-UI Login funktioniert nicht
- Standard-Passwort ist `admin_password`
- Passwort kann über Web-UI geändert werden
- Alte SHA256-Hashes werden automatisch unterstützt

### 3. IRC-Verbindung schlägt fehl
- Prüfe `IRC_SERVER`, `IRC_PORT`, `IRC_NICK`, `IRC_PASSWORD` in `.env`
- Prüfe Firewall-Einstellungen
- Prüfe ob ZNC läuft

### 4. Commands funktionieren nicht
- Prüfe ob Bot online ist: `sudo systemctl status soanetapp-discordbot.service`
- Prüfe Bot-Logs auf Fehler
- Prüfe ob Command in Web-UI aktiviert ist (`/commands`)










