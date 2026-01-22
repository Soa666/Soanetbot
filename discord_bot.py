import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv
import os
import asyncio
from flask import Flask, request, jsonify, render_template_string
import logging
import re
import threading
import json
import irc.bot
import irc.client
import sqlite3
import aiohttp
import hashlib
import requests
import urllib.parse
import time
from discord import Embed
from collections import defaultdict
import datetime
from typing import Optional, List, Dict, Any, Tuple
import feedparser

# Import ConfigManager aus utils
from utils.config_manager import ConfigManager

# --- Logging Setup ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Flask-Logs weniger ausführlich machen
flask_logger = logging.getLogger('werkzeug')
flask_logger.setLevel(logging.WARNING)

# --- Umgebungsvariablen laden ---
load_dotenv()
XREL_CLIENT_ID = os.getenv("XREL_CLIENT_ID")
XREL_CLIENT_SECRET = os.getenv("XREL_CLIENT_SECRET")
# Lese den DISCORD_BOT_TOKEN nur aus der .env für den ersten Start
DISCORD_TOKEN_FROM_ENV = os.getenv("DISCORD_BOT_TOKEN")

if not XREL_CLIENT_ID or not XREL_CLIENT_SECRET:
    logger.critical("XREL_CLIENT_ID und/oder XREL_CLIENT_SECRET nicht in .env Datei gefunden!")

# Globale Listen, die aus der Datenbank geladen werden
IRC_SEARCH_CHANNELS = []
IGNORED_KEYWORDS = []

# Globale Instanzen
irc_client_instance = None
config_manager_instance = None
_token_cache = {"access_token": None, "expires_at": 0}

# Buffer für mehrzeilige Nachrichten (z.B. !dl Antworten)
# Wird verwendet, um aufeinanderfolgende Nachrichten vom selben Bot zusammenzufassen
_message_buffer = {}  # {channel_id: {"messages": [], "last_update": timestamp, "nick": str, "task": asyncio.Task}}

# ConfigManager wird aus utils.config_manager importiert (siehe oben)
# Hinweis: Die Klasse wurde nach utils/config_manager.py ausgelagert

# --- Discord Bot Setup ---
intents = discord.Intents.default()
intents.message_content = True
intents.messages = True
intents.guild_messages = True

#bot = commands.Bot(command_prefix="!", intents=intents)
bot = commands.Bot(command_prefix='!', intents=intents, case_insensitive=True)




# --- IRC-Client Klasse für den Discord-Bot ---
class DiscordIRCClient(irc.bot.SingleServerIRCBot):
    def __init__(self, server, port, nickname, password, discord_bot_ref, encoding):
        server_list = [(server, port, password)]
        
        irc.bot.SingleServerIRCBot.__init__(self, server_list, nickname, nickname)
        
        self.connection.buffer_class.encoding = encoding
        self.connection.buffer_class.errors = 'replace'
        
        logger.info(f"IRC-Verbindungs-Buffer mit Encoding '{encoding}' und Fehlerbehandlung 'replace' konfiguriert.")

        self.discord_bot = discord_bot_ref
        self.irc_password = password  # Speichere Passwort für spätere Identifikation
        self.is_identified = False  # Status der Identifikation
        self.connection.add_global_handler("all_events", self._handle_all_irc_events)
        self.connected_event = asyncio.Event()

    def on_welcome(self, c, e):
        logger.info(f"IRC-Client erfolgreich mit {c.server} verbunden als {c.nick}")
        self.connected_event.set()
        
        # Automatische Identifikation bei NickServ (falls Passwort vorhanden)
        # Das Passwort wird normalerweise beim Verbinden verwendet, aber manche Server
        # benötigen eine explizite Identifikation
        if hasattr(self, 'irc_password') and self.irc_password:
            try:
                # Warte kurz, damit die Verbindung vollständig hergestellt ist
                import time
                time.sleep(1)
                # Versuche Identifikation bei NickServ
                c.privmsg("NickServ", f"IDENTIFY {self.irc_password}")
                logger.info("Identifikation bei NickServ angefordert.")
                # Setze Status auf None (wird durch NickServ-Antwort aktualisiert)
                self.is_identified = None
            except Exception as ident_error:
                logger.warning(f"Fehler bei NickServ-Identifikation: {ident_error}")
                self.is_identified = False

    def on_disconnect(self, c, e):
        logger.warning(f"IRC-Client wurde getrennt: {e.arguments[0]}")
        self.connected_event.clear()
        self.is_identified = False  # Reset Identifikationsstatus
        logger.info("Versuche, IRC-Client in 10 Sekunden erneut zu verbinden...")
        self.discord_bot.loop.call_later(10, lambda: self.reactor.reconnect_or_exit())

    def on_error(self, c, e):
        logger.error(f"IRC-Client-Fehler: {e.command} - {e.arguments}")

    def on_privmsg(self, c, e):
        # Prüfe auf NickServ-Nachrichten zur Identifikationsbestätigung
        source = e.source.nick if e.source else ""
        message = e.arguments[0] if e.arguments else ""
        
        if source.lower() == "nickserv":
            message_lower = message.lower()
            # Prüfe auf erfolgreiche Identifikation (verschiedene Formate)
            if ("you are now identified" in message_lower or 
                "password accepted" in message_lower or 
                "you are already identified" in message_lower or
                "already identified" in message_lower or
                ("identified" in message_lower and ("for" in message_lower or "as" in message_lower))):
                self.is_identified = True
                logger.info(f"✅ Erfolgreich bei NickServ identifiziert. Antwort: {message}")
            elif "invalid password" in message_lower or "authentication failed" in message_lower or "password incorrect" in message_lower:
                self.is_identified = False
                logger.warning("❌ NickServ-Identifikation fehlgeschlagen: Ungültiges Passwort.")
            elif "isn't registered" in message_lower or "is not registered" in message_lower or "you are not registered" in message_lower:
                self.is_identified = False
                logger.warning(f"❌ NickServ-Identifikation fehlgeschlagen: Nick '{c.nick}' ist nicht bei NickServ registriert.")
                logger.warning(f"   NickServ-Antwort: {message}")
            else:
                # Unbekannte NickServ-Nachricht - logge für Debugging
                logger.debug(f"NickServ-Nachricht (nicht kategorisiert): {message}")

    def _handle_all_irc_events(self, c, e):
        pass
        
    async def send_irc_command(self, command):
        match = re.match(r'/(msg|privmsg)\s+([^ ]+)\s+(.*)', command, re.IGNORECASE)
        if match:
            target = match.group(2)
            message = match.group(3)
            if self.connection.is_connected():
                try:
                    self.connection.privmsg(target, message)
                    logger.info(f"Befehl '{command}' via IRC an '{target}' gesendet.")
                    return True
                except Exception as e:
                    logger.error(f"Fehler beim Senden von IRC privmsg '{command}': {e}")
                    return False
            else:
                logger.warning("IRC-Client ist nicht verbunden, kann Befehl nicht senden.")
                return False
        else:
            logger.warning(f"Konnte IRC-Befehl nicht parsen: '{command}'")
            return False

# --- Hilfsfunktionen für IRC-Nachrichtenverarbeitung ---
def clean_znc_message_text(text):
    """Entfernt ZNC-spezifische Nummern, IRC-Farb- und Formatierungscodes."""
    text = re.sub(r'\x03(?:\d{1,2}(?:,\d{1,2})?)?|[\x02\x1D\x1F\x16\x0F]', '', text)
    text = re.sub(r'^\s*(\*\w+\*\s*)?\s*\d+\)\s*\d+x\s*\|\s*', '', text)
    text = re.sub(r'\s*\|\s*Used:.*$', '', text)
    return text.strip()

def strip_irc_colors(text):
    """Entfernt die originalen IRC-Farbcodes und Formatierungen (\x03, \x02 etc.)."""
    text = re.sub(r'\x03(?:\d{1,2}(?:,\d{1,2})?)?|[\x02\x1D\x1F\x16\x0F]', '', text)
    return text.strip()

def extract_next_request_time(text):
    """Extrahiert die Zeitangabe für den nächsten Request."""
    reqs_line_match = re.search(r'\[REQS\].*', text, re.IGNORECASE)
    if reqs_line_match:
        reqs_line = reqs_line_match.group(0)
        match_next_possible = re.search(r'NEXT REQUEST POSSIBLE IN:\s*(.*?)$', reqs_line, re.IGNORECASE)
        if match_next_possible:
            return f"Anfrage möglich in: {match_next_possible.group(1).strip()}"
        match_activity_reqs = re.search(r'ACTIVITY:\s*([\d\w\s]+?)\s*ago', reqs_line, re.IGNORECASE)
        if match_activity_reqs:
            return "Request möglich"
    return None


# --- neuer Soa Filter ----
def should_ignore_message(filename, cleaned_text, ignored_keywords):
    if not filename:
        filename = ''
    if not cleaned_text:
        cleaned_text = ''
    if not ignored_keywords:
        return False  # Keine Liste = nichts filtern
    
    filename_lower = filename.lower()
    cleaned_text_lower = cleaned_text.lower()
    for keyword in ignored_keywords:
        if keyword and (keyword in filename_lower or keyword in cleaned_text_lower):
            return True
    return False

def is_system_or_log_message(text):
    """
    Prüft ob eine Nachricht eine System-Nachricht oder Log-Nachricht ist,
    die nicht in Discord gepostet werden sollte.
    """
    if not text:
        return False
    
    text_lower = text.lower()
    
    # System-Nachrichten Muster
    system_patterns = [
        r'exec:\s*end\s+of\s+command',  # "exec: end of command"
        r'\?\s*exec:',  # "? exec:"
        r'x\d+:\d+:\d+',  # Zeitstempel wie "x14:53:05"
        r'\d+:\d+:\d+\s+\+',  # Zeitstempel mit "+" wie "08:54:21 +"
        r'\|\s*x\d+:\d+:\d+',  # Pipe mit Zeitstempel "│ x14:53:05"
        r'^\s*\+\w+\s*│',  # "+fhu │" Muster
        r'^\s*\d+:\d+:\d+',  # Beginnt mit Zeitstempel
    ]
    
    for pattern in system_patterns:
        if re.search(pattern, text_lower):
            return True
    
    return False

def contains_soa_but_not_relevant(text):
    """
    Prüft ob "Soa" in der Nachricht enthalten ist, aber nicht relevant ist.
    Filtert z.B. "Soaring" (Soa ist Teil eines Wortes) oder System-Nachrichten.
    """
    if not text:
        return False
    
    text_lower = text.lower()
    
    # Wenn "soa" nicht als eigenständiges Wort vorkommt, ist es wahrscheinlich nicht relevant
    # (z.B. "Soaring", "Soapbox", etc.)
    soa_word_pattern = r'\bsoa\b'
    if not re.search(soa_word_pattern, text_lower):
        # "Soa" kommt nur als Teil eines Wortes vor - wahrscheinlich nicht relevant
        return True
    
    # Prüfe ob es eine System-Nachricht ist
    if is_system_or_log_message(text):
        return True
    
    return False


