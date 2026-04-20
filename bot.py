import asyncio
import logging

import discord
from discord.ext import commands

from config import config
from faceit.client import FaceitClient
import db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("bot")


class BettingBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(command_prefix="!", intents=intents)
        self.faceit_client = FaceitClient()

    async def setup_hook(self) -> None:
        await db.init_db()
        logger.info("Database initialized.")

        await self.faceit_client.start()
        logger.info("FACEIT client started.")

        await self.load_extension("cogs.linking")
        await self.load_extension("cogs.economy")
        await self.load_extension("cogs.betting")
        await self.load_extension("cogs.rewards")
        await self.load_extension("cogs.achievements")
        await self.load_extension("cogs.shop")
        await self.load_extension("cogs.battlepass")
        logger.info("Cogs loaded.")

        # Global sync (can take up to 1h to propagate)
        await self.tree.sync()
        logger.info("Slash commands synced globally.")

    async def on_ready(self) -> None:
        # Guild-specific sync — instant update
        for guild in self.guilds:
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Slash commands synced to guild: %s (%s)", guild.name, guild.id)

        logger.info("Logged in as %s (ID: %s)", self.user, self.user.id)
        logger.info("Betting channel: %s", config.BETTING_CHANNEL_ID)

    async def close(self) -> None:
        await self.faceit_client.close()
        await super().close()


def main() -> None:
    bot = BettingBot()
    bot.run(config.DISCORD_TOKEN)


if __name__ == "__main__":
    main()
