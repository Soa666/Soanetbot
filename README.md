# SoanetBot - Discord IRC Bridge Bot

Ein Discord-Bot, der als Brücke zwischen Discord und IRC fungiert, mit zusätzlichen Features wie RSS-Feed-Überwachung und xREL-Integration.

## Features

- **IRC-zu-Discord Bridge**: Empfängt Nachrichten von IRC und leitet sie an Discord weiter
- **RSS-Feed-Überwachung**: Automatische Benachrichtigungen bei neuen RSS-Einträgen
- **xREL-Integration**: Suche und Benachrichtigungen für Releases
- **Watchlist**: Persönliche Watchlist für Titel-Benachrichtigungen
- **Web-UI**: Konfigurationsoberfläche für den Bot

## Installation

1. Repository klonen:
   ```bash
   git clone https://github.com/Soa666/Soanetbot.git
   cd Soanetbot
   ```

2. Virtual Environment erstellen:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. Abhängigkeiten installieren:
   ```bash
   pip install -r requirements.txt
   ```

4. Konfiguration:
   ```bash
   cp .env.example .env
   # .env mit deinen Werten bearbeiten
   ```

5. Datenbank initialisieren:
   ```bash
   python init_db.py
   ```

6. Bot starten:
   ```bash
   python discord_bot.py
   ```

## Konfiguration

Siehe `.env.example` für alle verfügbaren Konfigurationsoptionen.

## Projektstruktur

```
├── discord_bot.py      # Haupt-Bot-Datei
├── web_ui_app.py       # Web-UI für Konfiguration
├── init_db.py          # Datenbank-Initialisierung
├── commands/           # Discord-Commands
│   ├── irc_commands.py
│   ├── utility_commands.py
│   ├── watchlist_commands.py
│   └── webhook_commands.py
├── utils/              # Hilfsfunktionen
│   ├── config_manager.py
│   └── password.py
└── templates/          # HTML-Templates für Web-UI
```

## Dokumentation

- [SETUP.md](SETUP.md) - Detaillierte Installationsanleitung
- [MIGRATION.md](MIGRATION.md) - Migrations-Hinweise
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) - Problemlösungen
- [WATCHLIST_INFO.md](WATCHLIST_INFO.md) - Watchlist-Dokumentation

## Lizenz

Private Nutzung