def should_buffer_message(irc_nick, cleaned_text, irc_channel):
    """
    Prüft ob eine Nachricht gebuffert werden sollte (z.B. !dl Antworten).
    Gibt True zurück, wenn die Nachricht Teil einer mehrzeiligen Antwort ist.
    """
    # Erkenne !dl Antworten - verschiedene Muster je nach Bot
    dl_patterns = [
        # Databeast/BotReign XDCC Listen
        r'^\s*\d+\)',  # Beginnt mit Zahl und Klammer: "001)"
        r'^\s*\d+\s*\|',  # Beginnt mit Zahl und Pipe: "001 |"
        r'Used:\s*[\d.]+',  # Enthält "Used:"
        r'Queue:\s*\d+',  # Enthält "Queue:"
        r'avg:\s*[\d.]+',  # Enthält "avg:"
        # BotReign !dl Statistiken
        r'^\[.*?USER.*?\]',  # Beginnt mit [USER]
        r'^\[.*?TRAFFIC.*?\]',  # Beginnt mit [TRAFFIC]
        r'^\[.*?SPEED.*?\]',  # Beginnt mit [SPEED]
        r'^\[.*?REQS.*?\]',  # Beginnt mit [REQS]
        r'^\[.*?#MG-',  # Beginnt mit [#MG-CHAT] oder [#MG-LOUNGE]
        r'\bMONTH\b.*?GiB',  # Enthält "MONTH" und "GiB"
        r'\bWEEK\b.*?GiB',  # Enthält "WEEK" und "GiB"
        r'\bTODAY\b.*?B',  # Enthält "TODAY" und "B"
        r'\bRANK\b.*?sOa',  # Enthält "RANK" und "sOa"
        r'\bCOMPLETEs\b',  # Enthält "COMPLETEs"
        r'\bTRAFFIC\b.*?TiB',  # Enthält "TRAFFIC" und "TiB"
    ]
    
    for pattern in dl_patterns:
        if re.search(pattern, cleaned_text, re.IGNORECASE):
            return True
    
    return False

def is_last_dl_line(cleaned_text):
    """
    Prüft ob dies wahrscheinlich die letzte Zeile einer !dl Antwort ist.
    """
    # Letzte Zeile ist meist die Channel-Statistik (#MG-LOUNGE)
    last_line_patterns = [
        r'\[#MG-LOUNGE\]',  # Letzte Zeile ist meist #MG-LOUNGE
        r'Activity:\s*\d+wk\s*\d+days',  # Lange Aktivität = wahrscheinlich letzte Zeile
    ]
    
    for pattern in last_line_patterns:
        if re.search(pattern, cleaned_text, re.IGNORECASE):
            return True
    
    return False

def is_zero_search_results(text: str) -> bool:
    """
    Prüft ob eine Nachricht eine "0 Treffer" Meldung von einer Suche ist.
    
    Args:
        text: Der zu prüfende Text
        
    Returns:
        True wenn es eine "0 Treffer" Meldung ist, sonst False
    """
    if not text:
        return False
    
    # Entferne IRC-Formatierungscodes für bessere Erkennung
    clean_text = re.sub(r'\x03\d{0,2}(?:,\d{0,2})?|[\x02\x1D\x1F\x16\x0F]', '', text)
    clean_text = clean_text.strip()
    
    # Pattern 1: MOVIEGODS - "#MOVIEGODS - Found 0 ONLINE Packs (0 Bots) = Total GETS: 0."
    # Pattern erkennt: "Found 0" mit "Total GETS: 0" oder "0 Bots"
    moviegods_pattern = re.compile(
        r'(?:#MOVIEGODS|MOVIEGODS).*?Found\s+0\s+(?:ONLINE\s+)?Packs.*?(?:\(0\s+Bots\)|Total\s+GETS:\s*0)',
        re.IGNORECASE
    )
    if moviegods_pattern.search(clean_text):
        return True
    
    # Pattern 1b: MOVIEGODS - Einfacher: "Found 0" mit "Total GETS: 0" oder "0 Bots"
    moviegods_simple = re.compile(
        r'Found\s+0\s+(?:ONLINE\s+)?Packs.*?(?:\(0\s+Bots\)|Total\s+GETS:\s*0)',
        re.IGNORECASE
    )
    if moviegods_simple.search(clean_text):
        return True
    
    # Pattern 2: Beast - "SEARCH RESULTS LIMITED TO 250 PACKS" allein ist nicht genug
    # Aber wenn es "Found 0" oder "0 results" oder ähnliches enthält
    beast_zero_pattern = re.compile(
        r'(?:Found\s+0|0\s+results?|no\s+results?|keine\s+treffer)',
        re.IGNORECASE
    )
    if beast_zero_pattern.search(clean_text):
        return True
    
    # Pattern 3: Allgemeine "0 Treffer" Muster
    # "0 packs found", "0 results", "no matches", etc.
    general_zero_pattern = re.compile(
        r'\b(?:0|zero|no|keine)\s+(?:packs?|results?|matches?|treffer|gefunden)\b',
        re.IGNORECASE
    )
    if general_zero_pattern.search(clean_text):
        return True
    
    return False

def parse_dl_line(line):
    """Parst eine !dl Antwort-Zeile und extrahiert strukturierte Informationen."""
    line_clean = clean_znc_message_text(line)
    
    # Entferne IRC-Formatierungscodes
    line_clean = re.sub(r'\x03\d{0,2}(?:,\d{0,2})?|[\x02\x1D\x1F\x16\x0F]', '', line_clean)
    
    # Erkenne verschiedene Muster
    if '[USER]' in line_clean or 'RANK:' in line_clean:
        # USER/RANK Zeile
        rank_match = re.search(r'RANK:\s*(.+?)(?:\s*--->|$)', line_clean)
        next_rank_match = re.search(r'next RANK:\s*(.+?)(?:\s*\(|$)', line_clean)
        credits_match = re.search(r'CREDITS:\s*([\d.]+[KMGT]?i?B)', line_clean, re.IGNORECASE)
        
        title = "👤 Benutzer-Statistiken"
        value = ""
        if rank_match:
            value += f"**Rang:** {rank_match.group(1).strip()}\n"
        if next_rank_match:
            value += f"**Nächster Rang:** {next_rank_match.group(1).strip()}\n"
        if credits_match:
            value += f"**Credits:** `{credits_match.group(1)}`"
        return title, value.strip() if value else line_clean
    
    elif '[TRAFFIC]' in line_clean:
        # TRAFFIC Zeile
        completes_match = re.search(r'COMPLETEs:\s*(\d+x)', line_clean, re.IGNORECASE)
        attempts_match = re.search(r'ATTEMPTs:\s*(\d+x)', line_clean, re.IGNORECASE)
        traffic_match = re.search(r'TRAFFIC:\s*([\d.]+[KMGT]?i?B)', line_clean, re.IGNORECASE)
        
        title = "📊 Traffic-Statistiken"
        value = ""
        if completes_match:
            value += f"**Completes:** {completes_match.group(1)}\n"
        if attempts_match:
            value += f"**Attempts:** {attempts_match.group(1)}\n"
        if traffic_match:
            value += f"**Traffic:** `{traffic_match.group(1)}`"
        return title, value.strip() if value else line_clean
    
    elif 'MONTH:' in line_clean or 'WEEK:' in line_clean or 'TODAY:' in line_clean:
        # Zeit-Statistiken
        month_match = re.search(r'MONTH:\s*([\d.]+[KMGT]?i?B),\s*(\d+x)', line_clean, re.IGNORECASE)
        week_match = re.search(r'WEEK:\s*([\d.]+[KMGT]?i?B),\s*(\d+x)', line_clean, re.IGNORECASE)
        today_match = re.search(r'TODAY:\s*([\d.]+[KMGT]?i?B),\s*(\d+x)', line_clean, re.IGNORECASE)
        
        title = "📅 Zeit-Statistiken"
        value = ""
        if month_match:
            value += f"**Monat:** `{month_match.group(1)}` ({month_match.group(2)})\n"
        if week_match:
            value += f"**Woche:** `{week_match.group(1)}` ({week_match.group(2)})\n"
        if today_match:
            value += f"**Heute:** `{today_match.group(1)}` ({today_match.group(2)})"
        return title, value.strip() if value else line_clean
    
    elif '[SPEED]' in line_clean:
        # SPEED Zeile
        last_match = re.search(r'LAST:\s*([\d.]+[KMGT]?i?B/s)', line_clean, re.IGNORECASE)
        slowest_match = re.search(r'SLOWEST:\s*([\d.]+[KMGT]?i?B/s)', line_clean, re.IGNORECASE)
        fastest_match = re.search(r'FASTEST:\s*([\d.]+[KMGT]?i?B/s)', line_clean, re.IGNORECASE)
        activity_match = re.search(r'ACTIVITY:\s*(.+?)(?:\s*-|$)', line_clean, re.IGNORECASE)
        
        title = "⚡ Geschwindigkeits-Statistiken"
        value = ""
        if last_match:
            value += f"**Letzte:** `{last_match.group(1)}`\n"
        if slowest_match:
            value += f"**Langsamste:** `{slowest_match.group(1)}`\n"
        if fastest_match:
            value += f"**Schnellste:** `{fastest_match.group(1)}`\n"
        if activity_match:
            value += f"**Aktivität:** {activity_match.group(1).strip()}"
        return title, value.strip() if value else line_clean
    
    elif '[REQS]' in line_clean:
        # REQS Zeile
        gb_match = re.search(r'GB:\s*([\d.]+[KMGT]?i?B)', line_clean, re.IGNORECASE)
        filled_match = re.search(r'FILLED:\s*(\d+x)', line_clean, re.IGNORECASE)
        closed_match = re.search(r'CLOSED:\s*(\d+x)', line_clean, re.IGNORECASE)
        activity_match = re.search(r'ACTIVITY:\s*(.+?)$', line_clean, re.IGNORECASE)
        
        title = "📋 Request-Statistiken"
        value = ""
        if gb_match:
            value += f"**GB:** `{gb_match.group(1)}`\n"
        if filled_match:
            value += f"**Erfüllt:** {filled_match.group(1)}\n"
        if closed_match:
            value += f"**Geschlossen:** {closed_match.group(1)}\n"
        if activity_match:
            value += f"**Aktivität:** {activity_match.group(1).strip()}"
        return title, value.strip() if value else line_clean
    
    elif '[#MG-' in line_clean:
        # Channel-Statistiken
        channel_match = re.search(r'\[#([^\]]+)\]', line_clean)
        words_match = re.search(r'WORDS:\s*(\d+)', line_clean, re.IGNORECASE)
        lines_match = re.search(r'LINES:\s*(\d+)', line_clean, re.IGNORECASE)
        activity_match = re.search(r'Activity:\s*(.+?)$', line_clean, re.IGNORECASE)
        
        channel_name = channel_match.group(1) if channel_match else "Unbekannt"
        title = f"💬 #{channel_name}"
        value = ""
        if words_match:
            value += f"**Wörter:** {words_match.group(1)}\n"
        if lines_match:
            value += f"**Zeilen:** {lines_match.group(1)}\n"
        if activity_match:
            value += f"**Aktivität:** {activity_match.group(1).strip()}"
        return title, value.strip() if value else line_clean
    
    # Fallback: Zeile als-is
    return None, line_clean

