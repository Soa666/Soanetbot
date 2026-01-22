import os
import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import logging
import threading
import time
import functools
import json
import requests
from typing import Optional, List, Dict, Any, Callable
from utils.password import hash_password, verify_password

# --- Logging Setup ---
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)  # Stelle sicher, dass DEBUG-Logs auch ausgegeben werden

# Flask-Logs weniger ausführlich machen
flask_logger = logging.getLogger('werkzeug')
flask_logger.setLevel(logging.WARNING)

# --- Datenbank Konfigurationsmanager (Wiederverwendung aus dem Bot-Code) ---
class ConfigManager:
    """
    Verwaltet das Laden und Speichern von Konfigurationseinstellungen in einer SQLite-Datenbank.
    """
    def __init__(self, db_file='bot_config.db'):
        self.db_file = db_file
        self._ensure_db_exists()
        self.settings = {}

    def _ensure_db_exists(self):
        """Stellt sicher, dass die Datenbankdatei und die Tabellen existieren."""
        conn = None
        try:
            # Verwende absoluten Pfad
            db_path = os.path.abspath(self.db_file)
            logger.info(f"Erstelle/Prüfe Datenbank: {db_path}")
            
            # Stelle sicher, dass das Verzeichnis existiert
            db_dir = os.path.dirname(db_path)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
                logger.info(f"Verzeichnis erstellt: {db_dir}")
            
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS config (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT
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
            
            conn.commit()
        except sqlite3.Error as e:
            logger.critical(f"Fehler beim Überprüfen/Erstellen der Datenbanktabellen: {e}")
            raise
        finally:
            if conn:
                conn.close()

    def _load_config(self):
        """Lädt alle Einstellungen aus der Datenbank."""
        conn = None
        settings = {}
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT key, value FROM config")
            for row in cursor.fetchall():
                key, value = row
                settings[key] = value
            logger.info("Konfiguration erfolgreich aus der Datenbank geladen.")
        except sqlite3.Error as e:
            logger.critical(f"Fehler beim Laden der Konfiguration aus der Datenbank: {e}")
            return {}
        finally:
            if conn:
                conn.close()
        return settings

    def get_setting(self, key, default=None):
        """Ruft eine Einstellung ab (lädt bei Bedarf neu)."""
        self.settings = self._load_config()
        return self.settings.get(key, default)

    def set_setting(self, key, value):
        """Setzt eine Einstellung und speichert sie in der Datenbank."""
        conn = None
        try:
            # Verwende absoluten Pfad
            db_path = os.path.abspath(self.db_file)
            logger.debug(f"Speichere Setting '{key}' = '{value[:50] if value else '(leer)'}...' in DB: {db_path}")
            
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            
            # Prüfe ob Tabelle existiert
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='config'")
            if not cursor.fetchone():
                logger.error(f"Tabelle 'config' existiert nicht in {db_path}")
                return False
            
            cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, str(value)))
            conn.commit()
            
            # Verifiziere, dass es gespeichert wurde
            cursor.execute("SELECT value FROM config WHERE key = ?", (key,))
            result = cursor.fetchone()
            if result:
                logger.info(f"✅ Einstellung '{key}' wurde in der Datenbank aktualisiert (Pfad: {db_path}, Wert: '{result[0][:50] if result[0] else '(leer)'}...')")
                return True
            else:
                logger.error(f"❌ Einstellung '{key}' wurde nicht gefunden nach dem Speichern!")
                return False
        except sqlite3.Error as e:
            logger.error(f"❌ Fehler beim Speichern der Einstellung '{key}' in der Datenbank: {e}", exc_info=True)
            return False
        except Exception as e:
            logger.error(f"❌ Unerwarteter Fehler beim Speichern der Einstellung '{key}': {e}", exc_info=True)
            return False
        finally:
            if conn:
                conn.close()

    def get_all_settings(self):
        """Gibt alle geladenen Einstellungen zurück."""
        self.settings = self._load_config()
        return self.settings
    
    def get_user(self, username):
        """Ruft einen Benutzer aus der Datenbank ab."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT username, password_hash FROM users WHERE username = ?", (username,))
            user_data = cursor.fetchone()
            if user_data:
                return {"username": user_data[0], "password_hash": user_data[1]}
            return None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen des Benutzers '{username}': {e}")
            return None
        finally:
            if conn:
                conn.close()

    def update_user_password(self, username, new_password_hash):
        """Aktualisiert das Passwort eines Benutzers in der Datenbank."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("UPDATE users SET password_hash = ? WHERE username = ?", (new_password_hash, username))
            conn.commit()
            logger.info(f"Passwort für Benutzer '{username}' erfolgreich aktualisiert.")
            return True
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Aktualisieren des Passworts für Benutzer '{username}': {e}")
            return False
        finally:
            if conn:
                conn.close()

    # NEU: Methoden zum Laden und Speichern von Listen
    def load_list(self, key, default_list=None):
        """Lädt eine Liste aus der Datenbank und konvertiert sie von JSON."""
        if default_list is None:
            default_list = []
        try:
            json_string = self.get_setting(key)
            if json_string:
                return json.loads(json_string)
            return default_list
        except (json.JSONDecodeError, TypeError) as e:
            logger.error(f"Fehler beim Laden oder Parsen der Liste '{key}': {e}")
            return default_list

    def save_list(self, key, item_list):
        """Speichert eine Liste in der Datenbank als JSON-String."""
        try:
            json_string = json.dumps(item_list)
            return self.set_setting(key, json_string)
        except TypeError as e:
            logger.error(f"Fehler beim Speichern der Liste '{key}': {e}")
            return False

    # --- METHODEN FÜR IRC-NACHRICHTENVERLAUF ---
    def get_irc_messages(self, limit: int = 100, offset: int = 0, 
                        parsed_only: bool = None, sent_only: bool = None):
        """Ruft IRC-Nachrichten aus dem Verlauf ab."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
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
                except:
                    pass
                results.append(row_dict)
            return results
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der IRC-Nachrichten: {e}")
            return []
        finally:
            if conn:
                conn.close()

    def get_irc_message_stats(self):
        """Ruft Statistiken über IRC-Nachrichten ab."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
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
        finally:
            if conn:
                conn.close()

    # --- METHODEN FÜR COMMANDS-KONFIGURATION ---
    def get_all_commands(self):
        """Ruft alle Command-Konfigurationen ab."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM commands_config ORDER BY command_name")
            commands = []
            for row in cursor.fetchall():
                commands.append(dict(row))
            return commands
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen der Commands: {e}")
            return []
        finally:
            if conn:
                conn.close()

    def get_command(self, command_name):
        """Ruft eine spezifische Command-Konfiguration ab."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM commands_config WHERE command_name = ?", (command_name,))
            row = cursor.fetchone()
            return dict(row) if row else None
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Abrufen des Commands '{command_name}': {e}")
            return None
        finally:
            if conn:
                conn.close()

    def save_command(self, command_name, enabled, channel_id=None, webhook_url=None, 
                     irc_target=None, description=None, requires_param=0, allowed_user_ids=None):
        """Speichert oder aktualisiert eine Command-Konfiguration."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO commands_config 
                (command_name, enabled, channel_id, webhook_url, irc_target, description, requires_param, allowed_user_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (command_name, 1 if enabled else 0, channel_id, webhook_url, 
                  irc_target, description, 1 if requires_param else 0, allowed_user_ids))
            conn.commit()
            logger.info(f"Command '{command_name}' gespeichert.")
            return True
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Speichern des Commands '{command_name}': {e}")
            return False
        finally:
            if conn:
                conn.close()

    def initialize_default_commands(self):
        """Initialisiert Standard-Command-Konfigurationen, falls noch keine existieren."""
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM commands_config")
            if cursor.fetchone()[0] > 0:
                return  # Bereits initialisiert
            
            # Lade OWNER_DISCORD_IDS für Standard-Commands
            owner_ids = self.get_setting("OWNER_DISCORD_IDS", "276455527276478465,704704951330537532")
            
            default_commands = [
                ("ping", True, None, None, None, "Antwortet mit Pong!", 0, None),
                ("altesuche", True, None, None, None, "Sucht im IRC nach einem Film oder einer Serie", 1, owner_ids),
                ("dl", True, None, None, "#mg-chat", "Fragt IRC-Download-Statistiken ab", 0, None),
                ("pic", True, "1392614237142253598", "https://n8n.soa666.de/webhook/pic-prompt", None, "Sendet einen Bild-Prompt an n8n", 1, None),
                ("dupe", True, "1421145188750856333", "https://n8n.soa666.de/webhook/duplikate", None, "Prüft auf Duplikate", 1, None),
                ("s", True, "1386328194709196872", "https://n8n.soa666.de/webhook/plexsuche", None, "Plex-Suche", 1, None),
                ("ki", True, "1392614237142253598", "https://n8n.soa666.de/webhook/ki", None, "KI-Chat", 1, None),
                ("req", True, None, None, "#mg-lounge", "Stellt eine Anfrage im IRC", 1, owner_ids),
                ("watch", True, None, None, None, "Fügt einen Titel zur Watchlist hinzu", 1, None),
                ("unwatch", True, None, None, None, "Entfernt einen Titel von der Watchlist", 1, None),
                ("watchlist", True, None, None, None, "Zeigt die persönliche Watchlist an", 0, None),
            ]
            
            for cmd_name, enabled, channel_id, webhook_url, irc_target, desc, requires_param, allowed_users in default_commands:
                cursor.execute("""
                    INSERT OR IGNORE INTO commands_config 
                    (command_name, enabled, channel_id, webhook_url, irc_target, description, requires_param, allowed_user_ids)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (cmd_name, 1 if enabled else 0, channel_id, webhook_url, irc_target, desc, 1 if requires_param else 0, allowed_users))
            
            conn.commit()
            logger.info("Standard-Commands initialisiert.")
        except sqlite3.Error as e:
            logger.error(f"Fehler beim Initialisieren der Commands: {e}")
        finally:
            if conn:
                conn.close()

