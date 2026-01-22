"""
IRC-bezogene Commands
"""
import discord
from discord.ext import commands
import logging
import asyncio

logger = logging.getLogger(__name__)

def setup_irc_commands(bot, config_manager, irc_client, irc_search_channels):
    """Registriert alle IRC-bezogenen Commands"""
    
    @bot.command(name="altesuche")
    async def search_irc(ctx, *, search_query: str):
        """Sucht im IRC nach einem Film oder einer Serie."""
        # Prüfe ob User den Command verwenden darf
        if not config_manager.is_user_allowed_for_command(ctx.author.id, "altesuche"):
            await ctx.send("❌ Du hast keine Berechtigung, diesen Befehl zu verwenden.", ephemeral=True)
            return
        
        DISCORD_CHANNEL_ID = config_manager.load_config("DISCORD_CHANNEL_ID")
        if DISCORD_CHANNEL_ID and ctx.channel.id != int(DISCORD_CHANNEL_ID):
            await ctx.send(f"Dieser Befehl kann nur in <#{DISCORD_CHANNEL_ID}> verwendet werden.", ephemeral=True)
            return

        irc_search_command = f"!s {search_query}"
        
        if irc_client and irc_client.connection.is_connected():
            success_count = 0
            failed_channels = []

            for channel_name in irc_search_channels:
                try:
                    irc_client.connection.privmsg(channel_name, irc_search_command)
                    success_count += 1
                    logger.info(f"Suchbefehl '{irc_search_command}' an IRC Channel '{channel_name}' gesendet.")
                except Exception as e:
                    logger.error(f"Fehler beim Senden der IRC-Suchanfrage an '{channel_name}': {e}")
                    failed_channels.append(channel_name)

            if success_count > 0:
                msg = f"🔍 Suchanfrage an {success_count} IRC-Kanäle gesendet."
                if failed_channels:
                    msg += f" (Fehler bei: {', '.join(failed_channels)})"
                await ctx.send(msg)
            else:
                await ctx.send("❌ Fehler beim Senden der Suchanfrage an IRC. Prüfe Bot-Logs.")
        else:
            await ctx.send("❌ Der Bot ist nicht mit IRC verbunden. Suchanfrage konnte nicht gesendet werden.")

    @bot.command(name="dl")
    async def dl_stats(ctx: commands.Context) -> None:
        """Fragt IRC-Download-Statistiken ab."""
        DISCORD_CHANNEL_ID = config_manager.load_config("DISCORD_CHANNEL_ID")
        if ctx.channel.id != int(DISCORD_CHANNEL_ID):
            await ctx.send(f"Dieser Befehl kann nur in <#{DISCORD_CHANNEL_ID}> verwendet werden.", ephemeral=True)
            return

        irc_stats_command = "!dl"
        irc_target_channel_or_nick = "#mg-chat"

        if irc_client and irc_client.connection.is_connected():
            try:
                irc_client.connection.privmsg(irc_target_channel_or_nick, irc_stats_command)
                await ctx.send(f"📈 Anfrage für Download-Statistiken an IRC gesendet: `{irc_stats_command}`")
                logger.info(f"Download-Statistik-Befehl '{irc_stats_command}' an IRC Channel/Nick '{irc_target_channel_or_nick}' gesendet.")
            except Exception as e:
                logger.error(f"Fehler beim Senden der IRC-Statistikanfrage: {e}")
                await ctx.send("❌ Unerwarteter Fehler beim Senden der Statistik-Anfrage an IRC.")
        else:
            await ctx.send("❌ Der Bot ist nicht mit IRC verbunden. Statistik-Anfrage konnte nicht gesendet werden.")

    @bot.command(name="req")
    async def req_irc(ctx: commands.Context, *, request_text: str) -> None:
        """
        Stellt eine Anfrage im IRC.
        
        Args:
            ctx: Der Command-Kontext
            request_text: Der Titel der Anfrage
            
        Usage: !req <Titel der Anfrage>
        """
        # Prüfe ob User den Command verwenden darf
        if not config_manager.is_user_allowed_for_command(ctx.author.id, "req"):
            await ctx.send("❌ Du hast keine Berechtigung, diesen Befehl zu verwenden.", ephemeral=True)
            return
        
        DISCORD_CHANNEL_ID = config_manager.load_config("DISCORD_CHANNEL_ID")
        if DISCORD_CHANNEL_ID and ctx.channel.id != int(DISCORD_CHANNEL_ID):
            await ctx.send(f"Dieser Befehl kann nur in <#{DISCORD_CHANNEL_ID}> verwendet werden.", ephemeral=True)
            return

        irc_request_command = f"!req {request_text}"
        irc_target_channel_or_nick = "#mg-lounge" # Standardkanal für Anfragen

        # Prüfe IRC-Verbindung mit robusterer Fehlerbehandlung
        if not irc_client:
            logger.warning("IRC-Client-Instanz existiert nicht.")
            await ctx.send("❌ Der Bot ist nicht mit IRC verbunden. IRC-Client wurde nicht initialisiert.")
            return
        
        if not hasattr(irc_client, 'connection') or irc_client.connection is None:
            logger.warning("IRC-Client-Verbindung existiert nicht.")
            await ctx.send("❌ Der Bot ist nicht mit IRC verbunden. IRC-Verbindung wurde nicht hergestellt.")
            return
        
        # Prüfe Verbindung mit mehreren Methoden
        is_connected = False
        try:
            # Methode 1: is_connected() wenn verfügbar
            if hasattr(irc_client.connection, 'is_connected'):
                is_connected = irc_client.connection.is_connected()
            # Methode 2: Prüfe connected_event als Fallback
            elif hasattr(irc_client, 'connected_event'):
                is_connected = irc_client.connected_event.is_set()
            else:
                # Methode 3: Prüfe ob connection existiert und nicht None ist
                is_connected = irc_client.connection is not None
        except Exception as e:
            logger.error(f"Fehler beim Prüfen der IRC-Verbindung: {e}", exc_info=True)
            # Versuche connected_event als Fallback
            try:
                if hasattr(irc_client, 'connected_event'):
                    is_connected = irc_client.connected_event.is_set()
                else:
                    is_connected = False
            except:
                is_connected = False

        if is_connected:
            # Prüfe Identifikationsstatus und versuche ggf. automatisch zu identifizieren
            is_identified = getattr(irc_client, 'is_identified', None)
            
            # Wenn nicht identifiziert (False) oder Status unbekannt (None), versuche Identifikation
            if is_identified is False or (is_identified is None and hasattr(irc_client, 'irc_password') and irc_client.irc_password):
                logger.info("Versuche automatische Identifikation bei NickServ...")
                try:
                    irc_client.connection.privmsg("NickServ", f"IDENTIFY {irc_client.irc_password}")
                    # Setze Status auf None (unbekannt), wird durch NickServ-Antwort aktualisiert
                    irc_client.is_identified = None
                    logger.info("Identifikationsanfrage an NickServ gesendet.")
                    # Warte kurz, damit NickServ antworten kann
                    await asyncio.sleep(2)
                    # Prüfe erneut den Status
                    is_identified = getattr(irc_client, 'is_identified', None)
                except Exception as ident_error:
                    logger.error(f"Fehler bei automatischer Identifikation: {ident_error}")
            
            # Prüfe Identifikationsstatus nach automatischer Identifikation
            # Blockiere, wenn explizit als nicht identifiziert markiert (False)
            # Wenn None (unbekannt) nach automatischer Identifikation, blockiere auch (sicherer)
            if is_identified is False or (is_identified is None and hasattr(irc_client, 'irc_password') and irc_client.irc_password):
                logger.warning("IRC-Client ist verbunden, aber nicht bei NickServ identifiziert.")
                # Prüfe, ob es ein Problem mit dem Nick ist
                current_nick = None
                try:
                    if hasattr(irc_client.connection, 'get_nickname'):
                        current_nick = irc_client.connection.get_nickname()
                    elif hasattr(irc_client.connection, 'nick'):
                        current_nick = irc_client.connection.nick
                except:
                    pass
                
                error_msg = "❌ Der Bot ist mit IRC verbunden, aber nicht bei NickServ identifiziert."
                if current_nick:
                    error_msg += f"\n\n**Mögliche Ursachen:**"
                    error_msg += f"\n• Der IRC-Nick **'{current_nick}'** ist nicht bei NickServ registriert"
                    error_msg += f"\n• Das IRC-Passwort ist falsch"
                    error_msg += f"\n• Der Nick wurde geändert, aber nicht registriert"
                    error_msg += f"\n\n**Lösung:**"
                    error_msg += f"\n1. Registriere den Nick '{current_nick}' bei NickServ (z.B. `/msg NickServ REGISTER <password> <email>`)"
                    error_msg += f"\n2. Oder ändere den IRC-Nick in der Konfiguration zu einem bereits registrierten Nick"
                    error_msg += f"\n3. Prüfe das IRC-Passwort in der Web-UI Konfiguration"
                else:
                    error_msg += "\n\nBitte prüfe das IRC-Passwort und den IRC-Nick in der Konfiguration."
                await ctx.send(error_msg)
                return
            
            try:
                irc_client.connection.privmsg(irc_target_channel_or_nick, irc_request_command)
                await ctx.send(f"✅ Deine Anfrage wurde an IRC gesendet: `{request_text}`")
                logger.info(f"Anfrage-Befehl '{irc_request_command}' an IRC Channel '{irc_target_channel_or_nick}' gesendet.")
            except Exception as e:
                logger.error(f"Fehler beim Senden der IRC-Anfrage: {e}", exc_info=True)
                error_msg = str(e)
                if "not identified" in error_msg.lower() or "not registered" in error_msg.lower():
                    # Markiere als nicht identifiziert
                    irc_client.is_identified = False
                    await ctx.send("❌ Der Bot ist nicht bei NickServ identifiziert. Bitte prüfe das IRC-Passwort in der Konfiguration.")
                else:
                    await ctx.send(f"❌ Unerwarteter Fehler beim Senden der Anfrage an IRC: {error_msg}")
        else:
            logger.warning(f"IRC-Client ist nicht verbunden. is_connected() = {is_connected}")
            await ctx.send("❌ Der Bot ist nicht mit IRC verbunden. Anfrage konnte nicht gesendet werden.")