async def flush_message_buffer(buffer_key, channel, irc_nick, irc_channel):
    """Sendet gebufferte Nachrichten an Discord in schönem Format."""
    if buffer_key not in _message_buffer:
        return
    
    buffer_data = _message_buffer[buffer_key]
    if not buffer_data["messages"]:
        del _message_buffer[buffer_key]
        return
    
    messages = buffer_data["messages"]
    del _message_buffer[buffer_key]
    
    logger.info(f"Sende {len(messages)} gebufferte Nachrichten kombiniert")
    
    # Erstelle schönes Embed mit strukturierten Fields
    embed = discord.Embed(
        title="📊 Download-Statistiken",
        color=discord.Color.green()
    )
    
    # Parse jede Zeile und füge als Field hinzu
    for line in messages:
        title, value = parse_dl_line(line)
        if title and value:
            # Discord Field Limit: 1024 Zeichen pro Field Value
            if len(value) > 1024:
                value = value[:1021] + "..."
            embed.add_field(name=title, value=value, inline=False)
        elif value:
            # Fallback: Zeile als Description oder zusätzliches Field
            if not embed.description:
                embed.description = value[:4096]  # Discord Embed Description Limit
            else:
                # Wenn Description voll, als Field hinzufügen
                embed.add_field(name="ℹ️ Info", value=value[:1024], inline=False)
    
    # Füge Footer hinzu
    if irc_channel:
        channel_display = irc_channel
        if irc_channel.lower() == "#beast-xdcc":
            channel_display = "🐲 #beast-xdcc (Databeast)"
        elif irc_channel.lower() == "#moviegodz":
            channel_display = "🎬 #moviegodz (BotReign)"
        elif irc_channel == "BotReign":
            channel_display = "🎬 BotReign"
        embed.set_footer(text=f"Channel: {channel_display} | Nick: {irc_nick}")
    else:
        embed.set_footer(text=f"Nick: {irc_nick}")
    
    # Discord Embed Limit: 25 Fields, 6000 Zeichen total
    # Falls zu viele Fields, teile in mehrere Embeds
    if len(embed.fields) > 25:
        # Teile in mehrere Embeds
        chunks = [embed.fields[i:i+25] for i in range(0, len(embed.fields), 25)]
        for i, chunk in enumerate(chunks):
            new_embed = discord.Embed(
                title=f"📊 Download-Statistiken (Teil {i+1}/{len(chunks)})",
                color=discord.Color.green()
            )
            for field in chunk:
                new_embed.add_field(name=field.name, value=field.value, inline=False)
            new_embed.set_footer(text=embed.footer.text)
            await channel.send(embed=new_embed)
    else:
        await channel.send(embed=embed)