# Initialisiere den Konfigurationsmanager global für die Web UI
# Verwende absoluten Pfad zur Datenbank (gleicher Pfad wie Bot)
import os
# Verwende das Verzeichnis, in dem das Script liegt (normalerweise /home/soa/discordbot)
script_dir = os.path.dirname(os.path.abspath(__file__))
db_path = os.path.join(script_dir, 'bot_config.db')
logger.info(f"Web UI Script-Verzeichnis: {script_dir}")
logger.info(f"Web UI verwendet Datenbank: {db_path}")
logger.info(f"Datenbank existiert: {os.path.exists(db_path)}")

config_manager_web = ConfigManager(db_file=db_path)
config_manager_web.initialize_default_commands()  # Initialisiere Standard-Commands

app_web = Flask(__name__)
app_web.secret_key = os.urandom(24)

# --- Authentifizierungs-Dekorator ---
def login_required(f):
    """Dekorator, um Routen zu schützen, die eine Anmeldung erfordern."""
    @functools.wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            flash('Bitte melden Sie sich an, um auf diese Seite zuzugreifen.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# --- Web UI Routen ---

@app_web.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = config_manager_web.get_user(username)
        if user and verify_password(password, user['password_hash']):
            session['logged_in'] = True
            session['username'] = username
            flash('Erfolgreich angemeldet!', 'success')
            return redirect(url_for('config_page'))
        else:
            flash('Ungültiger Benutzername oder Passwort.', 'danger')
    return render_template('login.html')

@app_web.route('/logout')
def logout():
    session.pop('logged_in', None)
    session.pop('username', None)
    flash('Sie wurden abgemeldet.', 'info')
    return redirect(url_for('login'))

@app_web.route('/')
@login_required
def config_page():
    # Lade alle Einstellungen und Listen für die Anzeige
    settings = config_manager_web.get_all_settings()
    irc_channels = config_manager_web.load_list("IRC_SEARCH_CHANNELS", [])
    ignored_keywords = config_manager_web.load_list("IGNORED_KEYWORDS", [])
    
    # Debug: Logge RSS-Settings
    rss_settings = {k: v for k, v in settings.items() if 'RSS' in k}
    if rss_settings:
        logger.info(f"RSS-Settings geladen: {rss_settings}")
    else:
        logger.info("Keine RSS-Settings in der Datenbank gefunden")
    
    return render_template('config.html', 
                           settings=settings,
                           irc_channels=irc_channels,
                           ignored_keywords=ignored_keywords)

@app_web.route('/save_config', methods=['POST'])
@login_required
def save_config():
    logger.info("=" * 60)
    logger.info("🔵 save_config Route wurde aufgerufen")
    logger.info(f"Request Method: {request.method}")
    logger.info(f"Request Content-Type: {request.content_type}")
    logger.info(f"Alle Form-Daten: {dict(request.form)}")
    logger.info(f"Anzahl Form-Felder: {len(request.form)}")
    logger.info("=" * 60)
    
    if request.method == 'POST':
        
        saved_keys = []
        
        # Speichere alle einfachen Schlüssel-Wert-Einstellungen
        for key, value in request.form.items():
            logger.debug(f"Verarbeite Form-Feld: {key} = {value[:100] if value else '(leer)'}")
            if key in ["DISCORD_TOKEN", "DISCORD_CHANNEL_ID", "DISCORD_GUILD_ID", 
                       "DISCORD_ANNOUNCER_CHANNEL_ID", "OWNER_DISCORD_IDS", 
                       "IRC_WEBHOOK_PORT", "IRC_SERVER", "IRC_PORT", 
                       "IRC_NICK", "IRC_PASSWORD", "IRC_ENCODING", "WEB_UI_PORT",
                       "XREL_RSS_FEED_URL", "XREL_RSS_INTERVAL", 
                       "XREL_RSS_CHANNEL_ID"]:
                result = config_manager_web.set_setting(key, value)
                if result:
                    saved_keys.append(key)
                    logger.info(f"✅ Setting '{key}' gespeichert: '{value[:50] if value else '(leer)'}...'")
                else:
                    logger.error(f"❌ Fehler beim Speichern von '{key}'")
            else:
                logger.debug(f"⚠️  Feld '{key}' wird ignoriert (nicht in erlaubter Liste)")
        
        # Spezielle Behandlung für Checkboxen (werden nur gesendet, wenn angehakt)
        if "XREL_RSS_ENABLED" in request.form:
            result = config_manager_web.set_setting("XREL_RSS_ENABLED", "true")
            if result:
                saved_keys.append("XREL_RSS_ENABLED=true")
                logger.info("✅ XREL_RSS_ENABLED auf 'true' gesetzt")
            else:
                logger.error("❌ Fehler beim Speichern von XREL_RSS_ENABLED")
        else:
            result = config_manager_web.set_setting("XREL_RSS_ENABLED", "false")
            if result:
                saved_keys.append("XREL_RSS_ENABLED=false")
                logger.info("✅ XREL_RSS_ENABLED auf 'false' gesetzt")
            else:
                logger.error("❌ Fehler beim Speichern von XREL_RSS_ENABLED")
        
        logger.info(f"📝 Gespeicherte Settings: {', '.join(saved_keys)}")
        logger.info("=" * 60)
        
        if saved_keys:
            flash('Konfiguration erfolgreich gespeichert!', 'success')
        else:
            flash('Keine Settings zum Speichern gefunden. Bitte prüfe die Logs.', 'warning')
    return redirect(url_for('config_page'))

@app_web.route('/manage_lists', methods=['POST'])
@login_required
def manage_lists():
    if request.method == 'POST':
        action = request.form.get("action")
        list_type = request.form.get("list_type")
        item = request.form.get("item", "").strip()
        
        if not list_type or not item:
            flash("Fehler: Unvollständige Daten.", "danger")
            return redirect(url_for('config_page'))

        db_key = ""
        if list_type == "channels":
            db_key = "IRC_SEARCH_CHANNELS"
        elif list_type == "keywords":
            db_key = "IGNORED_KEYWORDS"
            item = item.lower() # Ignorierte Keywords immer kleinschreiben
        else:
            flash("Fehler: Ungültiger Listentyp.", "danger")
            return redirect(url_for('config_page'))

        current_list = config_manager_web.load_list(db_key, [])
        
        if action == "add":
            if item and item not in current_list:
                current_list.append(item)
                config_manager_web.save_list(db_key, current_list)
                flash(f"'{item}' wurde zur Liste hinzugefügt.", "success")
            else:
                flash("Fehler: Der Eintrag ist bereits vorhanden oder leer.", "danger")
        
        elif action == "remove":
            if item in current_list:
                current_list.remove(item)
                config_manager_web.save_list(db_key, current_list)
                flash(f"'{item}' wurde aus der Liste entfernt.", "success")
            else:
                flash("Fehler: Der Eintrag wurde nicht gefunden.", "danger")

    return redirect(url_for('config_page'))

@app_web.route('/api/rss-status', methods=['GET'])
@login_required
def rss_status_proxy():
    """Proxy für RSS-Status API (umgeht CORS-Probleme)."""
    import requests
    
    try:
        irc_webhook_port = config_manager_web.get_setting("IRC_WEBHOOK_PORT")
        if not irc_webhook_port:
            irc_webhook_port = "8666"  # Fallback
        
        bot_url = f"http://localhost:{irc_webhook_port}/api/rss-status"
        response = requests.get(bot_url, timeout=5)
        
        if response.status_code == 200:
            return jsonify(response.json()), 200
        else:
            return jsonify({"error": f"Bot-Server antwortete mit Status {response.status_code}"}), response.status_code
    except requests.exceptions.ConnectionError:
        return jsonify({"error": "Bot-Server nicht erreichbar. Bitte prüfe, ob der Bot läuft."}), 503
    except Exception as e:
        logger.error(f"Fehler beim Abrufen des RSS-Status: {e}")
        return jsonify({"error": str(e)}), 500

@app_web.route('/rss-entries', methods=['GET'])
@login_required
def rss_entries_page():
    """Zeigt die Liste der bereits gesendeten RSS-Einträge an."""
    import requests
    
    try:
        # Hole Einträge vom Bot-Server
        irc_webhook_port = config_manager_web.get_setting("IRC_WEBHOOK_PORT")
        if not irc_webhook_port:
            irc_webhook_port = "8666"  # Fallback
        bot_url = f"http://localhost:{irc_webhook_port}/api/rss-entries"
        
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)
        
        response = requests.get(bot_url, params={'limit': limit, 'offset': offset}, timeout=5)
        
        if response.status_code == 200:
            data = response.json()
            entries = data.get('entries', [])
            total = data.get('total', 0)
        else:
            entries = []
            total = 0
            flash('Fehler beim Laden der RSS-Einträge.', 'danger')
    except Exception as e:
        logger.error(f"Fehler beim Laden der RSS-Einträge: {e}")
        entries = []
        total = 0
        flash(f'Fehler beim Laden der RSS-Einträge: {str(e)}', 'danger')
    
    return render_template('rss_entries.html', entries=entries, total=total, limit=limit, offset=offset)

