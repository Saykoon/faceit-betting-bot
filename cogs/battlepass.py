from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite
import discord
from discord import app_commands
from discord.ext import commands, tasks

import db
from config import config

logger = logging.getLogger(__name__)


# ── BPReward dataclass ────────────────────────────────────────

@dataclass
class BPReward:
    level: int
    coins: int = 0
    cases: int = 0  # drop cases granted
    multiplier: float | None = None
    multiplier_hours: int = 0
    title_key: str | None = None  # key into SHOP_TITLES
    label: str = ""


# ── 30-level reward table ────────────────────────────────────

BP_REWARDS: dict[int, BPReward] = {
    1:  BPReward(1,  coins=200,  label="200 coins"),
    2:  BPReward(2,  coins=200,  label="200 coins"),
    3:  BPReward(3,  cases=1,    label="1 drop case"),
    4:  BPReward(4,  coins=300,  label="300 coins"),
    5:  BPReward(5,  multiplier=1.5, multiplier_hours=12, label="x1.5 (12h)"),
    6:  BPReward(6,  coins=300,  label="300 coins"),
    7:  BPReward(7,  coins=400,  label="400 coins"),
    8:  BPReward(8,  cases=1,    label="1 drop case"),
    9:  BPReward(9,  coins=400,  label="400 coins"),
    10: BPReward(10, title_key="bp_scout", label="🔭 Scout"),
    11: BPReward(11, coins=500,  label="500 coins"),
    12: BPReward(12, coins=500,  label="500 coins"),
    13: BPReward(13, cases=2,    label="2 drop cases"),
    14: BPReward(14, coins=600,  label="600 coins"),
    15: BPReward(15, multiplier=2.0, multiplier_hours=24, label="x2.0 (24h)"),
    16: BPReward(16, coins=600,  label="600 coins"),
    17: BPReward(17, coins=700,  label="700 coins"),
    18: BPReward(18, cases=2,    label="2 drop cases"),
    19: BPReward(19, coins=700,  label="700 coins"),
    20: BPReward(20, title_key="bp_warrior", label="⚔️ Season Warrior"),
    21: BPReward(21, coins=800,  label="800 coins"),
    22: BPReward(22, cases=3,    label="3 drop cases"),
    23: BPReward(23, coins=1000, label="1000 coins"),
    24: BPReward(24, multiplier=2.5, multiplier_hours=24, label="x2.5 (24h)"),
    25: BPReward(25, title_key="bp_elite", label="🌟 Elite"),
    26: BPReward(26, coins=1000, label="1000 coins"),
    27: BPReward(27, cases=3,    label="3 drop cases"),
    28: BPReward(28, coins=1500, label="1500 coins"),
    29: BPReward(29, multiplier=3.0, multiplier_hours=48, label="x3.0 (48h)"),
    30: BPReward(30, title_key="bp_champion", label="🏆 Season Champion"),
}


# ── XP formula ────────────────────────────────────────────────

def calculate_bp_xp(
    kills: int,
    player_won: bool,
    challenges_completed: int,
) -> int:
    xp = 50  # participation
    if player_won:
        xp += 30
    xp += min(kills, 30) * 2
    xp += challenges_completed * 10
    return xp


# ── Helpers ───────────────────────────────────────────────────

def _progress_bar(current: int, total: int, width: int = 12) -> str:
    filled = int((current / max(total, 1)) * width)
    return "▓" * filled + "░" * (width - filled)


async def _grant_bp_reward(discord_id: str, reward: BPReward) -> None:
    """Dispatch the correct DB call based on reward type."""
    if reward.coins:
        await db.grant_reward(discord_id, reward.coins, f"BP Level {reward.level}")
    if reward.cases:
        await db.add_drop_case(discord_id, reward.cases)
    if reward.multiplier is not None:
        await db.add_multiplier(discord_id, reward.multiplier, reward.multiplier_hours)
    if reward.title_key:
        async with aiosqlite.connect(config.DATABASE_PATH) as conn:
            await conn.execute(
                "INSERT OR IGNORE INTO inventory (discord_id, title_key, source) "
                "VALUES (?, ?, 'battlepass')",
                (discord_id, reward.title_key),
            )
            await conn.commit()