async def send_message_to_discord(
    irc_nick: str, 
    final_text: str, 
    irc_channel: Optional[str], 
    message_id: Optional[int] = None
) -> bool:
    """
    Asynchrone Funktion zum Senden der Nachricht an Discord.
    
    Args:
        irc_nick: Der IRC-Nickname des Absenders
        final_text: Der bereinigte Nachrichtentext
        irc_channel: Der IRC-Channel (optional)
        message_id: ID der Nachricht in der DB (optional)
    
    Returns:
        True wenn erfolgreich, False bei Fehler
    """
    success = False
    error_msg = None
    try:
        DISCORD_GUILD_ID = config_manager_instance.load_config("DISCORD_GUILD_ID")
        DISCORD_CHANNEL_ID = config_manager_instance.load_config("DISCORD_CHANNEL_ID")
        
        guild = bot.get_guild(int(DISCORD_GUILD_ID))
        if not guild:
            logger.error(f"Discord Server (Guild) mit ID {DISCORD_GUILD_ID} nicht gefunden.")
            return False
            
        channel = guild.get_channel(int(DISCORD_CHANNEL_ID))
        if not channel:
            logger.error(f"Discord-Kanal mit ID {DISCORD_CHANNEL_ID} nicht gefunden.")
            return False
            
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            logger.error(f"Kanal {channel.name} (ID: {DISCORD_CHANNEL_ID}) ist kein Textkanal oder Thread.")
            return False

        # 🔥 FIX 1: XDCC PATTERN ZUERST DEFINIEREN
        xdcc_command_pattern = re.compile(
            r'(/msg\s+([\[\]\w\-\|\.{}@#]+)\s+XDCC\s+(?:SEND|GET)\s*#?(\d+))', 
            re.IGNORECASE
        )
        
        pre_cleaned_text = final_text
        if irc_nick.startswith('*') and irc_nick.endswith('*'):
            pre_cleaned_text = re.sub(r'^\s*(\*\w+\*\s*)?\s*\d+\)\s*\d+x\s*\|\s*', '', final_text)
        
        cleaned_text = clean_znc_message_text(pre_cleaned_text)
        logger.info(f"Text nach Reinigung: '{cleaned_text}'")

        # 🔥 FILTER 1: System/Log-Nachrichten filtern (vor allem anderen Checks)
        if is_system_or_log_message(cleaned_text):
            logger.info(f"Nachricht ignoriert (System/Log-Nachricht): '{cleaned_text[:50]}...'")
            return False
        
        # Prüfe ob XDCC-Befehl vorhanden ist
        has_xdcc = bool(xdcc_command_pattern.search(cleaned_text))
        
        # Prüfe ob "Soa" als eigenständiges Wort enthalten ist
        soa_word_pattern = r'\bsoa\b'
        contains_soa = bool(re.search(soa_word_pattern, cleaned_text, re.IGNORECASE))
        
        # 🔥 FILTER 2: Keyword-Filter (Soapbox, etc.) - gilt für alle Nachrichten
        # WICHTIG: Auch XDCC-Befehle mit ignorierten Keywords werden gefiltert
        if should_ignore_message("Unbekannter Dateiname", cleaned_text, IGNORED_KEYWORDS):
            logger.info(f"Nachricht ignoriert (Keyword-Filter): '{cleaned_text[:50]}...'")
            return False
        
        # 🔥 FILTER 3: Prüfe ob es eine !dl Antwort oder ähnliche mehrzeilige Antwort ist
        # Diese sollten IMMER gebuffert/gesendet werden, auch ohne "Soa"
        is_dl_response = should_buffer_message(irc_nick, cleaned_text, irc_channel)
        
        # 🔥 FILTER 3.5: Prüfe ob es eine "0 Treffer" Meldung ist (Suchresultat ohne Ergebnisse)
        is_zero_results = is_zero_search_results(cleaned_text)
        
        # 🔥 FILTER 4: Wenn XDCC-Befehl vorhanden → IMMER durchlassen (außer Keyword-Filter)
        if has_xdcc:
            # XDCC-Befehle werden immer gepostet (wenn nicht durch Keyword-Filter blockiert)
            pass  # Weiter mit Verarbeitung
        elif is_dl_response:
            # !dl Antworten werden immer gepostet (werden gebuffert)
            pass  # Weiter mit Verarbeitung (wird später gebuffert)
        elif is_zero_results:
            # "0 Treffer" Meldungen werden immer gepostet
            pass  # Weiter mit Verarbeitung
        else:
            # 🔥 FILTER 5: Wenn kein XDCC-Befehl und keine !dl Antwort
            # Wenn "Soa" nicht als eigenständiges Wort vorkommt, ist es wahrscheinlich nicht relevant
            # (z.B. "Soaring", "Soapbox", etc.) - diese sollten gefiltert werden
            if not contains_soa:
                logger.info(f"Nachricht ignoriert (kein 'Soa' als Wort und kein XDCC): '{cleaned_text[:50]}...'")
                return False
            
            # Wenn "Soa" vorhanden ist, aber in System-Nachrichten, filtern
            if contains_soa_but_not_relevant(cleaned_text):
                logger.info(f"Nachricht ignoriert (Soa nicht relevant): '{cleaned_text[:50]}...'")
                return False

        filename = "Unbekannter Dateiname"
        file_size = "Unbekannte Größe"
        
        xdcc_command_match = xdcc_command_pattern.search(cleaned_text)
        view = discord.ui.View()
        
        # XDCC command erkennen
        xdcc_command_match = xdcc_command_pattern.search(cleaned_text)

        if not xdcc_command_match:
            # Kein XDCC → kein Download-Button → nur Text
            logger.info(f"No XDCC command found in message from channel '{irc_channel}': '{cleaned_text}'")
            
            # Prüfe ob es eine "0 Treffer" Meldung ist
            if is_zero_results:
                # Erstelle Embed für "0 Treffer" Meldung
                embed = discord.Embed(
                    title="🔍 Suche - Keine Treffer",
                    description=f"**{cleaned_text}**",
                    color=discord.Color.orange()
                )
                
                # Füge Channel-Info hinzu
                if irc_channel:
                    channel_display = irc_channel
                    if irc_channel.lower() == "#beast-xdcc":
                        channel_display = "🐲 #beast-xdcc (Databeast)"
                    elif irc_channel.lower() == "#moviegodz":
                        channel_display = "🎬 #moviegodz (BotReign)"
                    embed.set_footer(text=f"Channel: {channel_display} | Nick: {irc_nick}")
                else:
                    embed.set_footer(text=f"Nick: {irc_nick}")
                
                await channel.send(embed=embed)
                logger.info("0 Treffer Meldung erfolgreich an Discord gesendet")
                success = True
                return success
            
            # Prüfe ob es eine !dl Antwort oder ähnliche mehrzeilige Antwort ist
            # (is_dl_response wurde bereits oben geprüft)
            if is_dl_response:
                # Buffere die Nachricht für kurze Zeit, um mehrere Zeilen zusammenzufassen
                buffer_key = f"{irc_channel}_{irc_nick}"
                current_time = time.time()
                
                if buffer_key not in _message_buffer:
                    _message_buffer[buffer_key] = {
                        "messages": [],
                        "last_update": current_time,
                        "nick": irc_nick,
                        "channel": irc_channel,
                        "discord_channel": channel
                    }
                
                _message_buffer[buffer_key]["messages"].append(cleaned_text)
                _message_buffer[buffer_key]["last_update"] = current_time
                
                # Prüfe ob dies wahrscheinlich die letzte Zeile ist
                is_last = is_last_dl_line(cleaned_text)
                
                # Erstelle oder aktualisiere einen Task, der nach kurzer Zeit die Nachrichten sendet
                # Optimiert: Kürzere Wartezeit für schnellere Anzeige
                async def delayed_send():
                    # Wenn es die letzte Zeile ist, kürzere Wartezeit (0.3s), sonst 0.5s
                    buffer_wait_time = 0.3 if is_last else 0.5
                    await asyncio.sleep(buffer_wait_time)
                    if buffer_key in _message_buffer:
                        buffer_data = _message_buffer[buffer_key]
                        current_time = time.time()
                        time_since_last = current_time - buffer_data["last_update"]
                        # Nur senden, wenn keine neuen Nachrichten in der Wartezeit
                        if time_since_last >= buffer_wait_time:
                            await flush_message_buffer(buffer_key, buffer_data["discord_channel"], 
                                                      buffer_data["nick"], buffer_data["channel"])
                
                # Starte neuen Task (ersetzt alten falls vorhanden)
                if "task" in _message_buffer[buffer_key]:
                    _message_buffer[buffer_key]["task"].cancel()
                _message_buffer[buffer_key]["task"] = bot.loop.create_task(delayed_send())
                
                return True  # Nachricht wurde gebuffert, wird später gesendet
            
            next_request_time_info = extract_next_request_time(cleaned_text)

            # Erstelle Embed mit Channel-Info
            if next_request_time_info:
                embed = discord.Embed(
                    description=next_request_time_info, 
                    color=discord.Color.blue()
                )
            else:
                # Prüfe ob es eine mehrzeilige Nachricht ist (z.B. !dl Statistiken)
                lines = cleaned_text.split('\n')
                if len(lines) > 1:
                    # Mehrzeilige Nachricht - formatiere als Code-Block
                    # Discord Embed Limit: 4096 Zeichen für description
                    max_length = 4000  # Sicherheitspuffer
                    
                    # Formatiere als Code-Block
                    formatted_text = "```\n" + cleaned_text + "\n```"
                    
                    # Wenn zu lang, teile in mehrere Embeds
                    if len(formatted_text) > max_length:
                        # Teile in mehrere Nachrichten
                        chunks = []
                        current_chunk = "```\n"
                        for line in lines:
                            if len(current_chunk) + len(line) + 10 > max_length:  # +10 für Code-Block
                                current_chunk += "```"
                                chunks.append(current_chunk)
                                current_chunk = "```\n" + line + "\n"
                            else:
                                current_chunk += line + "\n"
                        if current_chunk:
                            current_chunk += "```"
                            chunks.append(current_chunk)
                        
                        # Sende mehrere Embeds
                        for i, chunk in enumerate(chunks):
                            embed = discord.Embed(
                                description=chunk,
                                color=discord.Color.blue()
                            )
                            if irc_channel:
                                channel_display = irc_channel
                                if irc_channel.lower() == "#beast-xdcc":
                                    channel_display = "🐲 #beast-xdcc (Databeast)"
                                elif irc_channel.lower() == "#moviegodz":
                                    channel_display = "🎬 #moviegodz (BotReign)"
                                if len(chunks) > 1:
                                    embed.set_footer(text=f"Channel: {channel_display} | Nick: {irc_nick} | Teil {i+1}/{len(chunks)}")
                                else:
                                    embed.set_footer(text=f"Channel: {channel_display} | Nick: {irc_nick}")
                            else:
                                if len(chunks) > 1:
                                    embed.set_footer(text=f"Nick: {irc_nick} | Teil {i+1}/{len(chunks)}")
                                else:
                                    embed.set_footer(text=f"Nick: {irc_nick}")
                            await channel.send(embed=embed)
                        return True
                    else:
                        # Passt in ein Embed
                        embed = discord.Embed(
                            description=formatted_text,
                            color=discord.Color.blue()
                        )
                else:
                    # Einzeilige Nachricht
                    embed = discord.Embed(
                        description=cleaned_text, 
                        color=discord.Color.blue()
                    )
            
            # Füge Channel-Info hinzu
            if irc_channel:
                channel_display = irc_channel
                # Erkenne bekannte Channels und zeige sie schöner
                if irc_channel.lower() == "#beast-xdcc":
                    channel_display = "🐲 #beast-xdcc (Databeast)"
                elif irc_channel.lower() == "#moviegodz":
                    channel_display = "🎬 #moviegodz (BotReign)"
                embed.set_footer(text=f"Channel: {channel_display} | Nick: {irc_nick}")
            else:
                embed.set_footer(text=f"Nick: {irc_nick}")
            
            await channel.send(embed=embed)
            return True

        # Wenn wir hier sind → XDCC gefunden → Downloadbutton bauen!
        xdcc_bot_name = xdcc_command_match.group(2).strip()
        xdcc_package_number = xdcc_command_match.group(3).strip()

        text_before_command = cleaned_text[:xdcc_command_match.start(0)].strip()

        # Filename + Size aus Text extrahieren
        filename = "Unbekannter Dateiname"
        file_size = "Unbekannte Größe"

        # Erkenne Bot-Typ basierend auf Channel (wird später für Embed verwendet)
        detected_bot_type = None
        if irc_channel and irc_channel.lower() == "#beast-xdcc":
            detected_bot_type = "databeast"
        elif irc_channel and irc_channel.lower() == "#moviegodz":
            detected_bot_type = "botreign"
        
        # DATABEAST Pattern: (2.5G) Dateiname (12x)
        databeast_match = re.search(r'\(([0-9.]+[KMGTPE]?[MB]?)\)\s*(.+?)(?=\s*\(\d+x\)|/msg|$)', text_before_command)
        if databeast_match:
            file_size = databeast_match.group(1)
            filename = databeast_match.group(2).strip()
            if not detected_bot_type:
                detected_bot_type = "databeast"
        else:
            # BOTREIGN Pattern: 2.5G | Dateiname | /msg
            botreign_match = re.search(r'([0-9.]+[KMGTPE]?[MB]?)\s*\|\s*([^|]+?)\s*\|\s*/msg', text_before_command, re.IGNORECASE)
            if botreign_match:
                file_size = botreign_match.group(1).strip()
                filename = botreign_match.group(2).strip()
                if not detected_bot_type:
                    detected_bot_type = "botreign"
            else:
                # Fallback
                numbers = re.findall(r'([0-9.]+[KMGTPE]?[MB]?)', text_before_command)
                if numbers:
                    file_size = numbers[0]
                    filename = re.sub(rf'^{re.escape(numbers[0])}\s*', '', text_before_command).strip()
                else:
                    filename = text_before_command.strip()

        # SOAP Filter
        for keyword in IGNORED_KEYWORDS:
            if keyword.lower() in filename.lower():
                logger.info(f"SOAP FILTER: Ignore '{filename}' (keyword '{keyword}')")
                return False

        # SSL / Normal SEND
        ssl_supported_channels = [c.lower() for c in IRC_SEARCH_CHANNELS]
        xdcc_type = "SSEND" if irc_channel.lower() in ssl_supported_channels else "SEND"

        # Download-Button generieren
        view = discord.ui.View()
        download_button = discord.ui.Button(
            label="Download",
            style=discord.ButtonStyle.primary,
            custom_id=f"xdcc_download_{xdcc_bot_name}_{xdcc_type}_{xdcc_package_number}"
        )
        view.add_item(download_button)

        # Erkenne Bot-Typ basierend auf Channel, Bot-Name oder Pattern
        bot_type = ""
        channel_display = irc_channel or "Unbekannt"
        
        if irc_channel:
            if irc_channel.lower() == "#beast-xdcc":
                bot_type = "🐲 Databeast"
                channel_display = "#beast-xdcc"
            elif irc_channel.lower() == "#moviegodz":
                bot_type = "🎬 BotReign"
                channel_display = "#moviegodz"
            else:
                # Versuche Bot-Typ aus erkanntem Pattern zu verwenden
                if detected_bot_type == "databeast":
                    bot_type = "🐲 Databeast"
                elif detected_bot_type == "botreign":
                    bot_type = "🎬 BotReign"
                # Versuche Bot-Typ aus Bot-Namen zu erkennen
                elif "databeast" in xdcc_bot_name.lower():
                    bot_type = "🐲 Databeast"
                elif "botreign" in xdcc_bot_name.lower():
                    bot_type = "🎬 BotReign"
                else:
                    bot_type = "🤖 " + xdcc_bot_name
        else:
            # Kein Channel, aber Pattern erkannt
            if detected_bot_type == "databeast":
                bot_type = "🐲 Databeast"
            elif detected_bot_type == "botreign":
                bot_type = "🎬 BotReign"
            else:
                bot_type = "🤖 " + xdcc_bot_name
        
        # Erstelle Embed mit verbesserter Darstellung
        embed = discord.Embed(
            title=f"{bot_type} - {channel_display}" if bot_type else f"Channel: {channel_display}",
            description=f"**{filename}**\n📦 Größe: `{file_size}`\n🔢 Paket: `#{xdcc_package_number}`",
            color=discord.Color.blue()
        )
        
        # Füge Footer mit zusätzlichen Infos hinzu
        embed.set_footer(text=f"Bot: {xdcc_bot_name} | Nick: {irc_nick}")

        await channel.send(embed=embed, view=view)
        logger.info("Download Button successfully sent.")
        success = True

    except discord.errors.Forbidden:
        error_msg = f"Bot hat keine Berechtigung, in Kanal {channel.name} zu schreiben."
        logger.error(error_msg)
        success = False
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Fehler beim Senden der Discord-Nachricht: {e}")
        success = False
    
    # Update Log wenn message_id vorhanden
    if message_id and config_manager_instance:
        try:
            with sqlite3.connect(config_manager_instance.db_name) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE irc_messages 
                    SET sent_to_discord = ?, error_message = ?
                    WHERE id = ?
                """, (1 if success else 0, error_msg, message_id))
                conn.commit()
        except Exception as e:
            logger.error(f"Fehler beim Aktualisieren des Logs: {e}")
    
    return success

    

# --- Flask App für den IRC-Webhook und das UI ---
app = Flask(__name__)

@app.route("/irc-webhook", methods=["GET", "POST"])
def irc_webhook():
    """Webhook-Endpunkt für ZNC Push - empfängt IRC-Nachrichten und loggt sie."""
    # Sammle alle eingehenden Daten (verschiedene Formate)
    raw_data = {}
    
    # 1. POST Body (JSON)
    if request.method == "POST":
        try:
            raw_post_data = request.get_data().decode('utf-8', errors='ignore')
            if raw_post_data:
                try:
                    raw_data.update(json.loads(raw_post_data))
                except json.JSONDecodeError:
                    # Falls nicht JSON, als Text speichern
                    raw_data['_raw_post_body'] = raw_post_data
        except Exception as e:
            logger.warning(f"Fehler beim Lesen des POST Body: {e}")
    
    # 2. URL Parameter (GET)
    for key, value in request.args.items():
        if key not in raw_data:
            raw_data[key] = value
    
    # 3. Form Data (POST)
    for key, value in request.form.items():
        if key not in raw_data:
            raw_data[key] = value
    
    # 4. Headers (für Debugging)
    raw_data['_headers'] = dict(request.headers)
    raw_data['_method'] = request.method
    raw_data['_content_type'] = request.content_type
    
    # Logge die rohen Daten
    logger.info(f"IRC Webhook empfangen - Daten: {json.dumps(raw_data, indent=2)}")
    
    # Parse die Nachricht
    irc_nick = raw_data.get("nick", "") or raw_data.get("user", "") or raw_data.get("from", "")
    irc_raw_text_param = raw_data.get("text", "")
    irc_channel = raw_data.get("channel", "") or raw_data.get("target", "")
    message_param = raw_data.get("message", "")
    msg_param = raw_data.get("msg", "")
    title_param = raw_data.get("title", "")
    
    # Versuche, den Nachrichtentext zu extrahieren
    final_text = ""
    candidates = [irc_raw_text_param, message_param, msg_param]
    for candidate in candidates:
        if candidate and candidate.strip() and candidate not in ["{text}", "{message}", "{msg}"]:
            final_text = candidate.strip()
            break

    # Fallback: Versuche aus title zu extrahieren
    if not final_text and title_param and title_param.strip() and title_param != "{title}":
        parts = title_param.split(":", 2)
        if len(parts) >= 2:
            potential_text = parts[-1].strip()
            if potential_text.lower().startswith(irc_nick.lower() + ":"):
                potential_text = potential_text[len(irc_nick) + 1:].strip()
            if potential_text:
                final_text = potential_text
        elif len(parts) == 1:
            final_text = title_param.strip()
    
    # Validierung
    parsed_successfully = bool(irc_nick and final_text and final_text.strip())
    error_message = None
    
    if not irc_nick or not irc_nick.strip():
        error_message = "Missing or empty 'nick' parameter"
        logger.error(f"IRC Webhook: {error_message}")
        # Logge trotzdem die Nachricht
        if config_manager_instance:
            config_manager_instance.log_irc_message(
                raw_data, nick=irc_nick, channel=irc_channel,
                message_text=final_text, parsed_successfully=False,
                sent_to_discord=False, error_message=error_message
            )
        return jsonify({"error": error_message, "received_data": raw_data}), 400

    if not final_text or not final_text.strip():
        fallback_msg = f"[ZNC Debug] Leerer Text empfangen von '{irc_nick}'. Bitte ZNC Push Konfiguration prüfen!"
        final_text = fallback_msg
        error_message = "Empty message text"
        parsed_successfully = False
    
    # Prüfe auf NickServ-Nachrichten und verarbeite sie direkt (vor dem Logging)
    if irc_nick and irc_nick.lower() == "nickserv" and final_text:
        message_lower = final_text.lower()
        # Prüfe auf erfolgreiche Identifikation
        if ("you are now identified" in message_lower or 
            "password accepted" in message_lower or 
            "you are already identified" in message_lower or
            "already identified" in message_lower or
            ("identified" in message_lower and ("for" in message_lower or "as" in message_lower))):
            if irc_client_instance:
                irc_client_instance.is_identified = True
                logger.info(f"✅ Erfolgreich bei NickServ identifiziert (via Webhook). Antwort: {final_text}")
        elif "invalid password" in message_lower or "authentication failed" in message_lower or "password incorrect" in message_lower:
            if irc_client_instance:
                irc_client_instance.is_identified = False
                logger.warning("❌ NickServ-Identifikation fehlgeschlagen: Ungültiges Passwort.")
        elif "isn't registered" in message_lower or "is not registered" in message_lower or "you are not registered" in message_lower:
            if irc_client_instance:
                irc_client_instance.is_identified = False
                logger.warning(f"❌ NickServ-Identifikation fehlgeschlagen: Nick ist nicht bei NickServ registriert.")
                logger.warning(f"   NickServ-Antwort: {final_text}")
        # NickServ-Nachrichten werden nicht an Discord gesendet, nur geloggt
        if config_manager_instance:
            config_manager_instance.log_irc_message(
                raw_data, nick=irc_nick, channel=irc_channel,
                message_text=final_text, parsed_successfully=True,
                sent_to_discord=False, error_message=None
            )
        return jsonify({"status": "ok", "message": "NickServ message processed", "identified": irc_client_instance.is_identified if irc_client_instance else None}), 200
    
    # Logge die Nachricht in der Datenbank
    message_id = None
    if config_manager_instance:
        message_id = config_manager_instance.log_irc_message(
            raw_data, nick=irc_nick, channel=irc_channel,
            message_text=final_text, parsed_successfully=parsed_successfully,
            sent_to_discord=False, error_message=error_message
        )
    
    # Sende an Discord (asynchron)
    try:
        if bot and bot.loop and not bot.loop.is_closed():
            task = bot.loop.create_task(send_message_to_discord(irc_nick, final_text, irc_channel, message_id))
            
            def update_log_on_completion(task):
                if task.exception():
                    error = str(task.exception())
                    logger.error(f"Discord send task failed: {error}")
                    if config_manager_instance and message_id:
                        try:
                            with sqlite3.connect(config_manager_instance.db_name) as conn:
                                cursor = conn.cursor()
                                cursor.execute("""
                                    UPDATE irc_messages 
                                    SET sent_to_discord = 0, error_message = ?
                                    WHERE id = ?
                                """, (error, message_id))
                                conn.commit()
                        except Exception as e:
                            logger.error(f"Fehler beim Aktualisieren des Logs: {e}")
            
            task.add_done_callback(update_log_on_completion)
        else:
            logger.warning("Bot loop nicht verfügbar, kann nicht an Discord senden")
            error_message = "Bot loop not available"
    except Exception as e:
        logger.error(f"Fehler beim Erstellen des Discord-Tasks: {e}")
        error_message = str(e)

    return jsonify({
        "status": "success",
        "message": "Message processed and queued for Discord",
        "debug": {
            "nick": irc_nick,
            "channel": irc_channel,
            "text_found": bool(final_text and final_text.strip() and not final_text.startswith("[ZNC Debug]")),
            "text_length": len(final_text) if final_text else 0,
            "final_text_content": final_text[:200],  # Erste 200 Zeichen
            "parsed_successfully": parsed_successfully,
            "all_received_keys": list(raw_data.keys())
        }
    }), 200
    
    
# direkte n8n !s

@app.route("/bot-search", methods=["POST"])
def bot_search():  # sync ist OK hier
    data = request.get_json() or {}
    query = data.get("query")
    if not query:
        return jsonify({"error": "Missing 'query'"}), 400

    # Dieselbe Logik wie !s Command
    irc_search_command = f"{query}"
    
    if irc_client_instance and irc_client_instance.connection.is_connected():
        success_count = 0
        failed_channels = []
        for channel_name in IRC_SEARCH_CHANNELS:
            try:
                irc_client_instance.connection.privmsg(channel_name, irc_search_command)
                success_count += 1
            except Exception as e:
                logger.debug(f"Fehler beim Senden an {channel_name}: {e}")
                failed_channels.append(channel_name)
        
        return jsonify({
            "status": "success", 
            "sent_to": success_count, 
            "query": query
        }), 200
    else:
        return jsonify({"error": "IRC not connected"}), 500

@app.route("/api/rss-status", methods=["GET"])
def rss_status():
    """Gibt den Status des RSS-Feed-Checks zurück (Restzeit, letzter Check, etc.)."""
    global _rss_next_check_time
    global _rss_check_interval
    global config_manager_instance
    
    # CORS-Header hinzufügen
    response_headers = {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type'
    }
    
    try:
        status = {
            "enabled": True,
            "interval_minutes": _rss_check_interval,
            "is_running": check_rss_feed.is_running() if check_rss_feed else False,
            "next_check": None,
            "time_until_next_check": None,
            "last_check": None
        }
        
        # Lade RSS-Status aus Config
        if config_manager_instance:
            rss_enabled = config_manager_instance.load_config("XREL_RSS_ENABLED")
            if rss_enabled and rss_enabled.lower() in ['false', '0', 'no', 'off']:
                status["enabled"] = False
            
            # Hole letzten Check-Zeitpunkt aus der Datenbank (letzter Eintrag in rss_entries)
            try:
                with sqlite3.connect(config_manager_instance.db_name) as conn:
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT MAX(sent_at) FROM rss_entries
                    """)
                    result = cursor.fetchone()
                    if result and result[0]:
                        status["last_check"] = result[0]
            except Exception as e:
                logger.debug(f"Fehler beim Laden des letzten RSS-Check-Zeitpunkts: {e}")
        
        # Berechne Restzeit bis zum nächsten Check
        if _rss_next_check_time:
            now = datetime.datetime.now()
            if _rss_next_check_time > now:
                time_diff = _rss_next_check_time - now
                status["next_check"] = _rss_next_check_time.isoformat()
                status["time_until_next_check"] = {
                    "total_seconds": int(time_diff.total_seconds()),
                    "minutes": int(time_diff.total_seconds() / 60),
                    "seconds": int(time_diff.total_seconds() % 60),
                    "formatted": f"{int(time_diff.total_seconds() / 60)}m {int(time_diff.total_seconds() % 60)}s"
                }
            else:
                status["time_until_next_check"] = {
                    "total_seconds": 0,
                    "minutes": 0,
                    "seconds": 0,
                    "formatted": "läuft jetzt..."
                }
        
        response = jsonify(status)
        for key, value in response_headers.items():
            response.headers[key] = value
        return response, 200
    except Exception as e:
        logger.error(f"Fehler beim Abrufen des RSS-Status: {e}", exc_info=True)
        response = jsonify({"error": str(e)})
        for key, value in response_headers.items():
            response.headers[key] = value
        return response, 500