@app_web.route('/commands', methods=['GET'])
@login_required
def commands_page():
    """Zeigt die Commands-Verwaltungsseite an."""
    commands = config_manager_web.get_all_commands()
    return render_template('commands.html', commands=commands)

@app_web.route('/save_command', methods=['POST'])
@login_required
def save_command():
    """Speichert eine Command-Konfiguration."""
    command_name = request.form.get('command_name')
    enabled = request.form.get('enabled') == 'on'
    channel_id = request.form.get('channel_id', '').strip() or None
    webhook_url = request.form.get('webhook_url', '').strip() or None
    irc_target = request.form.get('irc_target', '').strip() or None
    description = request.form.get('description', '').strip() or None
    requires_param = request.form.get('requires_param') == 'on'
    allowed_user_ids = request.form.get('allowed_user_ids', '').strip() or None
    
    if not command_name:
        flash('Fehler: Command-Name fehlt.', 'danger')
        return redirect(url_for('commands_page'))
    
    if config_manager_web.save_command(command_name, enabled, channel_id, webhook_url, 
                                       irc_target, description, requires_param, allowed_user_ids):
        flash(f'Command "{command_name}" erfolgreich gespeichert!', 'success')
    else:
        flash(f'Fehler beim Speichern von "{command_name}".', 'danger')
    
    return redirect(url_for('commands_page'))

