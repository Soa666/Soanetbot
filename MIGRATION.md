# Migrations-Anleitung

## Von alter zu neuer Version migrieren

### 1. Backup erstellen

```bash
cp bot_config.db bot_config.db.backup
```

### 2. Dependencies aktualisieren

```bash
pip install -r requirements.txt
```

Dies installiert `bcrypt` für sicheres Passwort-Hashing.

### 3. .env Datei erstellen

Erstelle eine `.env` Datei (siehe `SETUP.md` für Details) und füge alle Secrets hinzu:

- `DISCORD_BOT_TOKEN` - Dein Discord Bot Token
- `IRC_PASSWORD` - Dein IRC Passwort
- `ADMIN_PASSWORD` - Optional: Neues Admin-Passwort für Web-UI

### 4. Datenbank aktualisieren

Falls du eine bestehende Datenbank hast:

```bash
python3 init_db.py
```

Dies aktualisiert die Datenbank-Struktur und lädt Werte aus `.env`.

**WICHTIG:** 
- Der alte Discord Token in `init_db.py` wurde entfernt
- Du MUSST den Token in `.env` setzen, sonst startet der Bot nicht

### 5. Passwort-Migration

Die neue Version unterstützt automatisch alte SHA256-Hashes. Beim nächsten Login:

1. Alte SHA256-Hashes werden erkannt und akzeptiert
2. Beim Passwort-Änderung wird automatisch zu bcrypt migriert
3. Neue Passwörter werden immer mit bcrypt gehasht

**Empfehlung:** Ändere alle Passwörter nach der Migration, um auf bcrypt umzusteigen.

### 6. Token aus Git entfernen

Falls du den Code in Git hast:

```bash
# Prüfe ob Token noch im Git-History ist
git log -p | grep -i "DISCORD_TOKEN"

# Falls ja, entferne ihn aus dem History (Vorsicht!)
# Oder generiere einen neuen Token
```

**WICHTIG:** Wenn der Token in Git committed wurde, ist er kompromittiert!
- Gehe zu https://discord.com/developers/applications
- Generiere einen neuen Bot Token
- Setze ihn in `.env`

### 7. Bot neu starten

```bash
python3 discord_bot.py
```

## Was sich geändert hat

### Sicherheit
- ✅ Secrets werden nicht mehr im Code gespeichert
- ✅ Passwort-Hashing von SHA256 auf bcrypt umgestellt
- ✅ `.env` Datei für alle Secrets
- ✅ `.gitignore` aktualisiert

### Code-Struktur
- ✅ Gemeinsames Passwort-Utility-Modul (`utils/password.py`)
- ✅ Legacy SHA256-Support für Migration
- ✅ Bessere Fehlermeldungen

## Troubleshooting

### "DISCORD_TOKEN nicht gefunden"
- Prüfe ob `.env` Datei existiert
- Prüfe ob `DISCORD_BOT_TOKEN` (nicht `DISCORD_TOKEN`) in `.env` steht
- Prüfe ob `.env` im richtigen Verzeichnis liegt

### "Login funktioniert nicht"
- Alte SHA256-Hashes werden unterstützt
- Falls Login fehlschlägt, prüfe ob Passwort-Hash korrekt in DB ist
- Versuche Passwort über Web-UI zu ändern (migriert zu bcrypt)

### "IRC-Verbindung schlägt fehl"
- Prüfe ob `IRC_PASSWORD` in `.env` gesetzt ist
- Prüfe ob andere IRC-Einstellungen korrekt sind










