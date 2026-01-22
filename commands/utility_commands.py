"""
Utility Commands (Hilfe, Ping, etc.)
"""
from discord import Embed
from discord.ext import commands
import logging

logger = logging.getLogger(__name__)

def setup_utility_commands(bot, config_manager):
    """Registriert alle Utility Commands"""
    
    @bot.command()
    async def ping(ctx):
        """Antwortet mit Pong!"""
        await ctx.send("Pong!")

    @bot.command(name="hilfe")
    async def hilfe(ctx: commands.Context) -> None:
        """
        Zeigt alle verfügbaren Commands mit Beschreibungen an.
        """
        if config_manager is None:
            await ctx.send("❌ Konfiguration wird geladen. Versuche es in Kürze erneut.")
            return
        
        # Lade alle Commands aus der Datenbank
        commands_list = config_manager.get_all_commands()
        
        # Definiere Command-Kategorien und deren Beschreibungen
        command_categories = {
            "🔍 Suche": [
                ("s", "Suche nach Sachen", "!s <Suchbegriff>"),
            ],
            "📊 IRC-Statistiken": [
                ("dl", "Fragt IRC-Download-Statistiken ab", "!dl"),
            ],
            "📋 IRC-Anfragen": [
                ("req", "Stellt eine Anfrage im IRC", "!req <Titel der Anfrage>"),
            ],
            "📺 Watchlist": [
                ("watch", "Fügt einen Titel zur Watchlist hinzu", "!watch <Titel>"),
                ("unwatch", "Entfernt einen Titel von der Watchlist", "!unwatch <Titel>"),
                ("watchlist", "Zeigt alle Titel auf deiner Watchlist an", "!watchlist"),
            ],
            "🤖 Sonstige": [
                ("ping", "Antwortet mit Pong!", "!ping"),
                ("pic", "Sendet einen Bild-Prompt an n8n", "!pic <Prompt>"),
                ("dupe", "Prüft auf Duplikate", "!dupe <Titel>"),
                ("ki", "KI-Chat über Webhook", "!ki <Nachricht>"),
                ("hilfe", "Zeigt diese Hilfe an", "!hilfe"),
            ],
        }
        
        # Erstelle Haupt-Embed
        embed = Embed(
            title="📚 Bot Commands - Hilfe",
            description="Hier sind alle verfügbaren Commands aufgelistet:",
            color=0x00aaff
        )
        
        # Füge Commands nach Kategorien hinzu
        for category, cmds in command_categories.items():
            field_value = ""
            for cmd_name, description, usage in cmds:
                # Prüfe ob Command in DB existiert und aktiviert ist
                cmd_config = None
                for cmd in commands_list:
                    if cmd['name'] == cmd_name:
                        cmd_config = cmd
                        break
                
                # Zeige Command nur wenn aktiviert oder nicht in DB (Standard: aktiviert)
                if cmd_config is None or cmd_config.get('enabled', True):
                    # Prüfe ob User berechtigt ist
                    user_allowed = True
                    if cmd_config:
                        allowed_users = cmd_config.get('allowed_users', '')
                        if allowed_users:
                            user_allowed = str(ctx.author.id) in allowed_users.split(',')
                    
                    if user_allowed:
                        field_value += f"**`{usage}`**\n{description}\n\n"
            
            if field_value:
                embed.add_field(name=category, value=field_value.strip(), inline=False)
        
        embed.set_footer(text=f"Angefragt von {ctx.author.display_name}")
        await ctx.send(embed=embed)