@app_web.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        old_password = request.form['old_password']
        new_password = request.form['new_password']
        confirm_password = request.form['confirm_password']

        username = session['username']
        user = config_manager_web.get_user(username)

        if not user or not verify_password(old_password, user['password_hash']):
            flash('Altes Passwort ist falsch.', 'danger')
        elif new_password != confirm_password:
            flash('Neues Passwort und Bestätigung stimmen nicht überein.', 'danger')
        else:
            new_password_hash = hash_password(new_password)
            if config_manager_web.update_user_password(username, new_password_hash):
                flash('Passwort erfolgreich geändert!', 'success')
                return redirect(url_for('config_page'))
            else:
                flash('Fehler beim Ändern des Passworts.', 'danger')
    return render_template('password_change.html')

@app_web.route('/trigger_rss_check', methods=['POST'])
@login_required
def trigger_rss_check():
    """Triggert einen manuellen RSS-Feed-Check."""
    import requests
    
    try:
        # Sende Request an den Bot-Server (läuft auf IRC_WEBHOOK_PORT)
        irc_webhook_port = config_manager_web.get_setting("IRC_WEBHOOK_PORT", "8666")
        bot_url = f"http://localhost:{irc_webhook_port}/trigger-rss-check"
        
        logger.info(f"Versuche RSS-Check zu triggern: {bot_url}")
        response = requests.post(bot_url, timeout=10)
        
        logger.info(f"RSS-Check Response: Status={response.status_code}, Text={response.text[:200]}")
        
        if response.status_code == 200:
            try:
                data = response.json()
                message = data.get('message', 'Erfolgreich')
                flash(f"✅ RSS-Feed-Check gestartet: {message}", 'success')
            except:
                flash(f"✅ RSS-Feed-Check gestartet (Status: {response.status_code})", 'success')
        else:
            error_text = response.text[:200] if response.text else "Unbekannter Fehler"
            flash(f"❌ Fehler beim Starten des RSS-Checks (Status {response.status_code}): {error_text}", 'danger')
            logger.error(f"RSS-Check Fehler: Status {response.status_code}, Response: {error_text}")
    except requests.exceptions.ConnectionError as e:
        error_msg = f"Konnte keine Verbindung zum Bot-Server herstellen (Port {irc_webhook_port}). Ist der Bot gestartet?"
        flash(f"❌ {error_msg}", 'danger')
        logger.error(f"RSS-Check Connection Error: {e}")
    except requests.exceptions.Timeout:
        flash("❌ Timeout beim Verbinden zum Bot-Server. Der Bot antwortet nicht.", 'danger')
        logger.error("RSS-Check Timeout")
    except Exception as e:
        logger.error(f"Fehler beim Triggern des RSS-Checks: {e}", exc_info=True)
        flash(f"❌ Fehler beim Starten des RSS-Checks: {str(e)}", 'danger')
    
    return redirect(url_for('config_page'))