@app.route("/api/rss-status", methods=["OPTIONS"])
def rss_status_options():
    """CORS Preflight für RSS-Status."""
    response = jsonify({})
    response.headers['Access-Control-Allow-Origin'] = '*'
    response.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
    response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return response, 200

@app.route("/api/rss-entries", methods=["GET"])
def rss_entries_list():
    """Gibt eine Liste der bereits gesendeten RSS-Einträge zurück."""
    global config_manager_instance
    
    # CORS-Header hinzufügen
    response_headers = {
        'Access-Control-Allow-Origin': '*',
        'Access-Control-Allow-Methods': 'GET, OPTIONS',
        'Access-Control-Allow-Headers': 'Content-Type'
    }
    
    try:
        limit = request.args.get('limit', 50, type=int)
        offset = request.args.get('offset', 0, type=int)
        
        if not config_manager_instance:
            return jsonify({"error": "ConfigManager nicht verfügbar"}), 500
        
        with sqlite3.connect(config_manager_instance.db_name) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            # Hole Einträge
            cursor.execute("""
                SELECT entry_id, title, link, published_at, sent_at 
                FROM rss_entries 
                ORDER BY sent_at DESC 
                LIMIT ? OFFSET ?
            """, (limit, offset))
            
            entries = []
            for row in cursor.fetchall():
                entries.append({
                    "entry_id": row["entry_id"],
                    "title": row["title"],
                    "link": row["link"],
                    "published_at": row["published_at"],
                    "sent_at": row["sent_at"]
                })
            
            # Hole Gesamtanzahl
            cursor.execute("SELECT COUNT(*) FROM rss_entries")
            total = cursor.fetchone()[0]
        
        response = jsonify({
            "entries": entries,
            "total": total,
            "limit": limit,
            "offset": offset
        })
        for key, value in response_headers.items():
            response.headers[key] = value
        return response, 200
    except Exception as e:
        logger.error(f"Fehler beim Abrufen der RSS-Einträge: {e}", exc_info=True)
        response = jsonify({"error": str(e)})
        for key, value in response_headers.items():
            response.headers[key] = value
        return response, 500

