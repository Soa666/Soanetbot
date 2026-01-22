"""
ConfigManager - SQLite-basierte Konfigurationsverwaltung für den Discord Bot.
"""
import sqlite3
import hashlib
import json
import os
import logging
from typing import Optional, List, Dict, Any, Tuple

logger = logging.getLogger(__name__)


class ConfigManager:
    def __init__(self, db_name="bot_config.db"):
        # Konvertiere zu absolutem Pfad
        self.db_name = os.path.abspath(db_name)
        self._initialize_db()

    def _initialize_db(self):
        """Initialisiert die SQLite-Datenbank und erstellt Tabellen, falls sie nicht existieren."""
        conn = None
        try:
            # Stelle sicher, dass das Verzeichnis existiert
            db_dir = os.path.dirname(self.db_name)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
                logger.info(f"Verzeichnis für Datenbank erstellt: {db_dir}")
            
            logger.info(f"Initialisiere Datenbank: {self.db_name}")
            conn = sqlite3.connect(self.db_name)
            cursor = conn.cursor()
            
            # Konfigurations-Tabelle (bestehende)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS config (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
            
            # Benutzer-Tabelle (bestehende)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    discord_id INTEGER PRIMARY KEY,
                    irc_username TEXT,
                    irc_password_hash TEXT
                )
            """)

            # Watchlist-Tabelle
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS watchlist (
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, title)
            )
            ''')
            
            # Watched Releases-Tabelle
            # Hinweis: release_id ist TEXT, da xREL Hex-IDs verwendet (z.B. "6202ca6834a9e5")
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS watched_releases (
                title TEXT NOT NULL,
                release_id TEXT NOT NULL,
                PRIMARY KEY (title, release_id)
            )
            ''')

            # XREL-Token-Tabelle
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS xrel_tokens (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            ''')

            # IRC-Nachrichtenverlauf-Tabelle
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS irc_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                raw_data TEXT NOT NULL,
                nick TEXT,
                channel TEXT,
                message_text TEXT,
                parsed_successfully INTEGER DEFAULT 0,
                sent_to_discord INTEGER DEFAULT 0,
                error_message TEXT
            )
            ''')

            # Index für schnelle Suche
            cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_irc_messages_received_at 
            ON irc_messages(received_at DESC)
            ''')
            
            # Commands-Konfiguration-Tabelle
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS commands_config (
                command_name TEXT PRIMARY KEY,
                enabled INTEGER DEFAULT 1,
                channel_id TEXT,
                webhook_url TEXT,
                irc_target TEXT,
                description TEXT,
                requires_param INTEGER DEFAULT 0,
                allowed_user_ids TEXT
            )
            ''')
            
            # RSS-Feed-Einträge-Tabelle (für bereits gesendete Einträge)
            cursor.execute('''
            CREATE TABLE IF NOT EXISTS rss_entries (
                entry_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                link TEXT,
                published_at TIMESTAMP,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            ''')
            
            # Index für schnelle Suche nach Einträgen
            cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_rss_entries_published_at 
            ON rss_entries(published_at DESC)
            ''')
            
            conn.commit()
            logger.info(f"Datenbank '{self.db_name}' erfolgreich initialisiert.")
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Initialisieren der Datenbank: {e}")
        finally:
            if conn:
                conn.close()

    def load_config(self, key):
        """Lädt einen Konfigurationswert aus der Datenbank."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT value FROM config WHERE key = ?", (key,))
                result = cursor.fetchone()
                return result[0] if result else None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Laden der Konfiguration '{key}': {e}")
            return None

    def save_config(self, key, value):
        """Speichert einen Konfigurationswert in der Datenbank."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, value))
                conn.commit()
                logger.info(f"Konfiguration '{key}' gespeichert.")
                return True
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Speichern der Konfiguration '{key}': {e}")
            return False

    def set_user_credentials(
        self, 
        discord_id: int, 
        irc_username: str, 
        irc_password: str
    ) -> bool:
        """
        Speichert IRC-Benutzerdaten (gehashtes Passwort) für einen Discord-Benutzer.
        
        Args:
            discord_id: Die Discord User ID
            irc_username: Der IRC-Benutzername
            irc_password: Das IRC-Passwort (wird gehasht)
            
        Returns:
            True wenn erfolgreich, False bei Fehler
        """
        try:
            password_hash = hashlib.sha256(irc_password.encode()).hexdigest()
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT OR REPLACE INTO users (discord_id, irc_username, irc_password_hash) VALUES (?, ?, ?)",
                               (discord_id, irc_username, password_hash))
                conn.commit()
                logger.info(f"IRC-Anmeldeinformationen für Discord-Benutzer {discord_id} gespeichert.")
                return True
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Speichern der Benutzerdaten für {discord_id}: {e}")
            return False

    def get_user_credentials(self, discord_id: int) -> Optional[Dict[str, str]]:
        """
        Ruft IRC-Benutzerdaten (gehashtes Passwort) für einen Discord-Benutzer ab.
        
        Args:
            discord_id: Die Discord User ID
            
        Returns:
            Dictionary mit 'username' und 'password_hash', oder None wenn nicht gefunden
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT irc_username, irc_password_hash FROM users WHERE discord_id = ?", (discord_id,))
                result = cursor.fetchone()
                if result:
                    return {"username": result[0], "password_hash": result[1]}
                return None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der Benutzerdaten für {discord_id}: {e}")
            return None

    def load_list(self, key: str, default_list: Optional[List[str]] = None) -> List[str]:
        """
        Lädt eine Liste aus der Datenbank und konvertiert sie von JSON.
        
        Args:
            key: Der Konfigurationsschlüssel
            default_list: Standard-Liste falls nicht gefunden
            
        Returns:
            Die geladene Liste oder default_list
        """
        if default_list is None:
            default_list = []
        try:
            json_string = self.load_config(key)
            if json_string:
                return json.loads(json_string)
            return default_list
        except (json.JSONDecodeError, TypeError) as e:
            logger.error(f"Fehler beim Laden oder Parsen der Liste '{key}': {e}")
            return default_list

    def save_list(self, key: str, item_list: List[str]) -> bool:
        """
        Speichert eine Liste in der Datenbank als JSON-String.
        
        Args:
            key: Der Konfigurationsschlüssel
            item_list: Die zu speichernde Liste
            
        Returns:
            True wenn erfolgreich, False bei Fehler
        """
        try:
            json_string = json.dumps(item_list)
            return self.save_config(key, json_string)
        except TypeError as e:
            logger.error(f"Fehler beim Speichern der Liste '{key}': {e}")
            return False
    
    # --- WATCHLIST METHODEN ---
    def add_watch(self, user_id: str, title: str) -> bool:
        """
        Fügt einen Titel zur Watchlist hinzu.
        
        Args:
            user_id: Die Discord User ID als String
            title: Der Titel der zur Watchlist hinzugefügt werden soll
            
        Returns:
            True wenn erfolgreich hinzugefügt, False wenn bereits existiert
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT INTO watchlist (user_id, title) VALUES (?, ?)", (user_id, title))
                conn.commit()
                return True
        except sqlite3.IntegrityError:
            return False

    def remove_watch(self, user_id: str, title: str) -> bool:
        """
        Entfernt einen Titel von der Watchlist.
        Verwendet case-insensitive Vergleich und normalisiert Whitespace.
        
        Args:
            user_id: Die Discord User ID als String
            title: Der Titel der entfernt werden soll (case-insensitive)
            
        Returns:
            True wenn Titel gefunden und entfernt wurde, False wenn nicht gefunden
        """
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            # Lade alle Titel des Users
            cursor.execute("SELECT title FROM watchlist WHERE user_id = ?", (user_id,))
            user_titles = cursor.fetchall()
            
            # Suche case-insensitive und mit normalisiertem Whitespace
            title_normalized = ' '.join(title.split())  # Normalisiert Whitespace
            title_lower = title_normalized.lower()
            
            matching_title = None
            for (db_title,) in user_titles:
                db_title_normalized = ' '.join(db_title.split())
                if db_title_normalized.lower() == title_lower:
                    matching_title = db_title
                    break
            
            if matching_title:
                cursor.execute("DELETE FROM watchlist WHERE user_id = ? AND title = ?", (user_id, matching_title))
                conn.commit()
                return True
            return False

    def get_all_watchlist_items(self) -> List[str]:
        """
        Ruft alle einzigartigen Titel aus der Watchlist aller Benutzer ab.
        
        Returns:
            Liste aller einzigartigen Titel
        """
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT title FROM watchlist")
            return [row[0] for row in cursor.fetchall()]

    def get_users_for_title(self, title: str) -> List[str]:
        """
        Ruft alle User-IDs ab, die einen bestimmten Titel beobachten.
        
        Args:
            title: Der Titel nach dem gesucht wird
            
        Returns:
            Liste von User-IDs die diesen Titel beobachten
        """
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT user_id FROM watchlist WHERE title = ?", (title,))
            return [row[0] for row in cursor.fetchall()]

    def get_watchlist(self, user_id: str) -> List[Tuple[str, str]]:
        """
        Ruft die Watchlist für einen spezifischen Benutzer ab.
        
        Args:
            user_id: Die Discord User ID als String
            
        Returns:
            Liste von Tuples (title, added_at) für diesen Benutzer
        """
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT title, added_at FROM watchlist WHERE user_id = ? ORDER BY added_at DESC", (user_id,))
            return cursor.fetchall()

    def is_release_watched(self, title: str, release_id: str) -> bool:
        """Überprüft, ob eine bestimmte Release-ID für einen Titel bereits notiert wurde."""
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1 FROM watched_releases WHERE title = ? AND release_id = ?", (title, str(release_id)))
            return cursor.fetchone() is not None

    def add_watched_release(self, title: str, release_id: str):
        """Fügt eine Release-ID zur Liste der notierten Releases hinzu."""
        with sqlite3.connect(self.db_name) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT OR IGNORE INTO watched_releases (title, release_id) VALUES (?, ?)", (title, str(release_id)))
            conn.commit()

    # --- IRC-NACHRICHTENVERLAUF METHODEN ---
    def log_irc_message(self, raw_data: dict, nick: str = None, channel: str = None, 
                       message_text: str = None, parsed_successfully: bool = False, 
                       sent_to_discord: bool = False, error_message: str = None):
        """Speichert eine IRC-Nachricht im Verlauf. Gibt die message_id zurück."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO irc_messages 
                    (raw_data, nick, channel, message_text, parsed_successfully, sent_to_discord, error_message)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    json.dumps(raw_data),
                    nick,
                    channel,
                    message_text,
                    1 if parsed_successfully else 0,
                    1 if sent_to_discord else 0,
                    error_message
                ))
                message_id = cursor.lastrowid
                conn.commit()
                return message_id
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Speichern der IRC-Nachricht: {e}")
            return None

    def get_irc_messages(self, limit: int = 100, offset: int = 0, 
                        parsed_only: bool = None, sent_only: bool = None):
        """Ruft IRC-Nachrichten aus dem Verlauf ab."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                
                query = "SELECT * FROM irc_messages WHERE 1=1"
                params = []
                
                if parsed_only is not None:
                    query += " AND parsed_successfully = ?"
                    params.append(1 if parsed_only else 0)
                
                if sent_only is not None:
                    query += " AND sent_to_discord = ?"
                    params.append(1 if sent_only else 0)
                
                query += " ORDER BY received_at DESC LIMIT ? OFFSET ?"
                params.extend([limit, offset])
                
                cursor.execute(query, params)
                columns = [description[0] for description in cursor.description]
                results = []
                for row in cursor.fetchall():
                    row_dict = dict(zip(columns, row))
                    # Parse raw_data JSON
                    try:
                        row_dict['raw_data'] = json.loads(row_dict['raw_data'])
                    except (json.JSONDecodeError, TypeError):
                        pass  # Behalte raw_data als String wenn Parsing fehlschlägt
                    results.append(row_dict)
                return results
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der IRC-Nachrichten: {e}")
            return []

    def get_irc_message_stats(self):
        """Ruft Statistiken über IRC-Nachrichten ab."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                
                stats = {}
                cursor.execute("SELECT COUNT(*) FROM irc_messages")
                stats['total'] = cursor.fetchone()[0]
                
                cursor.execute("SELECT COUNT(*) FROM irc_messages WHERE parsed_successfully = 1")
                stats['parsed'] = cursor.fetchone()[0]
                
                cursor.execute("SELECT COUNT(*) FROM irc_messages WHERE sent_to_discord = 1")
                stats['sent'] = cursor.fetchone()[0]
                
                cursor.execute("SELECT COUNT(*) FROM irc_messages WHERE error_message IS NOT NULL")
                stats['errors'] = cursor.fetchone()[0]
                
                cursor.execute("""
                    SELECT COUNT(*) FROM irc_messages 
                    WHERE received_at > datetime('now', '-24 hours')
                """)
                stats['last_24h'] = cursor.fetchone()[0]
                
                return stats
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der Statistiken: {e}")
            return {}
    
    def get_command_config(self, command_name: str) -> Optional[Dict[str, Any]]:
        """
        Ruft die Konfiguration für einen Command ab.
        
        Args:
            command_name: Der Name des Commands
            
        Returns:
            Dictionary mit Command-Konfiguration, oder None wenn nicht gefunden
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM commands_config WHERE command_name = ?", (command_name,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der Command-Konfiguration '{command_name}': {e}")
            return None
    
    def get_all_commands(self) -> List[Dict[str, Any]]:
        """
        Ruft alle Command-Konfigurationen ab.
        
        Returns:
            Liste von Dictionaries mit Command-Konfigurationen
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM commands_config ORDER BY command_name")
                return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der Commands: {e}")
            return []
    
    def has_rss_entry(self, entry_id: str) -> bool:
        """
        Prüft ob ein RSS-Eintrag bereits gesendet wurde.
        
        Args:
            entry_id: Die eindeutige ID des RSS-Eintrags
            
        Returns:
            True wenn der Eintrag bereits existiert, False sonst
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1 FROM rss_entries WHERE entry_id = ?", (entry_id,))
                return cursor.fetchone() is not None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Prüfen des RSS-Eintrags: {e}")
            return False
    
    def add_rss_entry(self, entry_id: str, title: str, link: str = None, published_at: str = None) -> bool:
        """
        Speichert einen RSS-Eintrag als bereits gesendet.
        
        Args:
            entry_id: Die eindeutige ID des RSS-Eintrags
            title: Der Titel des Eintrags
            link: Der Link zum Eintrag (optional)
            published_at: Das Veröffentlichungsdatum (optional)
            
        Returns:
            True wenn erfolgreich, False bei Fehler
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO rss_entries (entry_id, title, link, published_at)
                    VALUES (?, ?, ?, ?)
                """, (entry_id, title, link, published_at))
                conn.commit()
                return True
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Speichern des RSS-Eintrags: {e}")
            return False
    
    def is_user_allowed_for_command(self, user_id: int, command_name: str) -> bool:
        """
        Prüft ob ein User einen Command verwenden darf.
        
        Args:
            user_id: Die Discord User ID
            command_name: Der Name des Commands
            
        Returns:
            True wenn der User den Command verwenden darf, False sonst.
            Gibt False zurück wenn:
            - Command nicht existiert oder nicht aktiviert ist
            - User-ID nicht in allowed_user_ids enthalten ist
            Gibt True zurück wenn:
            - allowed_user_ids ist None oder leer (alle dürfen)
            - User-ID ist in allowed_user_ids enthalten
        """
        config = self.get_command_config(command_name)
        if not config or not config.get('enabled'):
            return False
        
        allowed_user_ids = config.get('allowed_user_ids')
        if not allowed_user_ids or not allowed_user_ids.strip():
            return True  # Keine Einschränkung = alle dürfen
        
        # Parse kommagetrennte Liste
        allowed_ids = [uid.strip() for uid in allowed_user_ids.split(',') if uid.strip()]
        return str(user_id) in allowed_ids