@app_web.route('/restart_bot', methods=['POST'])
@login_required
def restart_bot():
    """
    Versucht, den Discord-Bot-Dienst neu zu starten.
    """
    try:
        def _restart_service():
            time.sleep(1)
            logger.info("Versuche, Discord-Bot-Dienst neu zu starten...")
            result = os.system("sudo systemctl restart soanetapp-discordbot.service")
            if result == 0:
                logger.info("Discord-Bot-Dienst erfolgreich neu gestartet.")
            else:
                logger.error(f"Fehler beim Neustart des Discord-Bot-Dienstes. Exit-Code: {result}")

        threading.Thread(target=_restart_service).start()
        flash('Neustart des Discord-Bots angefordert. Dies kann einen Moment dauern.', 'info')
    except Exception as e:
        flash(f'Fehler beim Anfordern des Bot-Neustarts: {e}', 'danger')
        logger.error(f"Fehler beim Anfordern des Bot-Neustarts: {e}")
    return redirect(url_for('config_page'))

def extract_episode_number(text: str) -> Optional[int]:
    """
    Extrahiert die Episodennummer aus einem Text (z.B. S01E09 -> 9).
    
    Args:
        text: Der Text aus dem die Episodennummer extrahiert werden soll
        
    Returns:
        Die Episodennummer als Integer, oder None wenn nicht gefunden
    """
    if not text:
        return None
    
    import re
    # Suche nach S##E## Pattern (z.B. S01E09, S1E9, S01E9)
    pattern = r'S\d+E(\d+)'
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        try:
            return int(match.group(1))
        except (ValueError, IndexError):
            return None
    return None