@app.route("/trigger-rss-check", methods=["POST"])
def trigger_rss_check():
    """Manueller Trigger für den RSS-Feed-Check."""
    logger.info("=" * 50)
    logger.info("Manueller RSS-Feed-Check wurde angefordert.")
    logger.info("=" * 50)
    
    error_message = None
    try:
        if not bot:
            error_message = "Bot-Instanz nicht verfügbar."
            logger.error(error_message)
            return jsonify({
                "status": "error",
                "message": error_message
            }), 500
        
        if not bot.loop:
            error_message = "Bot loop nicht verfügbar."
            logger.error(error_message)
            return jsonify({
                "status": "error",
                "message": error_message
            }), 500
        
        if bot.loop.is_closed():
            error_message = "Bot loop ist geschlossen."
            logger.error(error_message)
            return jsonify({
                "status": "error",
                "message": error_message
            }), 500
        
        # Sende Status-Nachricht an Discord
        async def send_status_and_check():
            try:
                # Lade Channel ID
                if config_manager_instance:
                    rss_channel_id = config_manager_instance.load_config("XREL_RSS_CHANNEL_ID")
                    if not rss_channel_id:
                        rss_channel_id = config_manager_instance.load_config("DISCORD_CHANNEL_ID")
                    
                    if rss_channel_id:
                        channel = bot.get_channel(int(rss_channel_id))
                        if channel:
                            # Sende Start-Nachricht
                            embed = discord.Embed(
                                title="🔄 RSS-Feed-Check gestartet",
                                description="Manueller RSS-Feed-Check wurde ausgelöst...",
                                color=discord.Color.blue()
                            )
                            status_msg = await channel.send(embed=embed)
                            
                            # Führe den RSS-Check aus
                            try:
                                await check_rss_feed()
                                # Update Status-Nachricht
                                embed = discord.Embed(
                                    title="✅ RSS-Feed-Check abgeschlossen",
                                    description="Der manuelle RSS-Feed-Check wurde erfolgreich durchgeführt.",
                                    color=discord.Color.green()
                                )
                                await status_msg.edit(embed=embed)
                            except Exception as e:
                                logger.error(f"Fehler beim RSS-Check: {e}", exc_info=True)
                                # Update Status-Nachricht mit Fehler
                                embed = discord.Embed(
                                    title="❌ RSS-Feed-Check fehlgeschlagen",
                                    description=f"Fehler beim RSS-Check:\n```{str(e)[:1000]}```",
                                    color=discord.Color.red()
                                )
                                await status_msg.edit(embed=embed)
                        else:
                            logger.warning(f"Discord Channel {rss_channel_id} nicht gefunden.")
                    else:
                        logger.warning("Keine Discord Channel ID für RSS-Feed konfiguriert.")
                else:
                    logger.warning("ConfigManager nicht verfügbar.")
            except Exception as e:
                logger.error(f"Fehler beim Senden der Status-Nachricht: {e}", exc_info=True)
        
        # Erstelle einen Task, der den RSS-Check ausführt
        logger.info("Erstelle Task für RSS-Feed-Check mit Status-Nachricht...")
        task = bot.loop.create_task(send_status_and_check())
        logger.info(f"RSS-Feed-Check Task erstellt: {task}")
        
        return jsonify({
            "status": "success",
            "message": "RSS-Feed-Check wurde gestartet. Status wird im Discord-Channel angezeigt."
        }), 200
    except Exception as e:
        error_message = f"Fehler: {str(e)}"
        logger.error(f"Fehler beim manuellen RSS-Check: {e}", exc_info=True)
        
        # Versuche Fehler an Discord zu senden
        try:
            if bot and bot.loop and not bot.loop.is_closed() and config_manager_instance:
                async def send_error():
                    try:
                        rss_channel_id = config_manager_instance.load_config("XREL_RSS_CHANNEL_ID")
                        if not rss_channel_id:
                            rss_channel_id = config_manager_instance.load_config("DISCORD_CHANNEL_ID")
                        
                        if rss_channel_id:
                            channel = bot.get_channel(int(rss_channel_id))
                            if channel:
                                embed = discord.Embed(
                                    title="❌ RSS-Feed-Check Fehler",
                                    description=f"Fehler beim Starten des manuellen RSS-Checks:\n```{error_message[:1000]}```",
                                    color=discord.Color.red()
                                )
                                await channel.send(embed=embed)
                    except Exception as e:
                        logger.debug(f"Fehler beim Senden der Fehlermeldung: {e}")
                
                bot.loop.create_task(send_error())
        except Exception as e:
            logger.debug(f"Fehler beim Verarbeiten des RSS-Check-Fehlers: {e}")
        
        return jsonify({
            "status": "error",
            "message": error_message
        }), 500




# --- xREL OAuth Client Credentials Grant ---
def get_token():
    url = "https://api.xrel.to/v2/oauth2/token"
    data = {
        "grant_type": "client_credentials",
        "client_id": XREL_CLIENT_ID,
        "client_secret": XREL_CLIENT_SECRET,
    }
    resp = requests.post(url, data=data)
    try:
        resp.raise_for_status()
        token_data = resp.json()
        return token_data["access_token"]
    except Exception as e:
        print("Fehler bei Token-Anfrage:", resp.text)
        raise e

BASE_URL = "https://xrel-api.nfos.to/v2"  # Alternative Host, falls api.xrel.to blockiert

def search_xrel(query: str) -> Tuple[List[Dict[str, Any]], str]:
    """
    Sucht Releases auf xREL nach dem Suchbegriff `query`.
    
    Args:
        query: Der Suchbegriff
        
    Returns:
        Tuple bestehend aus:
        - results: Liste von Treffern (Dictionaries)
        - debug_msg: String mit Debug-Infos zum Posten in Discord
    """
    encoded = urllib.parse.quote(query)
    url = f"{BASE_URL}/search/releases.json?q={encoded}&scene=true&p2p=true&limit=5"
    
    try:
        resp = requests.get(url)
    except Exception as e:
        debug_msg = f"❌ Fehler bei der Anfrage: {e}"
        return [], debug_msg

    debug_msg = (
        f"🔍 **xREL Debug**\n"
        f"URL: `{url}`\n"
        f"Status: {resp.status_code}\n"
        f"Antwort: ```json\n{resp.text[:500]}```"
    )

    if resp.status_code != 200:
        return [], debug_msg

    try:
        data = resp.json()
        results = data.get("results", [])
        return results, debug_msg
    except Exception as e:
        debug_msg += f"\n❌ JSON-Fehler: {e}"
        return [], debug_msg

# --- Watcher-Hintergrundaufgabe ---
async def parse_rss_feed(feed_url: str) -> List[Dict[str, Any]]:
    """
    Parst einen RSS-Feed und gibt eine Liste von Einträgen zurück.
    
    Args:
        feed_url: Die URL des RSS-Feeds
        
    Returns:
        Liste von Dictionaries mit Einträgen (entry_id, title, link, published_at)
    """
    try:
        # feedparser.parse() ist blockierend - in Thread-Executor ausführen
        # um den asyncio Event-Loop nicht zu blockieren
        loop = asyncio.get_event_loop()
        feed = await loop.run_in_executor(None, feedparser.parse, feed_url)
        
        if feed.bozo:
            logger.warning(f"RSS-Feed Parsing-Warnung: {feed.bozo_exception}")
        
        entries = []
        for entry in feed.entries:
            # Erstelle eine eindeutige ID aus dem entry.id oder link
            entry_id = entry.get('id') or entry.get('link', '')
            if not entry_id:
                # Fallback: Verwende Hash des Titels + published/updated
                date_str = entry.get('published', '') or entry.get('updated', '')
                entry_id = hashlib.md5(
                    f"{entry.get('title', '')}{date_str}".encode()
                ).hexdigest()
            
            # Parse published/updated date (updated hat Vorrang, falls published nicht vorhanden)
            # Hinweis: feedparser liefert *_parsed immer in UTC
            published_at = None
            published_timestamp = None
            
            # Versuche zuerst published_parsed
            if hasattr(entry, 'published_parsed') and entry.published_parsed:
                try:
                    # feedparser liefert UTC, daher timezone-aware machen
                    published_timestamp = datetime.datetime(
                        *entry.published_parsed[:6],
                        tzinfo=datetime.timezone.utc
                    )
                    published_at = published_timestamp.isoformat()
                except (TypeError, ValueError) as e:
                    logger.debug(f"Fehler beim Parsen von published_parsed: {e}")
            
            # Falls published nicht vorhanden, versuche updated_parsed
            if not published_timestamp:
                if hasattr(entry, 'updated_parsed') and entry.updated_parsed:
                    try:
                        # feedparser liefert UTC, daher timezone-aware machen
                        published_timestamp = datetime.datetime(
                            *entry.updated_parsed[:6],
                            tzinfo=datetime.timezone.utc
                        )
                        published_at = published_timestamp.isoformat()
                    except (TypeError, ValueError) as e:
                        logger.debug(f"Fehler beim Parsen von updated_parsed: {e}")
            
            # Fallback: Verwende String-Werte
            if not published_at:
                published_at = entry.get('published', '') or entry.get('updated', '')
            
            entries.append({
                'entry_id': entry_id,
                'title': entry.get('title', 'Unbekannter Titel'),
                'link': entry.get('link', ''),
                'published_at': published_at,
                'published_timestamp': published_timestamp  # Für Sortierung
            })
        
        # Sortiere Einträge nach Veröffentlichungsdatum (neueste zuerst)
        # Einträge ohne Datum kommen ans Ende
        entries.sort(key=lambda x: x['published_timestamp'] if x['published_timestamp'] else datetime.datetime.min, reverse=True)
        
        return entries
    except Exception as e:
        logger.error(f"Fehler beim Parsen des RSS-Feeds: {e}")
        return []

# Globale Variable für das RSS-Intervall (wird dynamisch aktualisiert)
_rss_check_interval = 5.0
_rss_next_check_time = None  # Zeitpunkt des nächsten Checks

