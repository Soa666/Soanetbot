# Setup-Anleitung für Discord Bot

## ⚠️ WICHTIG: Sicherheit

**Der Bot verwendet jetzt `.env` Dateien für alle Secrets. Diese Dateien dürfen NIEMALS in Git committed werden!**

## Erste Schritte

### 1. Dependencies installieren

```bash
pip install -r requirements.txt
```

### 2. .env Datei erstellen

Erstelle eine `.env` Datei im Hauptverzeichnis mit folgendem Inhalt:

```bash
# Discord Bot Token (https://discord.com/developers/applications)
DISCORD_BOT_TOKEN=DEIN_DISCORD_BOT_TOKEN_HIER

# Discord Server und Channel IDs
DISCORD_GUILD_ID=1001827823956271115
DISCORD_CHANNEL_ID=1386328194709196872
DISCORD_ANNOUNCER_CHANNEL_ID=1393186372378038282
OWNER_DISCORD_IDS=276455527276478465,704704951330537532

# IRC Konfiguration
IRC_SERVER=192.168.178.84
IRC_PORT=65001
IRC_NICK=Soa
IRC_PASSWORD=DEIN_IRC_PASSWORT_HIER
IRC_ENCODING=iso-8859-1

# Ports
IRC_WEBHOOK_PORT=8666
WEB_UI_PORT=5001

# Web-UI Admin Passwort (optional, Standard: admin_password)
ADMIN_PASSWORD=dein_sicheres_passwort_hier

# xREL API (optional)
XREL_CLIENT_ID=
XREL_CLIENT_SECRET=
```

### 3. Datenbank initialisieren

```bash
python3 init_db.py
```

Dies erstellt die Datenbank und lädt die Konfiguration aus der `.env` Datei.

**WICHTIG:** 
- Wenn `DISCORD_BOT_TOKEN` nicht in `.env` gefunden wird, kann der Bot nicht starten
- Das Standard-Admin-Passwort ist `admin_password` - ändere es sofort über die Web-UI!

### 4. Bot starten

```bash
python3 discord_bot.py
```

## Passwort-Migration

Wenn du bereits eine Datenbank mit SHA256-gehashten Passwörtern hast, werden diese automatisch unterstützt. Beim nächsten Passwort-Änderung werden sie zu bcrypt migriert.

## Sicherheits-Checkliste

- [ ] `.env` Datei erstellt und mit echten Werten gefüllt
- [ ] `.env` ist in `.gitignore` (sollte bereits enthalten sein)
- [ ] Discord Bot Token neu generiert (falls der alte kompromittiert war)
- [ ] Admin-Passwort geändert (nicht mehr `admin_password`)
- [ ] IRC-Passwort sicher gespeichert
- [ ] Datenbank-Datei (`bot_config.db`) ist in `.gitignore`

## Troubleshooting

### Bot startet nicht - "DISCORD_TOKEN nicht gefunden"
- Prüfe ob `.env` Datei existiert
- Prüfe ob `DISCORD_BOT_TOKEN` in `.env` gesetzt ist
- Prüfe ob `.env` im richtigen Verzeichnis liegt (gleiches Verzeichnis wie `discord_bot.py`)

### Login funktioniert nicht
- Standard-Passwort ist `admin_password`
- Falls Passwort geändert wurde, prüfe ob bcrypt-Hash korrekt in DB gespeichert ist
- Alte SHA256-Hashes werden automatisch unterstützt

### IRC-Verbindung schlägt fehl
- Prüfe `IRC_SERVER`, `IRC_PORT`, `IRC_NICK` und `IRC_PASSWORD` in `.env`
- Prüfe Firewall-Einstellungen










