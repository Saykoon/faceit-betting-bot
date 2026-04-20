from __future__ import annotations

import colorsys
import logging
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands, tasks

import db

logger = logging.getLogger(__name__)


# ── Legendary role color gradient ─────────────────────────

# 12 colors forming a smooth gradient loop
LEGENDARY_GRADIENT: list[discord.Color] = []
for _i in range(12):
    _r, _g, _b = colorsys.hsv_to_rgb(_i / 12, 1.0, 1.0)
    LEGENDARY_GRADIENT.append(discord.Color.from_rgb(int(_r * 255), int(_g * 255), int(_b * 255)))


# ── Achievement definitions ──────────────────────────────────


@dataclass
class Achievement:
    name: str
    emoji: str
    coins: int
    title: str  # title awarded when unlocked (shown in /profile)
    description: str


# key -> Achievement
# Each has a check function that takes player_stats dict and returns bool
ACHIEVEMENTS: dict[str, Achievement] = {
    # Matches played
    "matches_5": Achievement("Rookie", "🐣", 500, "Rookie", "Play 5 matches"),
    "matches_25": Achievement("Veteran", "⭐", 2000, "Veteran", "Play 25 matches"),
    "matches_100": Achievement("Legend", "🌟", 5000, "Legend", "Play 100 matches"),
    # Wins
    "wins_1": Achievement("First Blood", "🩸", 200, "First Blood", "Win 1 match"),
    "wins_10": Achievement("Winner", "🏅", 1500, "Winner", "Win 10 matches"),
    "wins_50": Achievement("Unstoppable", "👑", 5000, "Unstoppable", "Win 50 matches"),
    # Total kills
    "kills_500": Achievement("Hunter", "🎯", 1000, "Hunter", "Get 500 total kills"),
    "kills_2000": Achievement("Terminator", "🤖", 3000, "Terminator", "Get 2000 total kills"),
    "kills_5000": Achievement("Reaper", "💀", 10000, "Reaper", "Get 5000 total kills"),
    # Daily challenges
    "daily_all": Achievement("Grinder", "💼", 1000, "Grinder", "Complete all daily challenges in one day"),
    "streak_7": Achievement("No Days Off", "🔥", 3000, "No Days Off", "Complete daily challenges 7 days in a row"),
    "streak_30": Achievement("Marathon", "🏃", 10000, "Marathon", "Complete daily challenges 30 days in a row"),
    # Unique feats
    "ace_5": Achievement("Ace Machine", "💎", 2000, "Ace Machine", "Get 25+ kills 5 times"),
    "wall_10": Achievement("Iron Wall", "🏰", 2000, "Iron Wall", "Finish with < 10 deaths 10 times"),
    "assists_100": Achievement("Philanthropist", "🤲", 1000, "Philanthropist", "Get 100 total assists"),
    # Multiplier rewards (special)
    "top_fragger_3": Achievement("Frag Machine", "⚙️", 1500, "Frag Machine", "Be top fragger 3 times"),
}

# Multiplier rewards: achievement_key -> (multiplier, hours)
ACHIEVEMENT_MULTIPLIERS: dict[str, tuple[float, int]] = {
    "matches_25": (1.5, 24),     # x1.5 for 24h
    "wins_50": (2.0, 24),        # x2 for 24h
    "kills_2000": (1.5, 24),     # x1.5 for 24h
    "streak_7": (2.0, 48),       # x2 for 48h
    "streak_30": (3.0, 72),      # x3 for 72h
    "matches_100": (2.0, 48),    # x2 for 48h
}


def check_achievements(stats: dict) -> list[str]:
    """Return list of achievement keys that should be unlocked based on stats."""
    unlockable: list[str] = []

    checks: dict[str, bool] = {
        "matches_5": stats["total_matches"] >= 5,
        "matches_25": stats["total_matches"] >= 25,
        "matches_100": stats["total_matches"] >= 100,
        "wins_1": stats["total_wins"] >= 1,
        "wins_10": stats["total_wins"] >= 10,
        "wins_50": stats["total_wins"] >= 50,
        "kills_500": stats["total_kills"] >= 500,
        "kills_2000": stats["total_kills"] >= 2000,
        "kills_5000": stats["total_kills"] >= 5000,
        "ace_5": stats["times_25_kills"] >= 5,
        "wall_10": stats["times_low_deaths"] >= 10,
        "assists_100": stats["total_assists"] >= 100,
        "top_fragger_3": stats["times_top_fragger"] >= 3,
        # daily_all and streaks are checked separately
    }

    for key, condition in checks.items():
        if condition:
            unlockable.append(key)

    return unlockable


