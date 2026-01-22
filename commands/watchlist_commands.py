"""
Watchlist-bezogene Commands
"""
from discord import Embed
from discord.ext import commands
import logging

logger = logging.getLogger(__name__)

def setup_watchlist_commands(bot, config_manager, search_xrel_func):
    """Registriert alle Watchlist-bezogenen Commands"""
    
    @bot.command()
    async def watch(ctx, *, query: str):
        user_id = str(ctx.author.id)
        added = config_manager.add_watch(user_id, query)

        results, debug_msg = search_xrel_func(query)
        await ctx.send(debug_msg)  # Debug direkt im Discord

        if added:
            await ctx.send(f"✅ '{query}' wurde zu deiner Watchlist hinzugefügt.")
        else:
            await ctx.send(f"⚠️ '{query}' befindet sich bereits auf deiner Watchlist.")

        # Optional: wenn schon Treffer existieren, direkt Info anzeigen
        if results:
            # xREL API verwendet "link_href" statt "url"
            release_url = results[0].get('link_href') or results[0].get('url', 'N/A')
            await ctx.send(f"ℹ️ Hinweis: Es gibt bereits Releases auf xREL:\n{release_url}")

    @bot.command(name="unwatch")
    async def unwatch(ctx: commands.Context, *, title: str) -> None:
        """
        Entfernt einen Titel von deiner Watchlist.
        Case-insensitive und normalisiert Whitespace.
        
        Args:
            ctx: Der Command-Kontext
            title: Der Titel der entfernt werden soll
            
        Usage: !unwatch <Titel>
        """
        if config_manager is None:
            await ctx.send("❌ Konfiguration wird geladen. Versuche es in Kürze erneut.")
            return
        
        removed = config_manager.remove_watch(str(ctx.author.id), title)
        
        if removed:
            embed = Embed(
                title="Watchlist Update", 
                description=f"❌ **{title}** wurde von deiner Watchlist entfernt.", 
                color=0xff0000
            )
            await ctx.send(embed=embed)
        else:
            # Zeige ähnliche Titel falls vorhanden
            watchlist = config_manager.get_watchlist(str(ctx.author.id))
            if watchlist:
                similar = []
                title_lower = title.lower()
                for (db_title, _) in watchlist:
                    if title_lower in db_title.lower() or db_title.lower() in title_lower:
                        similar.append(db_title)
                
                if similar:
                    similar_list = "\n".join([f"• {t}" for t in similar[:5]])
                    embed = Embed(
                        title="❌ Titel nicht gefunden",
                        description=f"**'{title}'** wurde nicht in deiner Watchlist gefunden.\n\n**Ähnliche Titel:**\n{similar_list}\n\nVerwende: `!unwatch <exakter Titel>`",
                        color=0xff9900
                    )
                else:
                    embed = Embed(
                        title="❌ Titel nicht gefunden",
                        description=f"**'{title}'** wurde nicht in deiner Watchlist gefunden.\n\nVerwende `!watchlist` um alle Titel zu sehen.",
                        color=0xff9900
                    )
            else:
                embed = Embed(
                    title="❌ Titel nicht gefunden",
                    description=f"**'{title}'** wurde nicht gefunden. Deine Watchlist ist leer.",
                    color=0xff9900
                )
            await ctx.send(embed=embed)

    @bot.command(name="watchlist")
    async def watchlist(ctx: commands.Context) -> None:
        """
        Zeigt alle Titel auf deiner persönlichen Watchlist an.
        """
        if config_manager is None:
            await ctx.send("❌ Konfiguration wird geladen. Versuche es in Kürze erneut.")
            return
        items = config_manager.get_watchlist(str(ctx.author.id))
        if not items:
            embed = Embed(title="Deine Watchlist", description="📭 Deine Watchlist ist leer.", color=0xffff00)
            await ctx.send(embed=embed)
            return
        
        embed = Embed(title=f"Watchlist von {ctx.author.display_name}", color=0x00aaff)
        for i, (title, added_at) in enumerate(items, 1):
            added = added_at.split(".")[0] if isinstance(added_at, str) else str(added_at)
            embed.add_field(name=f"{i}. {title}", value=f"hinzugefügt am: {added}", inline=False)
        await ctx.send(embed=embed)