def _build_bp_embed(
    season: dict,
    level: int,
    xp: int,
    claimed: set[int],
    user: discord.User | discord.Member,
) -> discord.Embed:
    ends_at = datetime.fromisoformat(season["ends_at"]).replace(tzinfo=timezone.utc)
    ends_ts = int(ends_at.timestamp())

    if level < db.MAX_BP_LEVEL:
        xp_for_next = db.LEVEL_THRESHOLDS[level + 1]
        xp_floor = db.LEVEL_THRESHOLDS[level]
        xp_needed = xp_for_next - xp_floor
        xp_in_level = xp - xp_floor
        bar = _progress_bar(xp_in_level, xp_needed)
        progress_line = f"XP: **{xp_in_level}/{xp_needed}** {bar}"
    else:
        progress_line = "**MAX LEVEL!**"

    embed = discord.Embed(
        title=f"Battle Pass — Season {season['season_num']}",
        description=(
            f"Level: **{level}/{db.MAX_BP_LEVEL}**\n"
            f"{progress_line}\n"
            f"Season ends: <t:{ends_ts}:R> (<t:{ends_ts}:f>)"
        ),
        color=discord.Color.from_rgb(100, 200, 255),
    )

    def reward_line(lvl: int) -> str:
        r = BP_REWARDS.get(lvl)
        if lvl in claimed:
            status = "✅"
        elif lvl <= level:
            status = "🔓"
        else:
            status = "🔒"
        label = r.label if r else "—"
        return f"{status} **{lvl}.** {label}"

    for chunk_start, chunk_end in [(1, 10), (11, 20), (21, 30)]:
        lines = [reward_line(lvl) for lvl in range(chunk_start, chunk_end + 1)]
        embed.add_field(
            name=f"Levels {chunk_start}–{chunk_end}",
            value="\n".join(lines),
            inline=False,
        )

    embed.add_field(
        name="Claiming Rewards",
        value="Use `/bpclaim <level>` to claim a reward.",
        inline=False,
    )
    embed.set_footer(text=f"Total XP this season: {xp:,}")
    return embed


# ── Cog ───────────────────────────────────────────────────────

class BattlePassCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._season_watchdog.start()

    def cog_unload(self) -> None:
        self._season_watchdog.cancel()

    # ── Season rotation watchdog ──────────────────────────────
    @tasks.loop(minutes=30)
    async def _season_watchdog(self) -> None:
        season = await db.get_active_season()
        if season is None:
            await db.create_new_season(season_num=1)
            logger.info("Battle Pass: created first season.")
            return

        ends_at = datetime.fromisoformat(season["ends_at"]).replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) >= ends_at:
            await db.close_active_season(season["id"])
            next_num = season["season_num"] + 1
            await db.create_new_season(season_num=next_num)
            logger.info(
                "Battle Pass: season %s expired -> season %s started.",
                season["season_num"], next_num,
            )
            channel_id = int(config.BETTING_CHANNEL_ID)
            channel = self.bot.get_channel(channel_id)
            if channel:
                embed = discord.Embed(
                    title="🎖️ Battle Pass: Season Change!",
                    description=(
                        f"Season **{season['season_num']}** has ended!\n"
                        f"Season **{next_num}** has started! All progress has been reset.\n\n"
                        f"Use `/battlepass` to begin."
                    ),
                    color=discord.Color.from_rgb(100, 200, 255),
                )
                await channel.send(embed=embed)

    @_season_watchdog.before_loop
    async def _before_watchdog(self) -> None:
        await self.bot.wait_until_ready()

    # ── /battlepass ───────────────────────────────────────────
    @app_commands.command(
        name="battlepass",
        description="View Battle Pass progress and season rewards",
    )
    @app_commands.describe(user="Whose progress to view (default: your own)")
    async def battlepass(self, interaction: discord.Interaction, user: discord.Member | None = None) -> None:
        target = user or interaction.user
        discord_id = str(target.id)
        await db.ensure_user_exists(discord_id)

        season = await db.get_active_season()
        if season is None:
            await interaction.response.send_message(
                "Battle Pass is not active right now.", ephemeral=True
            )
            return

        progress = await db.get_or_create_bp_progress(discord_id, season["id"])
        xp = progress["xp"]
        level = progress["level"]
        claimed = set(
            int(x) for x in progress["claimed_levels"].split(",") if x
        )

        embed = _build_bp_embed(season, level, xp, claimed, target)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── /bpclaim ──────────────────────────────────────────────
    @app_commands.command(
        name="bpclaim",
        description="Claim a Battle Pass level reward",
    )
    @app_commands.describe(level="Level number (1-30)")
    async def bpclaim(self, interaction: discord.Interaction, level: int) -> None:
        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        if level < 1 or level > db.MAX_BP_LEVEL:
            await interaction.response.send_message(
                f"Level must be between 1 and {db.MAX_BP_LEVEL}.", ephemeral=True
            )
            return

        season = await db.get_active_season()
        if season is None:
            await interaction.response.send_message(
                "Battle Pass is not active right now.", ephemeral=True
            )
            return

        progress = await db.get_or_create_bp_progress(discord_id, season["id"])
        current_level = progress["level"]
        claimed = set(int(x) for x in progress["claimed_levels"].split(",") if x)

        if level > current_level:
            await interaction.response.send_message(
                f"You haven't reached level **{level}** yet! (current: **{current_level}**)",
                ephemeral=True,
            )
            return

        if level in claimed:
            await interaction.response.send_message(
                f"Reward for level **{level}** already claimed!", ephemeral=True
            )
            return

        reward = BP_REWARDS.get(level)
        if not reward:
            await interaction.response.send_message(
                f"No reward defined for level {level}.", ephemeral=True
            )
            return

        await _grant_bp_reward(discord_id, reward)
        claimed.add(level)
        await db.update_bp_claimed_levels(
            discord_id, season["id"], ",".join(str(l) for l in sorted(claimed))
        )

        embed = discord.Embed(
            title=f"Level {level} Reward Claimed!",
            description=reward.label,
            color=discord.Color.green(),
        )
        if reward.title_key:
            from cogs.shop import SHOP_TITLES
            title = SHOP_TITLES.get(reward.title_key)
            if title:
                embed.add_field(
                    name="New Title",
                    value=(
                        f"{title.emoji} **{title.name}** added to your collection!\n"
                        f"Use `/title {title.name}` to equip it."
                    ),
                    inline=False,
                )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ── /bpleaderboard ────────────────────────────────────────
    @app_commands.command(
        name="bpleaderboard",
        description="Top players by Battle Pass level",
    )
    async def bpleaderboard(self, interaction: discord.Interaction) -> None:
        season = await db.get_active_season()
        if season is None:
            await interaction.response.send_message(
                "Battle Pass is not active right now.", ephemeral=True
            )
            return

        rows = await db.get_bp_leaderboard(season["id"], limit=10)
        medals = ["🥇", "🥈", "🥉"]
        lines: list[str] = []
        for i, row in enumerate(rows):
            medal = medals[i] if i < 3 else f"**{i + 1}.**"
            lines.append(
                f"{medal} <@{row['discord_id']}> — "
                f"Level **{row['level']}** ({row['xp']:,} XP)"
            )

        embed = discord.Embed(
            title=f"Battle Pass — Season {season['season_num']} — Top 10",
            description="\n".join(lines) if lines else "No data.",
            color=discord.Color.from_rgb(100, 200, 255),
        )
        await interaction.response.send_message(embed=embed)

    # ── /newseason (admin) ────────────────────────────────────
    @app_commands.command(
        name="newseason",
        description="[Admin] Force-start a new Battle Pass season",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def newseason(self, interaction: discord.Interaction) -> None:
        season = await db.get_active_season()
        if season:
            await db.close_active_season(season["id"])
            old_num = season["season_num"]
        else:
            old_num = 0

        next_num = old_num + 1
        new_season = await db.create_new_season(season_num=next_num)
        ends_at = datetime.fromisoformat(new_season["ends_at"]).replace(tzinfo=timezone.utc)
        ends_ts = int(ends_at.timestamp())
        await interaction.response.send_message(
            f"Season **{next_num}** started! Ends: <t:{ends_ts}:F>",
            ephemeral=True,
        )

    @newseason.error
    async def newseason_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message(
                "Only administrators can use this command.", ephemeral=True
            )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BattlePassCog(bot))