@tasks.loop(minutes=_rss_check_interval)
async def check_rss_feed():
    """
    Prüft regelmäßig den RSS-Feed auf neue Einträge und sendet sie an Discord.
    Das Intervall wird dynamisch aus der Config geladen.
    """
    global config_manager_instance
    global _rss_check_interval
    global _rss_next_check_time
    
    if not config_manager_instance:
        return
    
    # Prüfe ob RSS-Feed aktiviert ist
    rss_enabled = config_manager_instance.load_config("XREL_RSS_ENABLED")
    if rss_enabled and rss_enabled.lower() in ['false', '0', 'no', 'off']:
        logger.debug("RSS-Feed ist deaktiviert. Überspringe RSS-Check.")
        return
    
    # Lade RSS-Feed-URL aus Config (kann auch aus .env kommen)
    rss_feed_url = config_manager_instance.load_config("XREL_RSS_FEED_URL")
    if not rss_feed_url:
        # Fallback: Versuche aus .env zu laden
        rss_feed_url = os.getenv("XREL_RSS_FEED_URL")
    
    if not rss_feed_url:
        logger.debug("Keine RSS-Feed-URL konfiguriert. Überspringe RSS-Check.")
        return
    
    # Lade Discord Channel ID für RSS-Feed (spezifisch oder Fallback auf Standard)
    rss_channel_id = config_manager_instance.load_config("XREL_RSS_CHANNEL_ID")
    if not rss_channel_id:
        # Fallback: Verwende Standard Discord Channel ID
        rss_channel_id = config_manager_instance.load_config("DISCORD_CHANNEL_ID")
    
    if not rss_channel_id:
        logger.warning("Keine Discord Channel ID konfiguriert für RSS-Feed.")
        return
    
    # Lade Intervall aus Config (Standard: 5 Minuten)
    interval_str = config_manager_instance.load_config("XREL_RSS_INTERVAL")
    if interval_str:
        try:
            new_interval = float(interval_str)
            if new_interval != _rss_check_interval and new_interval > 0:
                _rss_check_interval = new_interval
                check_rss_feed.change_interval(minutes=new_interval)
                logger.info(f"RSS-Check-Intervall auf {new_interval} Minuten geändert.")
        except (ValueError, TypeError):
            logger.warning(f"Ungültiges RSS-Intervall '{interval_str}', verwende Standard (5 Minuten).")
    
    # Aktualisiere nächsten Check-Zeitpunkt (global wurde bereits oben deklariert)
    _rss_next_check_time = datetime.datetime.now() + datetime.timedelta(minutes=_rss_check_interval)
    
    try:
        logger.info(f"Starte RSS-Feed-Check für URL: {rss_feed_url}")
        # Parse RSS-Feed
        entries = await parse_rss_feed(rss_feed_url)
        logger.info(f"RSS-Feed geparst: {len(entries)} Einträge gefunden")
        
        if not entries:
            logger.info("Keine Einträge im RSS-Feed gefunden.")
            return
        
        # Hole Discord Channel
        channel = bot.get_channel(int(rss_channel_id))
        if not channel:
            logger.warning(f"Discord Channel {rss_channel_id} nicht gefunden.")
            return
        
        # Prüfe jeden Eintrag
        new_entries = []
        logger.info(f"Prüfe {len(entries)} Einträge auf neue Releases...")
        for entry in entries:
            entry_id = entry['entry_id']
            
            # Prüfe ob Eintrag bereits gesendet wurde
            if not config_manager_instance.has_rss_entry(entry_id):
                new_entries.append(entry)
                logger.info(f"Neuer Eintrag gefunden: {entry['title'][:60]}...")
                # Markiere als gesendet
                config_manager_instance.add_rss_entry(
                    entry_id=entry_id,
                    title=entry['title'],
                    link=entry.get('link'),
                    published_at=entry.get('published_at')
                )
        
        logger.info(f"{len(new_entries)} neue Einträge gefunden, {len(entries) - len(new_entries)} bereits bekannt")
        
        # Sende neue Einträge an Discord
        for entry in new_entries:
            try:
                # Formatiere Datum und Uhrzeit für Footer
                footer_text = "Kein Datum verfügbar"
                if entry.get('published_at'):
                    try:
                        # Versuche das Datum zu parsen
                        pub_date = entry['published_at']
                        if isinstance(pub_date, str):
                            # Normalisiere nur Z (UTC) zu +00:00, lasse andere Zeitzonen unverändert
                            pub_date_clean = pub_date.replace('Z', '+00:00')
                            
                            # Parse ISO-Format (unterstützt Zeitzonen wie +01:00 automatisch)
                            pub_datetime = datetime.datetime.fromisoformat(pub_date_clean)
                            
                            # Konvertiere zu lokaler Zeitzone falls timezone-aware
                            if pub_datetime.tzinfo is not None:
                                pub_datetime = pub_datetime.astimezone()
                            
                            # Formatiere als: DD.MM.YYYY HH:MM
                            footer_text = pub_datetime.strftime("%d.%m.%Y %H:%M")
                        elif isinstance(pub_date, datetime.datetime):
                            # Konvertiere zu lokaler Zeitzone falls timezone-aware
                            if pub_date.tzinfo is not None:
                                pub_date = pub_date.astimezone()
                            footer_text = pub_date.strftime("%d.%m.%Y %H:%M")
                    except Exception as e:
                        logger.debug(f"Fehler beim Parsen des Datums '{entry.get('published_at')}': {e}")
                        # Fallback: Verwende published_at String falls Parsing fehlschlägt
                        if entry.get('published_at'):
                            footer_text = str(entry['published_at'])[:19]  # Erste 19 Zeichen
                
                # Erstelle Embed mit Release-Namen als Link
                release_name = entry.get('title', 'Unbekannter Release')
                release_link = entry.get('link', '')
                
                # Wenn kein Link vorhanden, verwende nur Text
                if release_link:
                    embed = discord.Embed(
                        description=f"[{release_name}]({release_link})",
                        color=discord.Color.green()
                    )
                else:
                    embed = discord.Embed(
                        description=f"**{release_name}**",
                        color=discord.Color.green()
                    )
                
                embed.set_footer(text=footer_text)
                
                await channel.send(embed=embed)
                logger.info(f"Neuer RSS-Eintrag gesendet: {entry['title']}")
                
                # Kurze Pause zwischen Nachrichten
                await asyncio.sleep(1)
            except Exception as e:
                logger.error(f"Fehler beim Senden des RSS-Eintrags '{entry['title']}': {e}")
        
        if new_entries:
            logger.info(f"{len(new_entries)} neue RSS-Einträge gefunden und gesendet.")
    except Exception as e:
        logger.error(f"Fehler beim RSS-Feed-Check: {e}")
    finally:
        # Aktualisiere nächsten Check-Zeitpunkt nach jedem Check
        # (global wurde bereits am Anfang der Funktion deklariert)
        _rss_next_check_time = datetime.datetime.now() + datetime.timedelta(minutes=_rss_check_interval)
        
        # Bereinige alte RSS-Einträge (alle 10 Checks = ca. alle 50 Minuten bei 5 Min Intervall)
        # Speichere Zähler in Config oder verwende einfachen Modulo-Check
        cleanup_counter = getattr(check_rss_feed, '_cleanup_counter', 0)
        cleanup_counter += 1
        check_rss_feed._cleanup_counter = cleanup_counter
        
        if cleanup_counter >= 10:  # Alle 10 Checks bereinigen
            check_rss_feed._cleanup_counter = 0
            try:
                cleanup_old_rss_entries()
            except Exception as e:
                logger.error(f"Fehler beim Bereinigen alter RSS-Einträge: {e}")

def cleanup_old_rss_entries(days_to_keep: int = 30):
    """
    Löscht alte RSS-Einträge aus der Datenbank, die älter als days_to_keep Tage sind.
    
    Args:
        days_to_keep: Anzahl der Tage, die Einträge aufbewahrt werden sollen (Standard: 30)
    """
    global config_manager_instance
    
    if not config_manager_instance:
        logger.warning("ConfigManager nicht verfügbar, überspringe RSS-Bereinigung.")
        return
    
    try:
        with sqlite3.connect(config_manager_instance.db_name) as conn:
            cursor = conn.cursor()
            
            # Berechne Cutoff-Datum
            cutoff_date = datetime.datetime.now() - datetime.timedelta(days=days_to_keep)
            cutoff_str = cutoff_date.strftime("%Y-%m-%d %H:%M:%S")
            
            # Zähle Einträge vor dem Löschen
            cursor.execute("SELECT COUNT(*) FROM rss_entries WHERE sent_at < ?", (cutoff_str,))
            count_before = cursor.fetchone()[0]
            
            # Lösche alte Einträge
            cursor.execute("DELETE FROM rss_entries WHERE sent_at < ?", (cutoff_str,))
            deleted_count = cursor.rowcount
            
            conn.commit()
            
            if deleted_count > 0:
                logger.info(f"RSS-Bereinigung: {deleted_count} Einträge älter als {days_to_keep} Tage gelöscht.")
            else:
                logger.debug(f"RSS-Bereinigung: Keine Einträge älter als {days_to_keep} Tage gefunden.")
    except Exception as e:
        logger.error(f"Fehler beim Bereinigen alter RSS-Einträge: {e}", exc_info=True)

@tasks.loop(minutes=10.0)
async def check_watchlist():
    """
    Hintergrundaufgabe, die regelmäßig die Watchlist auf neue Releases überprüft.
    """
    if config_manager_instance is None:
        logger.warning("ConfigManager ist nicht initialisiert, überspringe Watchlist-Prüfung.")
        return

    logger.info("Starte Watchlist-Prüfung...")
    titles = config_manager_instance.get_all_watchlist_items()
    if not titles:
        logger.info("Watchlist ist leer, überspringe Prüfung.")
        return
        
    for title in titles:
        try:
            results, debug_msg = search_xrel(title)
            for release in results:
                release_id = release.get("id")
                if release_id and not config_manager_instance.is_release_watched(title, release_id):
                    # xREL API verwendet "dirname" statt "title" und "link_href" statt "url"
                    release_title = release.get("dirname", release.get("title", "Unbekannt"))
                    release_url = release.get("link_href", release.get("url", ""))
                    
                    logger.info(f"Neuer Release für '{title}' gefunden: {release_title}")
                    
                    user_ids = config_manager_instance.get_users_for_title(title)
                    for user_id in user_ids:
                        user = bot.get_user(int(user_id))
                        if user:
                            try:
                                embed = Embed(
                                    title=f"Neuer Release gefunden für '{title}'",
                                    description=f"**{release_title}**\n[Zum Release]({release_url})",
                                    color=0x42f56f
                                )
                                await user.send(embed=embed)
                                logger.info(f"Benachrichtigung an User {user.name} gesendet.")
                            except Exception as e:
                                logger.error(f"Fehler beim Senden einer Benachrichtigung an User {user_id}: {e}")
                    
                    config_manager_instance.add_watched_release(title, release_id)
        
        except Exception as e:
            logger.error(f"Fehler bei der Watchlist-Prüfung für '{title}': {e}")
    
    logger.info("Watchlist-Prüfung abgeschlossen.")

