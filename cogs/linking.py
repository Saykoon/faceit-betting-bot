import discord
from discord import app_commands
from discord.ext import commands

import db
from faceit.client import FaceitClient


class LinkingCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.faceit: FaceitClient = bot.faceit_client  # type: ignore[attr-defined]

    @app_commands.command(
        name="linkfaceit",
        description="Link your Discord account to a FACEIT account",
    )
    @app_commands.describe(nickname="Your FACEIT nickname")
    async def link_faceit(self, interaction: discord.Interaction, nickname: str) -> None:
        await interaction.response.defer(ephemeral=True)

        # Check if this Discord user is already linked
        existing = await db.get_user(str(interaction.user.id))
        if existing and existing.get("faceit_player_id"):
            await interaction.followup.send(
                f"You are already linked to **{existing['faceit_nickname']}**. "
                "Use `/unlinkfaceit` first."
            )
            return

        # Validate nickname via FACEIT API
        player = await self.faceit.get_player_by_nickname(nickname)
        if not player:
            await interaction.followup.send(
                f"FACEIT player **{nickname}** not found. Check the spelling."
            )
            return

        # Try to link (UNIQUE constraint on faceit_player_id prevents duplicates)
        try:
            await db.link_user(str(interaction.user.id), player.player_id, player.nickname)
        except Exception:
            await interaction.followup.send(
                "This FACEIT account is already linked to another Discord user."
            )
            return

        await interaction.followup.send(
            f"Successfully linked to FACEIT account **{player.nickname}** "
            f"(`{player.player_id}`)."
        )

    @app_commands.command(
        name="unlinkfaceit",
        description="Unlink your FACEIT account",
    )
    async def unlink_faceit(self, interaction: discord.Interaction) -> None:
        await db.unlink_user(str(interaction.user.id))
        await interaction.response.send_message("FACEIT account unlinked.", ephemeral=True)

    @app_commands.command(
        name="profile",
        description="Show your linked FACEIT profile and balance",
    )
    @app_commands.describe(user="Whose profile to view (default: your own)")
    async def profile(self, interaction: discord.Interaction, user: discord.Member | None = None) -> None:
        target = user or interaction.user
        target_id = str(target.id)
        await db.ensure_user_exists(target_id)
        user_data = await db.get_user(target_id)

        if not user_data or not user_data.get("faceit_player_id"):
            msg = (
                f"{target.mention} doesn't have a linked FACEIT account."
                if user
                else "You don't have a linked FACEIT account. Use `/linkfaceit <nickname>`."
            )
            await interaction.response.send_message(msg, ephemeral=True)
            return

        nickname = user_data["faceit_nickname"]
        player_id = user_data["faceit_player_id"]
        balance = user_data["balance"]
        title = user_data.get("title")
        profile_url = f"https://www.faceit.com/en/players/{nickname}"

        display_name = target.display_name
        if title:
            title_display = title
            if title == "STATTRACK":
                st_kills = user_data.get("stattrack_kills", 0)
                title_display = f"STATTRACK ({st_kills:,})"
            display_name = f"{display_name}  —  {title_display}"

        embed = discord.Embed(
            title=f"Profile — {display_name}",
            color=discord.Color.orange(),
        )
        embed.add_field(name="FACEIT Nickname", value=f"[{nickname}]({profile_url})", inline=False)
        embed.add_field(name="Player ID", value=f"`{player_id}`", inline=False)
        embed.add_field(name="Balance", value=f"**{balance:,}** coins", inline=False)

        # Stats summary
        stats = await db.get_player_stats(target_id)
        if stats["total_matches"] > 0:
            unlocked = await db.get_unlocked_achievements(target_id)
            mult = await db.get_active_multiplier(target_id)
            stats_text = (
                f"Matches: **{stats['total_matches']}**  |  "
                f"Wins: **{stats['total_wins']}**\n"
                f"Kills: **{stats['total_kills']}**  |  "
                f"Achievements: **{len(unlocked)}/{len((await self._get_total_achievements()))}**"
            )
            if mult > 1.0:
                stats_text += f"\nMultiplier: **x{mult}**"
            embed.add_field(name="Stats", value=stats_text, inline=False)

        embed.set_thumbnail(url=target.display_avatar.url)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    @staticmethod
    async def _get_total_achievements() -> dict:
        from cogs.achievements import ACHIEVEMENTS
        return ACHIEVEMENTS


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(LinkingCog(bot))
