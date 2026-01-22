"""
Webhook-bezogene Commands (n8n Integration)
"""
import aiohttp
import logging

logger = logging.getLogger(__name__)

def setup_webhook_commands(bot):
    """Registriert alle Webhook-bezogenen Commands"""
    
    @bot.command(name="pic")
    async def send_pic_prompt(ctx, *, prompt: str):
        KI_CHANNEL_ID = 1392614237142253598  # ID von #ki
        if ctx.channel.id != KI_CHANNEL_ID:
            await ctx.send(f"Dieser Befehl kann nur in <#{KI_CHANNEL_ID}> verwendet werden.", ephemeral=True)
            return

        WEBHOOK_URL = "https://n8n.soa666.de/webhook/pic-prompt"

        if not prompt:
            await ctx.send("❌ Bitte gib einen Prompt an. Beispiel: `!pic eine Katze im Weltraum`")
            return

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(WEBHOOK_URL, json={"prompt": prompt}) as resp:
                    if resp.status in (200, 204):
                        await ctx.send(f"✅ Prompt erfolgreich gesendet: `{prompt}`")
                    else:
                        await ctx.send(f"❌ Fehler beim Senden an den Webhook. Status: {resp.status}")
                        print(await resp.text())

        except Exception as e:
            await ctx.send("❌ Unerwarteter Fehler beim Senden des Prompts an den Webhook.")
            print(f"Fehler: {e}")

    @bot.command(name="dupe")
    async def send_dupe_prompt(ctx, *, prompt: str = None):
        DUPLIKATE_CHANNEL_ID = 1421145188750856333  # ID von #duplikate
        if ctx.channel.id != DUPLIKATE_CHANNEL_ID:
            await ctx.send(f"Dieser Befehl kann nur in <#{DUPLIKATE_CHANNEL_ID}> verwendet werden.")
            return

        WEBHOOK_URL = "https://n8n.soa666.de/webhook/duplikate"

        if not prompt:
            await ctx.send("❌ Bitte gib einen Prompt an. Beispiel: `!dupe Demon Slayer`")
            return

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(WEBHOOK_URL, json={"prompt": prompt}) as resp:
                    if resp.status in (200, 204):
                        await ctx.send(f"✅ Prompt erfolgreich gesendet: `{prompt}`")
                    else:
                        await ctx.send(f"❌ Fehler beim Senden an den Webhook. Status: {resp.status}")
                        print(await resp.text())

        except Exception as e:
            await ctx.send("❌ Unerwarteter Fehler beim Senden des Prompts an den Webhook.")
            print(f"Fehler: {e}")

    @bot.command(name="s")
    async def send_suche_prompt(ctx, *, prompt: str = None):
        SUCHE_CHANNEL_ID = 1386328194709196872  # ID von #irc
        if ctx.channel.id != SUCHE_CHANNEL_ID:
            await ctx.send(f"Dieser Befehl kann nur in <#{SUCHE_CHANNEL_ID}> verwendet werden.")
            return

        WEBHOOK_URL = "https://n8n.soa666.de/webhook/plexsuche"

        if not prompt:
            await ctx.send("❌ Bitte gib einen Prompt an. ")
            return

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(WEBHOOK_URL, json={"prompt": prompt}) as resp:
                    if resp.status in (200, 204):
                        await ctx.send(f"✅ Suche erfolgreich gesendet: `{prompt}`")
                    else:
                        await ctx.send(f"❌ Fehler beim Senden an den Webhook. Status: {resp.status}")
                        print(await resp.text())

        except Exception as e:
            await ctx.send("❌ Unerwarteter Fehler beim Senden des Prompts an den Webhook.")
            print(f"Fehler: {e}")

    @bot.command(name="ki")
    async def send_ki_prompt(ctx, *, prompt: str = None):
        KI_CHANNEL_ID = 1392614237142253598  # ID von #ki
        if ctx.channel.id != KI_CHANNEL_ID:
            await ctx.send(f"Dieser Befehl kann nur in <#{KI_CHANNEL_ID}> verwendet werden.")
            return

        WEBHOOK_URL = "https://n8n.soa666.de/webhook/ki"

        if not prompt:
            await ctx.send("❌ Bitte gib einen Prompt an. Beispiel: `!ki hallo ki`")
            return

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(WEBHOOK_URL, json={"prompt": prompt}) as resp:
                    if resp.status in (200, 204):
                        await ctx.send(f"✅ Nachricht erfolgreich gesendet: `{prompt}`")
                    else:
                        await ctx.send(f"❌ Fehler beim Senden an den Webhook. Status: {resp.status}")
                        print(await resp.text())

        except Exception as e:
            await ctx.send("❌ Unerwarteter Fehler beim Senden des Prompts an den Webhook.")
            print(f"Fehler: {e}")


