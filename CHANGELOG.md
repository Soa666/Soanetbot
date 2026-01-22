# Changelog - Sicherheits-Updates

## [2024-12-XX] Sicherheits-Refactoring

### 🔒 Kritische Sicherheitsverbesserungen

#### 1. Secrets aus Code entfernt
- ❌ **VORHER:** Discord Token, IRC-Passwörter und andere Secrets waren hardcodiert in `init_db.py`
- ✅ **JETZT:** Alle Secrets werden aus `.env` Datei geladen
- ✅ `.gitignore` erstellt, um `.env` und Datenbanken aus Git auszuschließen

#### 2. Passwort-Hashing verbessert
- ❌ **VORHER:** SHA256 (unsicher, zu schnell, kein Salt)
- ✅ **JETZT:** bcrypt (sicher, langsam, mit Salt)
- ✅ Legacy SHA256-Support für Migration vorhanden
- ✅ Automatische Migration zu bcrypt beim Passwort-Änderung

#### 3. Neue Module
- ✅ `utils/password.py` - Gemeinsames Passwort-Hashing-Modul
- ✅ Wiederverwendbare Funktionen: `hash_password()`, `verify_password()`

### 📝 Neue Dateien

- `.gitignore` - Schützt Secrets vor Git-Commits
- `SETUP.md` - Setup-Anleitung für neue Installationen
- `MIGRATION.md` - Migrations-Anleitung für bestehende Installationen
- `utils/password.py` - Passwort-Hashing-Utilities
- `utils/__init__.py` - Utils-Package

### 🔧 Geänderte Dateien

#### `init_db.py`
- Entfernt: Hardcodierte Secrets (Token, Passwörter)
- Hinzugefügt: `.env` Support
- Geändert: Passwort-Hashing zu bcrypt
- Verbessert: Bessere Fehlermeldungen und Warnungen

#### `web_ui_app.py`
- Geändert: Login verwendet jetzt `verify_password()` (bcrypt)
- Geändert: Passwort-Änderung verwendet `hash_password()` (bcrypt)
- Entfernt: Direkte `hashlib.sha256` Verwendung

#### `discord_bot.py`
- Verbessert: Bessere Fehlermeldungen wenn Token fehlt
- Hinzugefügt: Hinweis auf `SETUP.md` bei fehlendem Token

#### `requirements.txt`
- Hinzugefügt: `bcrypt` für sicheres Passwort-Hashing

### ⚠️ Breaking Changes

**WICHTIG:** Diese Änderungen erfordern manuelle Schritte:

1. **`.env` Datei erstellen** - Siehe `SETUP.md`
2. **DISCORD_BOT_TOKEN setzen** - Der alte Token im Code ist entfernt
3. **IRC_PASSWORD setzen** - Muss in `.env` gesetzt werden
4. **Dependencies installieren** - `pip install -r requirements.txt`

### 🔄 Migration

Bestehende Installationen können mit `MIGRATION.md` migriert werden. Die Migration ist rückwärtskompatibel:
- Alte SHA256-Hashes werden weiterhin akzeptiert
- Automatische Migration zu bcrypt beim Passwort-Änderung

### 📋 Nächste Schritte (geplant)

- [ ] ConfigManager in gemeinsames Modul auslagern
- [ ] Code-Struktur: Module erstellen (bot/, irc/, database/, web/)
- [ ] Type Hints hinzufügen
- [ ] Bessere Fehlerbehandlung
- [ ] Connection Pooling für Datenbank
- [ ] Async DB-Operationen










