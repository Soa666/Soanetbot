import sqlite3
import os
import json
from dotenv import load_dotenv
from utils.password import hash_password

# Lade Umgebungsvariablen
load_dotenv()

# Pfad zur Datenbankdatei
DB_FILE = 'bot_config.db'

def create_and_init_db():
    """
    Erstellt die SQLite-Datenbank und initialisiert die Konfigurationstabelle.
    Lädt Konfiguration aus .env Datei oder verwendet Standardwerte.
    """
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()

        # Konfigurationstabelle erstellen
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        ''')

        # Benutzertabelle für die Web UI Authentifizierung erstellen
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_hash TEXT
            )
        ''')

        # Lade Konfiguration aus .env oder verwende Standardwerte (OHNE Secrets!)
        print("Initialisiere Konfigurationstabelle...")
        print("⚠️  WICHTIG: Secrets (Token, Passwörter) müssen in .env Datei gespeichert werden!")
        
        # Nur nicht-sensitive Konfiguration hier setzen
        default_config = {
            "DISCORD_CHANNEL_ID": os.getenv("DISCORD_CHANNEL_ID", "1386328194709196872"),
            "DISCORD_GUILD_ID": os.getenv("DISCORD_GUILD_ID", "1001827823956271115"),
            "DISCORD_ANNOUNCER_CHANNEL_ID": os.getenv("DISCORD_ANNOUNCER_CHANNEL_ID", "1393186372378038282"),
            "OWNER_DISCORD_IDS": os.getenv("OWNER_DISCORD_IDS", "276455527276478465,704704951330537532"),
            "IRC_WEBHOOK_PORT": os.getenv("IRC_WEBHOOK_PORT", "8666"),
            "IRC_SERVER": os.getenv("IRC_SERVER", "192.168.178.84"),
            "IRC_PORT": os.getenv("IRC_PORT", "65001"),
            "IRC_NICK": os.getenv("IRC_NICK", "Soa"),
            "IRC_ENCODING": os.getenv("IRC_ENCODING", "iso-8859-1"),
            "WEB_UI_PORT": os.getenv("WEB_UI_PORT", "5001"),
        }
        
        # Secrets aus .env laden (falls vorhanden)
        discord_token = os.getenv("DISCORD_BOT_TOKEN")
        irc_password = os.getenv("IRC_PASSWORD")
        
        if discord_token:
            default_config["DISCORD_TOKEN"] = discord_token
            print("✅ DISCORD_TOKEN aus .env geladen")
        else:
            print("⚠️  WARNUNG: DISCORD_BOT_TOKEN nicht in .env gefunden!")
        
        if irc_password:
            default_config["IRC_PASSWORD"] = irc_password
            print("✅ IRC_PASSWORD aus .env geladen")
        else:
            print("⚠️  WARNUNG: IRC_PASSWORD nicht in .env gefunden!")
        
        # Speichere Konfiguration
        for key, value in default_config.items():
            cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, str(value)))
        print("Konfiguration wurde eingefügt/aktualisiert.")
        
        # Lade Listen aus .env (falls vorhanden)
        irc_channels_env = os.getenv("IRC_SEARCH_CHANNELS")
        if irc_channels_env:
            try:
                # Versuche JSON zu parsen
                channels_list = json.loads(irc_channels_env)
                if isinstance(channels_list, list):
                    cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", 
                                 ("IRC_SEARCH_CHANNELS", json.dumps(channels_list)))
                    print(f"✅ IRC_SEARCH_CHANNELS aus .env geladen: {channels_list}")
            except json.JSONDecodeError:
                print(f"⚠️  IRC_SEARCH_CHANNELS in .env ist kein gültiges JSON: {irc_channels_env}")
        
        ignored_keywords_env = os.getenv("IGNORED_KEYWORDS")
        if ignored_keywords_env:
            try:
                # Versuche JSON zu parsen
                keywords_list = json.loads(ignored_keywords_env)
                if isinstance(keywords_list, list):
                    cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", 
                                 ("IGNORED_KEYWORDS", json.dumps(keywords_list)))
                    print(f"✅ IGNORED_KEYWORDS aus .env geladen: {keywords_list}")
            except json.JSONDecodeError:
                print(f"⚠️  IGNORED_KEYWORDS in .env ist kein gültiges JSON: {ignored_keywords_env}")

        # Prüfen, ob bereits ein Standardbenutzer vorhanden ist
        cursor.execute("SELECT COUNT(*) FROM users")
        if cursor.fetchone()[0] == 0:
            print("Initialisiere Benutzertabelle mit Standardbenutzer...")
            default_username = "admin"
            # Verwende Passwort aus .env oder generiere ein sicheres Standard-Passwort
            default_password = os.getenv("ADMIN_PASSWORD", "admin_password")
            
            # Verwende bcrypt für Passwort-Hashing
            hashed_password = hash_password(default_password)
            cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (default_username, hashed_password))
            
            if default_password == "admin_password":
                print(f"⚠️  WARNUNG: Standardbenutzer '{default_username}' mit UNSICHEREM Standard-Passwort erstellt!")
                print(f"   Bitte ändere das Passwort über die Web-UI oder setze ADMIN_PASSWORD in .env")
            else:
                print(f"✅ Standardbenutzer '{default_username}' wurde erstellt (Passwort aus .env)")
        else:
            print("Benutzertabelle ist bereits gefüllt. Überspringe Initialisierung der Benutzer.")

        conn.commit()
        print(f"✅ Datenbank '{DB_FILE}' erfolgreich initialisiert.")

    except sqlite3.Error as e:
        print(f"❌ Fehler bei der Datenbankinitialisierung: {e}")
    finally:
        if conn:
            conn.close()

if __name__ == "__main__":
    create_and_init_db()