@app_web.route('/irc_log')
@login_required
def irc_log():
    """Zeigt den IRC-Nachrichtenverlauf an."""
    limit = request.args.get('limit', 50, type=int)
    offset = request.args.get('offset', 0, type=int)
    parsed_only = request.args.get('parsed_only', None, type=lambda x: x == 'true')
    sent_only = request.args.get('sent_only', None, type=lambda x: x == 'true')
    sort_by = request.args.get('sort_by', 'date', type=str)  # 'date' oder 'episode'
    
    messages = config_manager_web.get_irc_messages(
        limit=1000, offset=0,  # Lade mehr für Sortierung
        parsed_only=parsed_only, sent_only=sent_only
    )
    
    # Sortiere nach Episodennummer wenn gewünscht
    if sort_by == 'episode':
        # Extrahiere Episodennummern und sortiere
        for msg in messages:
            episode_num = extract_episode_number(msg.get('message_text', ''))
            msg['_episode_number'] = episode_num if episode_num is not None else 9999  # Keine Episode = ans Ende
        
        # Sortiere: Erst nach Episodennummer, dann nach Datum
        messages.sort(key=lambda x: (
            x.get('_episode_number', 9999),
            x.get('received_at', '')
        ))
    else:
        # Standard: Nach Datum sortiert (neueste zuerst)
        messages.sort(key=lambda x: x.get('received_at', ''), reverse=True)
    
    # Pagination nach Sortierung
    total = len(messages)
    messages = messages[offset:offset+limit]
    
    stats = config_manager_web.get_irc_message_stats()
    
    return render_template('irc_log.html', 
                         messages=messages,
                         stats=stats,
                         limit=limit,
                         offset=offset,
                         parsed_only=parsed_only,
                         sent_only=sent_only,
                         sort_by=sort_by,
                         total=total)