# --- Discord Bot Events & Commands ---
@bot.event
async def on_ready():
    logger.info(f"Bot ist eingeloggt als {bot.user}")
    
    global irc_client_instance
    global config_manager_instance
    global IRC_SEARCH_CHANNELS
    global IGNORED_KEYWORDS

    # Verwende absoluten Pfad zur Datenbank (gleicher Pfad wie Web UI)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(script_dir, 'bot_config.db')
    logger.info(f"Bot verwendet Datenbank: {db_path}")
    config_manager_instance = ConfigManager(db_name=db_path)

    # Lade die Discord IDs
    DISCORD_CHANNEL_ID = config_manager_instance.load_config("DISCORD_CHANNEL_ID")
    DISCORD_GUILD_ID = config_manager_instance.load_config("DISCORD_GUILD_ID")

    if not DISCORD_CHANNEL_ID or not DISCORD_GUILD_ID:
        logger.critical("Bot kann nicht gestartet werden, da Discord IDs nicht in der Datenbank gefunden wurden.")
        return

    # Lade die Listen aus der Datenbank
    IRC_SEARCH_CHANNELS = config_manager_instance.load_list("IRC_SEARCH_CHANNELS", ["#mg-chat", "#beast-chat"])
    IGNORED_KEYWORDS = config_manager_instance.load_list("IGNORED_KEYWORDS", ["soap", "soapbox"])

    logger.info(f"Geladene IRC-Suchkanäle: {IRC_SEARCH_CHANNELS}")
    logger.info(f"Geladene Ignorierliste: {IGNORED_KEYWORDS}")
    
    IRC_SERVER = config_manager_instance.load_config("IRC_SERVER")
    IRC_PORT = config_manager_instance.load_config("IRC_PORT")
    IRC_NICK = config_manager_instance.load_config("IRC_NICK")
    IRC_PASSWORD = config_manager_instance.load_config("IRC_PASSWORD")
    IRC_ENCODING = config_manager_instance.load_config("IRC_ENCODING")
    IRC_WEBHOOK_PORT = config_manager_instance.load_config("IRC_WEBHOOK_PORT")
    WEB_UI_PORT = config_manager_instance.load_config("WEB_UI_PORT")

    if IRC_SERVER and IRC_NICK and IRC_PORT and IRC_PASSWORD and IRC_ENCODING and IRC_WEBHOOK_PORT:
        irc_client_instance = DiscordIRCClient(IRC_SERVER, int(IRC_PORT), IRC_NICK, IRC_PASSWORD, bot, IRC_ENCODING) 
        irc_thread = threading.Thread(target=irc_client_instance.start, daemon=True)
        irc_thread.start()
        logger.info(f"Starte IRC-Client-Thread für {IRC_NICK}@{IRC_SERVER}:{IRC_PORT}")
    else:
        logger.warning("IRC-Verbindungsinformationen unvollständig in der Datenbank. IRC-Client wird nicht gestartet.")

    def run_flask():
        app.run(host="0.0.0.0", port=int(IRC_WEBHOOK_PORT), debug=False, use_reloader=False)
    
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    logger.info(f"IRC Webhook Server und UI gestartet auf http://0.0.0.0:{IRC_WEBHOOK_PORT}")

    # Starte die Watchlist-Hintergrundaufgabe
    if not check_watchlist.is_running():
        check_watchlist.start()
        logger.info("Watchlist-Checker gestartet.")
    
    # Starte die RSS-Feed-Hintergrundaufgabe
    if not check_rss_feed.is_running():
        check_rss_feed.start()
        # Lade Intervall aus Config und setze es (nach dem Start)
        global _rss_next_check_time
        interval_str = config_manager_instance.load_config("XREL_RSS_INTERVAL")
        if interval_str:
            try:
                interval = float(interval_str)
                if interval > 0:
                    check_rss_feed.change_interval(minutes=interval)
                    _rss_check_interval = interval
                    logger.info(f"RSS-Check-Intervall auf {interval} Minuten gesetzt.")
            except (ValueError, TypeError):
                logger.warning(f"Ungültiges RSS-Intervall '{interval_str}', verwende Standard (5 Minuten).")
        
        # Setze nächsten Check-Zeitpunkt
        _rss_next_check_time = datetime.datetime.now() + datetime.timedelta(minutes=_rss_check_interval)
        logger.info(f"RSS-Feed-Checker gestartet. Nächster Check in {_rss_check_interval} Minuten.")
    
    # Lade alle Commands aus den Modulen
    setup_all_commands(bot, config_manager_instance, irc_client_instance, IRC_SEARCH_CHANNELS, search_xrel)
    logger.info("Alle Commands wurden geladen.")

@bot.event
async def on_message(message: discord.Message):
    """Verarbeitet eingehende Nachrichten und leitet Commands weiter."""
    # Ignoriere Nachrichten vom Bot selbst
    if message.author == bot.user:
        return
    
    # Verarbeite Commands
    await bot.process_commands(message)

@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type == discord.InteractionType.component:
        if interaction.data['custom_id'].startswith("xdcc_download_"):
            parts = interaction.data['custom_id'].split('_')
            if len(parts) == 5:
                xdcc_bot_name = parts[2]
                xdcc_send_type = parts[3]
                xdcc_package_number = parts[4] 
                irc_command = f"/msg {xdcc_bot_name} XDCC {xdcc_send_type} {xdcc_package_number}"
                
                if irc_client_instance and irc_client_instance.connection.is_connected():
                    success = await irc_client_instance.send_irc_command(irc_command)
                    if success:
                        await interaction.response.send_message(
                            f"✅ Anfrage an IRC gesendet: `{irc_command}`", 
                            ephemeral=True
                        )
                    else:
                        await interaction.response.send_message(
                            f"❌ Fehler beim Senden des IRC-Befehls. Prüfe Bot-Logs.", 
                            ephemeral=True
                        )
                else:
                    await interaction.response.send_message(
                        f"❌ Der Bot ist nicht mit IRC verbunden. Befehl konnte nicht gesendet werden.", 
                        ephemeral=True
                    )
            else:
                logger.warning(f"Ungültige custom_id für XDCC-Button: {interaction.data['custom_id']}")
                await interaction.response.send_message("❌ Interner Fehler beim Verarbeiten des Buttons.", ephemeral=True)
    else:
        await bot.process_commands(interaction)

# Commands werden jetzt aus commands/ Modulen geladen
# Siehe on_ready() für die Registrierung
from commands import setup_all_commands

async def main():
    global config_manager_instance
    global IRC_SEARCH_CHANNELS
    global IGNORED_KEYWORDS

    # Verwende absoluten Pfad zur Datenbank (gleicher Pfad wie Web UI)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(script_dir, 'bot_config.db')
    logger.info(f"Bot verwendet Datenbank: {db_path}")
    config_manager_instance = ConfigManager(db_name=db_path)
    
    # Versuche, den Token aus der Datenbank zu laden
    DISCORD_TOKEN = config_manager_instance.load_config("DISCORD_TOKEN")
    
    # Fallback: Wenn der Token nicht in der DB ist, nutze die .env und speichere ihn
    if DISCORD_TOKEN is None and DISCORD_TOKEN_FROM_ENV is not None:
        DISCORD_TOKEN = DISCORD_TOKEN_FROM_ENV
        config_manager_instance.save_config("DISCORD_TOKEN", DISCORD_TOKEN)
        logger.info("✅ DISCORD_TOKEN aus .env geladen und in Datenbank gespeichert.")
    elif DISCORD_TOKEN is None and DISCORD_TOKEN_FROM_ENV is None:
        logger.critical("❌ DISCORD_TOKEN wurde weder in der Datenbank noch in der .env-Datei gefunden!")
        logger.critical("   Bitte erstelle eine .env Datei mit DISCORD_BOT_TOKEN=...")
        logger.critical("   Siehe SETUP.md für Details.")
        return

    DISCORD_GUILD_ID = config_manager_instance.load_config("DISCORD_GUILD_ID")
    DISCORD_CHANNEL_ID = config_manager_instance.load_config("DISCORD_CHANNEL_ID")

    if DISCORD_GUILD_ID is None or DISCORD_CHANNEL_ID is None:
        logger.critical("Bot kann nicht gestartet werden, da Discord IDs nicht korrekt geladen wurden. Bitte Web-UI oder Datenbank prüfen!")
        return

    logger.info(f"Verbinde mich mit Discord-Kanal ID: {DISCORD_CHANNEL_ID}")
    
    # Lade die Listen aus der Datenbank
    IRC_SEARCH_CHANNELS = config_manager_instance.load_list("IRC_SEARCH_CHANNELS", ["#mg-chat", "#beast-chat"])
    IGNORED_KEYWORDS = config_manager_instance.load_list("IGNORED_KEYWORDS", ["soap", "soapbox"])
    logger.info(f"Geladene IRC-Suchkanäle: {IRC_SEARCH_CHANNELS}")
    logger.info(f"Geladene Ignorierliste: {IGNORED_KEYWORDS}")
    
    IRC_SERVER = config_manager_instance.load_config("IRC_SERVER")
    IRC_NICK = config_manager_instance.load_config("IRC_NICK")
    IRC_PORT = config_manager_instance.load_config("IRC_PORT")
    IRC_PASSWORD = config_manager_instance.load_config("IRC_PASSWORD")
    IRC_ENCODING = config_manager_instance.load_config("IRC_ENCODING")
    IRC_WEBHOOK_PORT = config_manager_instance.load_config("IRC_WEBHOOK_PORT")
    WEB_UI_PORT = config_manager_instance.load_config("WEB_UI_PORT")

    if IRC_SERVER and IRC_NICK and IRC_PORT and IRC_PASSWORD and IRC_ENCODING and IRC_WEBHOOK_PORT:
        irc_client_instance = DiscordIRCClient(IRC_SERVER, int(IRC_PORT), IRC_NICK, IRC_PASSWORD, bot, IRC_ENCODING) 
        irc_thread = threading.Thread(target=irc_client_instance.start, daemon=True)
        irc_thread.start()
        logger.info(f"Starte IRC-Client-Thread für {IRC_NICK}@{IRC_SERVER}:{IRC_PORT}")
    else:
        logger.warning("IRC-Verbindungsinformationen unvollständig in der Datenbank. IRC-Client wird nicht gestartet.")

    def run_flask():
        app.run(host="0.0.0.0", port=int(IRC_WEBHOOK_PORT), debug=False, use_reloader=False)
    
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    logger.info(f"IRC Webhook Server und UI gestartet auf http://0.0.0.0:{IRC_WEBHOOK_PORT}")
    
    try:
        await bot.start(DISCORD_TOKEN)
    except discord.LoginFailure:
        logger.error("Login zum Discord-Bot fehlgeschlagen. Überprüfe deinen DISCORD_TOKEN.")
    except Exception as e:
        logger.error(f"Ein unerwarteter Fehler ist beim Starten des Bots aufgetreten: {e}")

if __name__ == "__main__":
    asyncio.run(main())