async def process_achievements(
    discord_id: str,
    stats: dict,
    extra_keys: list[str] | None = None,
) -> list[tuple[str, Achievement]]:
    """Check and unlock any new achievements. Returns newly unlocked ones."""
    already = await db.get_unlocked_achievements(discord_id)
    candidates = check_achievements(stats)
    if extra_keys:
        candidates.extend(extra_keys)

    newly_unlocked: list[tuple[str, Achievement]] = []

    for key in candidates:
        if key in already or key not in ACHIEVEMENTS:
            continue
        achievement = ACHIEVEMENTS[key]
        unlocked = await db.unlock_achievement(discord_id, key)
        if unlocked:
            # Grant coins
            await db.grant_reward(
                discord_id, achievement.coins,
                f"Achievement: {achievement.name}",
            )
            # Grant multiplier if applicable
            if key in ACHIEVEMENT_MULTIPLIERS:
                mult, hours = ACHIEVEMENT_MULTIPLIERS[key]
                await db.add_multiplier(discord_id, mult, hours)

            newly_unlocked.append((key, achievement))
            logger.info(
                "Achievement unlocked for %s: %s (+%d coins)",
                discord_id, achievement.name, achievement.coins,
            )

    return newly_unlocked


def create_achievement_unlock_embed(
    nickname: str,
    unlocked: list[tuple[str, Achievement]],
) -> discord.Embed:
    """Embed announcing newly unlocked achievements."""
    embed = discord.Embed(
        title=f"New Achievements — {nickname}!",
        color=discord.Color.gold(),
    )
    for key, ach in unlocked:
        value = f"+**{ach.coins}** coins  |  Title: **{ach.title}**"
        if key in ACHIEVEMENT_MULTIPLIERS:
            mult, hours = ACHIEVEMENT_MULTIPLIERS[key]
            value += f"\n+Multiplier **x{mult}** for **{hours}h** (use `/activate`)"
        embed.add_field(
            name=f"{ach.emoji} {ach.name}",
            value=value,
            inline=False,
        )
    return embed


# ── Cog ──────────────────────────────────────────────────────


class AchievementsCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._gradient_index = 0
        self._legendary_color_loop.start()

    def cog_unload(self) -> None:
        self._legendary_color_loop.cancel()

    @tasks.loop(seconds=10)
    async def _legendary_color_loop(self) -> None:
        """Cycle through rainbow colors for all legendary title roles."""
        color = LEGENDARY_GRADIENT[self._gradient_index % len(LEGENDARY_GRADIENT)]
        self._gradient_index += 1

        for guild in self.bot.guilds:
            for role in guild.roles:
                if role.name.startswith(TITLE_ROLE_PREFIX) and role.members:
                    # Check if this is a legendary role by checking any member's title
                    if "GRADIENT" in role.name:
                        try:
                            await role.edit(color=color)
                        except discord.HTTPException:
                            pass

    @_legendary_color_loop.before_loop
    async def _before_legendary_loop(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(
        name="achievements",
        description="Global achievements and progress",
    )
    async def achievements_list(self, interaction: discord.Interaction) -> None:
        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)
        stats = await db.get_player_stats(discord_id)
        unlocked = await db.get_unlocked_achievements(discord_id)

        lines: list[str] = []
        for key, ach in ACHIEVEMENTS.items():
            check = "✅" if key in unlocked else "⬜"
            progress = _get_progress(key, stats)
            lines.append(
                f"{check} {ach.emoji} **{ach.name}** — +{ach.coins} coins\n"
                f"  _{ach.description}_  {progress}"
            )

        done = sum(1 for k in ACHIEVEMENTS if k in unlocked)
        embed = discord.Embed(
            title="Global Achievements",
            description=(
                f"Unlocked: **{done}/{len(ACHIEVEMENTS)}**\n\n"
                + "\n\n".join(lines)
            ),
            color=discord.Color.gold(),
        )
        embed.set_footer(text="Achievements are permanent")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(
        name="title",
        description="Set a title from your unlocked achievements or collection",
    )
    @app_commands.describe(name="Title name (or 'none'/'remove' to unequip)")
    async def set_title(self, interaction: discord.Interaction, name: str) -> None:
        discord_id = str(interaction.user.id)
        member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None

        if name.lower() in ("none", "remove"):
            # Deactivate stattrack if it was active
            current_title = (await db.get_user(discord_id)).get("title", "")
            if current_title == "STATTRACK":
                await db.deactivate_stattrack(discord_id)
            await db.set_title(discord_id, None)
            if member:
                await _remove_title_display(member)
            await interaction.response.send_message(
                "Title removed.", ephemeral=True
            )
            return

        # Collect all valid titles: from achievements + from inventory (shop/lootbox)
        valid_titles: dict[str, str] = {}  # display_name -> source
        title_emojis: dict[str, str] = {}  # display_name -> emoji
        title_rarities: dict[str, str] = {}  # display_name -> rarity

        # Achievement titles
        unlocked = await db.get_unlocked_achievements(discord_id)
        for k in unlocked:
            if k in ACHIEVEMENTS:
                valid_titles[ACHIEVEMENTS[k].title] = "achievement"
                title_emojis[ACHIEVEMENTS[k].title] = ACHIEVEMENTS[k].emoji
                title_rarities[ACHIEVEMENTS[k].title] = "achievement"

        # Shop/lootbox titles
        from cogs.shop import SHOP_TITLES
        inventory = await db.get_inventory(discord_id)
        for item in inventory:
            key = item["title_key"]
            if key in SHOP_TITLES:
                valid_titles[SHOP_TITLES[key].name] = item["source"]
                title_emojis[SHOP_TITLES[key].name] = SHOP_TITLES[key].emoji
                title_rarities[SHOP_TITLES[key].name] = SHOP_TITLES[key].rarity

        if name not in valid_titles:
            available = ", ".join(f"**{t}**" for t in valid_titles) if valid_titles else "none yet"
            await interaction.response.send_message(
                f"Title **{name}** is not available.\n"
                f"Available titles: {available}",
                ephemeral=True,
            )
            return

        # Deactivate stattrack if switching away from it
        current_title = (await db.get_user(discord_id)).get("title", "")
        if current_title == "STATTRACK" and name != "STATTRACK":
            await db.deactivate_stattrack(discord_id)

        # Activate stattrack if setting it
        is_stattrack = name == "STATTRACK"
        if is_stattrack:
            await db.activate_stattrack(discord_id)

        await db.set_title(discord_id, name)

        # Apply nickname and role
        warnings: list[str] = []
        if member:
            emoji = title_emojis.get(name, "")
            rarity = title_rarities.get(name, "common")
            display_name = f"STATTRACK (0)" if is_stattrack else name
            warnings = await _apply_title_display(member, display_name, emoji, rarity)

        msg = f"Title set: **{name}**"
        if is_stattrack:
            msg += "\n⚡ Kill counter reset and activated!"
        if warnings:
            msg += "\n\n⚠️ " + "\n⚠️ ".join(warnings)
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(
        name="activate",
        description="View your active multipliers",
    )
    async def activate(self, interaction: discord.Interaction) -> None:
        discord_id = str(interaction.user.id)
        mult = await db.get_active_multiplier(discord_id)

        if mult > 1.0:
            await interaction.response.send_message(
                f"You have an active multiplier **x{mult}** on daily challenges!",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "No active multipliers.\n"
                "Multipliers are granted automatically for unlocking achievements.",
                ephemeral=True,
            )


def _get_progress(key: str, stats: dict) -> str:
    """Return progress string like (3/5)."""
    progress_map: dict[str, tuple[str, int]] = {
        "matches_5": ("total_matches", 5),
        "matches_25": ("total_matches", 25),
        "matches_100": ("total_matches", 100),
        "wins_1": ("total_wins", 1),
        "wins_10": ("total_wins", 10),
        "wins_50": ("total_wins", 50),
        "kills_500": ("total_kills", 500),
        "kills_2000": ("total_kills", 2000),
        "kills_5000": ("total_kills", 5000),
        "ace_5": ("times_25_kills", 5),
        "wall_10": ("times_low_deaths", 10),
        "assists_100": ("total_assists", 100),
        "top_fragger_3": ("times_top_fragger", 3),
        "streak_7": ("daily_streak", 7),
        "streak_30": ("daily_streak", 30),
    }

    if key in progress_map:
        stat_key, target = progress_map[key]
        current = min(stats.get(stat_key, 0), target)
        return f"(`{current}/{target}`)"
    return ""


TITLE_ROLE_PREFIX = "🏷️ "