@app_web.route('/api/irc_messages')
@login_required
def api_irc_messages():
    """API-Endpunkt zum Abrufen der IRC-Nachrichten als JSON."""
    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)
    parsed_only = request.args.get('parsed_only', None, type=lambda x: x == 'true')
    sent_only = request.args.get('sent_only', None, type=lambda x: x == 'true')
    format_type = request.args.get('format', 'json')  # 'json' oder 'raw'
    
    messages = config_manager_web.get_irc_messages(
        limit=limit, offset=offset, 
        parsed_only=parsed_only, sent_only=sent_only
    )
    stats = config_manager_web.get_irc_message_stats()
    
    # Konvertiere für JSON-Response
    result = {
        'stats': stats,
        'messages': [],
        'pagination': {
            'limit': limit,
            'offset': offset,
            'total': stats.get('total', 0)
        }
    }
    
    for msg in messages:
        # Konvertiere received_at von UTC zu lokaler Zeit (Europa/Berlin = UTC+1)
        # SQLite CURRENT_TIMESTAMP speichert in UTC, daher +1 Stunde für lokale Zeit
        received_at = msg['received_at']
        if received_at:
            try:
                from datetime import datetime, timedelta
                if isinstance(received_at, str):
                    try:
                        # Parse als naive datetime (SQLite speichert in UTC)
                        dt = datetime.strptime(received_at, '%Y-%m-%d %H:%M:%S')
                        # Konvertiere zu lokaler Zeit (UTC+1 für Europa/Berlin)
                        local_dt = dt + timedelta(hours=1)
                        received_at = local_dt.strftime('%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        # Falls Format nicht passt, versuche ISO-Format
                        try:
                            dt = datetime.fromisoformat(received_at.replace('Z', '+00:00'))
                            local_dt = dt + timedelta(hours=1)
                            received_at = local_dt.strftime('%Y-%m-%d %H:%M:%S')
                        except Exception as parse_error:
                            logger.debug(f"Fehler beim Parsen der Zeit '{received_at}': {parse_error}")
                            pass
            except Exception as e:
                # Falls Konvertierung fehlschlägt, verwende Original
                logger.debug(f"Fehler bei Zeitkonvertierung: {e}")
                pass
        
        msg_dict = {
            'id': msg['id'],
            'received_at': received_at,
            'nick': msg['nick'],
            'channel': msg['channel'],
            'message_text': msg['message_text'],
            'parsed_successfully': bool(msg['parsed_successfully']),
            'sent_to_discord': bool(msg['sent_to_discord']),
            'error_message': msg['error_message']
        }
        
        if format_type == 'raw' and 'raw_data' in msg:
            msg_dict['raw_data'] = msg['raw_data']
        
        result['messages'].append(msg_dict)
    
    return jsonify(result)

@app_web.route('/api/irc_stats')
@login_required
def api_irc_stats():
    """API-Endpunkt zum Abrufen der Statistiken als JSON."""
    stats = config_manager_web.get_irc_message_stats()
    return jsonify(stats)

@app_web.route('/api/irc_message/<int:message_id>')
@login_required
def api_irc_message_detail(message_id):
    """API-Endpunkt zum Abrufen einer spezifischen Nachricht mit allen Details."""
    conn = None
    try:
        conn = sqlite3.connect(config_manager_web.db_file)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM irc_messages WHERE id = ?", (message_id,))
        columns = [description[0] for description in cursor.description]
        row = cursor.fetchone()
        
        if not row:
            return jsonify({'error': 'Message not found'}), 404
        
        msg_dict = dict(zip(columns, row))
        # Parse raw_data JSON
        try:
            msg_dict['raw_data'] = json.loads(msg_dict['raw_data'])
        except:
            pass
        
        # Konvertiere Integer zu Boolean
        msg_dict['parsed_successfully'] = bool(msg_dict['parsed_successfully'])
        msg_dict['sent_to_discord'] = bool(msg_dict['sent_to_discord'])
        
        return jsonify(msg_dict)
    except sqlite3.Error as e:
        return jsonify({'error': str(e)}), 500
    finally:
        if conn:
            conn.close()


# --- Hauptausführung der Web UI ---
if __name__ == '__main__':
    WEB_UI_PORT = 5001
    
    logger.info(f"Starte Web UI Server auf http://0.0.0.0:{WEB_UI_PORT}")
    app_web.run(host='0.0.0.0', port=WEB_UI_PORT, debug=False)
