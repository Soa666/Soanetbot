"""
Commands Module - Lädt alle Discord Bot Commands
"""
from .irc_commands import setup_irc_commands
from .webhook_commands import setup_webhook_commands
from .watchlist_commands import setup_watchlist_commands
from .utility_commands import setup_utility_commands

def setup_all_commands(bot, config_manager, irc_client, irc_search_channels, search_xrel_func):
    """
    Lädt alle Commands in den Bot.
    
    Args:
        bot: Discord Bot Instanz
        config_manager: ConfigManager Instanz
        irc_client: IRC Client Instanz
        irc_search_channels: Liste der IRC Suchkanäle
        search_xrel_func: Funktion für xREL Suche
    """
    setup_irc_commands(bot, config_manager, irc_client, irc_search_channels)
    setup_webhook_commands(bot)
    setup_watchlist_commands(bot, config_manager, search_xrel_func)
    setup_utility_commands(bot, config_manager)