TITLE_ROLE_COLORS: dict[str, discord.Color] = {
    "mil_spec": discord.Color.blue(),
    "restricted": discord.Color.purple(),
    "classified": discord.Color.fuchsia(),
    "covert": discord.Color.red(),
    "gold": discord.Color.gold(),
    "legendary": discord.Color.from_rgb(255, 125, 0),
    "battlepass": discord.Color.from_rgb(100, 200, 255),
    "achievement": discord.Color.green(),
}


# Higher index = higher position below bot role
# gold is highest (offset 1 from bot), mil_spec is lowest (offset 6)
RARITY_POSITION_OFFSET: dict[str, int] = {
    "legendary": 1,
    "battlepass": 2,
    "gold": 3,
    "covert": 4,
    "classified": 5,
    "restricted": 6,
    "mil_spec": 7,
    "achievement": 8,
}


async def _get_or_create_title_role(
    guild: discord.Guild, title_name: str, emoji: str, rarity: str = "mil_spec",
) -> discord.Role:
    """Find or create a role for the given title, positioned by rarity below bot's top role."""
    role_name = f"{TITLE_ROLE_PREFIX}{emoji} {title_name}"
    bot_top = guild.me.top_role.position if guild.me else 7
    offset = RARITY_POSITION_OFFSET.get(rarity, 6)
    target_pos = max(bot_top - offset, 1)

    # Look for existing role
    for role in guild.roles:
        if role.name == role_name:
            if role.position != target_pos:
                try:
                    await role.edit(position=target_pos)
                except discord.HTTPException:
                    pass
            return role

    color = TITLE_ROLE_COLORS.get(rarity, discord.Color.light_grey())
    role = await guild.create_role(
        name=role_name,
        color=color,
        hoist=True,
        mentionable=False,
        reason=f"Title role: {title_name} ({rarity})",
    )
    try:
        await role.edit(position=target_pos)
    except discord.HTTPException:
        logger.warning("Could not reposition role %s", role_name)
    return role


async def _remove_title_display(member: discord.Member) -> None:
    """Remove title nickname suffix and any title roles from member."""
    # Remove title roles
    title_roles = [r for r in member.roles if r.name.startswith(TITLE_ROLE_PREFIX)]
    if title_roles:
        await member.remove_roles(*title_roles, reason="Title removed")

    # Reset nickname (remove title suffix)
    if member.nick and " | " in member.nick:
        base_name = member.nick.rsplit(" | ", 1)[0]
        try:
            await member.edit(nick=base_name if base_name != member.name else None)
        except discord.Forbidden:
            pass


async def _apply_title_display(
    member: discord.Member, title_name: str, emoji: str, rarity: str = "common",
) -> list[str]:
    """Set nickname with title and assign title role. Returns list of warnings."""
    warnings: list[str] = []

    # Remove old title roles first
    old_title_roles = [r for r in member.roles if r.name.startswith(TITLE_ROLE_PREFIX)]
    if old_title_roles:
        try:
            await member.remove_roles(*old_title_roles, reason="Title changed")
        except discord.Forbidden:
            pass

    # Set nickname: "Username | 🎮 Титул"
    base_name = member.nick.rsplit(" | ", 1)[0] if member.nick and " | " in member.nick else member.display_name
    suffix = f" | {emoji} {title_name}"
    max_base = 32 - len(suffix)
    if max_base < 1:
        # Title itself is too long, skip emoji
        suffix = f" | {title_name}"
        max_base = 32 - len(suffix)
    if max_base < 1:
        warnings.append("Title name is too long for the nickname.")
    else:
        new_nick = base_name[:max_base] + suffix
        try:
            await member.edit(nick=new_nick, reason=f"Title: {title_name}")
        except discord.Forbidden:
            logger.warning("Cannot change nickname for %s (missing permissions)", member)
            warnings.append("Could not change nickname — bot needs **Manage Nicknames** permission and a role above yours.")
        except discord.HTTPException as e:
            logger.warning("Cannot change nickname for %s: %s", member, e)
            warnings.append(f"Could not change nickname: {e}")

    # Assign title role
    try:
        role = await _get_or_create_title_role(member.guild, title_name, emoji, rarity)
        await member.add_roles(role, reason=f"Title: {title_name}")
    except discord.Forbidden:
        logger.warning("Cannot manage roles for %s (missing permissions)", member)
        warnings.append("Could not assign role — bot needs **Manage Roles** permission and a role above the created one.")

    return warnings


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AchievementsCog(bot))
