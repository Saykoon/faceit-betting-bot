from __future__ import annotations

import hashlib
import logging
import random
from dataclasses import dataclass
from datetime import date, timezone, datetime

import discord
from discord import app_commands
from discord.ext import commands

import db
from faceit.client import PlayerMatchStats

logger = logging.getLogger(__name__)

# How many challenges are active each day
DAILY_CHALLENGE_COUNT = 7


# ── Reward definitions ────────────────────────────────────────


@dataclass
class Reward:
    name: str
    emoji: str
    coins: int
    description: str


# Full pool of possible daily challenges
ALL_REWARDS: list[tuple[str, Reward]] = [
    # Participation & win
    ("played", Reward("Participation", "🎮", 50, "Played a match")),
    ("win", Reward("Victory", "🏆", 100, "Team won")),
    # Kill milestones
    ("kills_15", Reward("Killer", "🔥", 150, "15+ kills")),
    ("kills_20", Reward("Machine", "⚡", 200, "20+ kills")),
    ("kills_25", Reward("Ace", "💀", 350, "25+ kills")),
    # Performance
    ("top_fragger", Reward("Top Fragger", "👑", 200, "Most kills in the match")),
    ("kd_2", Reward("K/D King", "📈", 150, "K/D > 2.0")),
    ("low_deaths", Reward("Wall", "🛡️", 100, "Less than 10 deaths")),
    ("bottom_fragger", Reward("StRoGo", "🔒", 50, "Lowtab guardian — fewest kills in the match")),
    # Assists
    ("assists_10", Reward("Support", "🤝", 100, "10+ assists")),
    ("assists_15", Reward("Teammate", "💪", 200, "15+ assists")),
    # K/R Ratio
    ("kr_1", Reward("Impact", "💥", 150, "K/R > 1.0")),
    ("kr_1_3", Reward("Domination", "👊", 250, "K/R > 1.3")),
    # Combo challenges
    ("immortal", Reward("Immortal", "😇", 200, "Win + less than 10 deaths")),
    ("rambo", Reward("Rambo", "🪖", 150, "20+ kills and 15+ deaths")),
    ("perfect", Reward("Perfect Match", "✨", 400, "Win + K/D > 1.5 + 15+ kills")),
    # Funny / meme
    ("pacifist", Reward("Pacifist", "☮️", 50, "Less than 10 kills")),
    ("kamikaze", Reward("Kamikaze", "💣", 50, "20+ deaths")),
    ("zero_impact", Reward("Zero Impact", "🫥", 50, "Fewest assists in the match")),
    # Resilience
    ("survivor", Reward("Survivor", "🩹", 200, "Lost, but K/D > 1.5")),
]


def get_today_challenges() -> list[tuple[str, Reward]]:
    """Return a deterministic random subset of challenges for today.

    Uses the current UTC date as seed so every player sees the same set.
    """
    today = datetime.now(timezone.utc).date().isoformat()
    seed = int(hashlib.sha256(today.encode()).hexdigest(), 16)
    rng = random.Random(seed)
    selected = rng.sample(ALL_REWARDS, k=min(DAILY_CHALLENGE_COUNT, len(ALL_REWARDS)))
    return selected


def calculate_rewards(
    player_stats: PlayerMatchStats,
    all_stats: list[PlayerMatchStats],
    player_won: bool,
) -> list[tuple[str, Reward]]:
    """Determine which of today's challenges a player completed."""
    earned: list[tuple[str, Reward]] = []
    kills = player_stats.kills
    deaths = player_stats.deaths
    assists = player_stats.assists
    kd = kills / max(deaths, 1)
    kr = player_stats.kr_ratio

    # Max/min across all 10 players
    max_kills = max(s.kills for s in all_stats)
    min_kills = min(s.kills for s in all_stats)
    min_assists = min(s.assists for s in all_stats)

    today_keys = {k for k, _ in get_today_challenges()}

    checks: dict[str, bool] = {
        "played": True,
        "win": player_won,
        "kills_15": kills >= 15,
        "kills_20": kills >= 20,
        "kills_25": kills >= 25,
        "top_fragger": kills == max_kills,
        "kd_2": kd > 2.0,
        "low_deaths": deaths < 10,
        "bottom_fragger": kills == min_kills,
        "assists_10": assists >= 10,
        "assists_15": assists >= 15,
        "kr_1": kr > 1.0,
        "kr_1_3": kr > 1.3,
        "immortal": player_won and deaths < 10,
        "rambo": kills >= 20 and deaths >= 15,
        "perfect": player_won and kd > 1.5 and kills >= 15,
        "pacifist": kills < 10,
        "kamikaze": deaths >= 20,
        "zero_impact": assists == min_assists,
        "survivor": not player_won and kd > 1.5,
    }

    for key, reward in ALL_REWARDS:
        if key not in today_keys:
            continue
        if checks.get(key, False):
            earned.append((key, reward))

    return earned


async def process_match_rewards(
    match_id: str,
    all_stats: list[PlayerMatchStats],
    linked_users: list[dict],
    winner_team_roster: set[str] | None,
) -> list[dict]:
    """Calculate and grant rewards for all linked players after a match.

    ``linked_users``: ``[{"discord_id", "faceit_player_id", ...}]``
    ``winner_team_roster``: set of faceit_player_ids on the winning team, or None.

    Returns list of ``{"discord_id", "nickname", "rewards": [...], "total",
    "new_achievements": [...]}``
    """
    from cogs.achievements import process_achievements

    max_kills = max(s.kills for s in all_stats)
    faceit_to_discord = {u["faceit_player_id"]: u["discord_id"] for u in linked_users}
    results: list[dict] = []

    for stat in all_stats:
        discord_id = faceit_to_discord.get(stat.player_id)
        if not discord_id:
            continue

        player_won = (
            winner_team_roster is not None and stat.player_id in winner_team_roster
        )
        earned = calculate_rewards(stat, all_stats, player_won)

        # ── Update cumulative stats ──
        updated_stats = await db.update_player_stats(
            discord_id,
            kills=stat.kills,
            deaths=stat.deaths,
            assists=stat.assists,
            won=player_won,
            was_top_fragger=stat.kills == max_kills,
            had_low_deaths=stat.deaths < 10,
            had_25_kills=stat.kills >= 25,
        )

        # ── Update StatTrack counter ──
        await db.add_stattrack_kills(discord_id, stat.kills)

        # ── Battle Pass XP ──
        bp_xp_gained = 0
        bp_level_ups: list[int] = []
        try:
            season = await db.get_active_season()
            if season is not None:
                from cogs.battlepass import calculate_bp_xp
                bp_xp_gained = calculate_bp_xp(
                    kills=stat.kills,
                    player_won=player_won,
                    challenges_completed=len(earned) if earned else 0,
                )
                old_progress = await db.get_or_create_bp_progress(discord_id, season["id"])
                old_level = old_progress["level"]
                new_progress = await db.grant_bp_xp(discord_id, season["id"], bp_xp_gained)
                new_level = new_progress["level"]
                if new_level > old_level:
                    bp_level_ups = list(range(old_level + 1, new_level + 1))
        except Exception:
            logger.exception("Battle Pass XP grant failed for %s", discord_id)

        if not earned:
            new_achs = await process_achievements(discord_id, updated_stats)
            if new_achs or bp_xp_gained:
                results.append({
                    "discord_id": discord_id,
                    "nickname": stat.nickname,
                    "rewards": [],
                    "total": 0,
                    "kills": stat.kills,
                    "deaths": stat.deaths,
                    "new_achievements": new_achs,
                    "bp_xp_gained": bp_xp_gained,
                    "bp_level_ups": bp_level_ups,
                })
            continue

        # Filter out rewards already claimed today
        claimed_today = await db.get_claimed_daily_rewards(discord_id)
        new_rewards = [(k, r) for k, r in earned if k not in claimed_today]

        if not new_rewards:
            logger.info("All rewards already claimed today for %s", stat.nickname)
            new_achs = await process_achievements(discord_id, updated_stats)
            if new_achs or bp_xp_gained:
                results.append({
                    "discord_id": discord_id,
                    "nickname": stat.nickname,
                    "rewards": [],
                    "total": 0,
                    "kills": stat.kills,
                    "deaths": stat.deaths,
                    "new_achievements": new_achs,
                    "bp_xp_gained": bp_xp_gained,
                    "bp_level_ups": bp_level_ups,
                })
            continue

        # Apply multiplier
        multiplier = await db.get_active_multiplier(discord_id)
        base_total = sum(r.coins for _, r in new_rewards)
        total = int(base_total * multiplier)

        await db.grant_reward(
            discord_id, total, f"Match rewards for {match_id}"
        )
        await db.mark_daily_rewards(
            discord_id, [k for k, _ in new_rewards], match_id,
        )

        # Check if all daily challenges are now complete
        extra_achievement_keys: list[str] = []
        claimed_after = await db.get_claimed_daily_rewards(discord_id)
        today_challenge_keys = {k for k, _ in get_today_challenges()}
        if today_challenge_keys.issubset(claimed_after):
            extra_achievement_keys.append("daily_all")
            streak = await db.update_daily_streak(discord_id)
            updated_stats["daily_streak"] = streak
            if streak >= 7:
                extra_achievement_keys.append("streak_7")
            if streak >= 30:
                extra_achievement_keys.append("streak_30")

        # Check achievements
        new_achs = await process_achievements(
            discord_id, updated_stats, extra_achievement_keys
        )

        logger.info(
            "Rewards for %s: %s (+%d coins, x%.1f)",
            stat.nickname,
            [r.name for _, r in new_rewards],
            total,
            multiplier,
        )

        results.append({
            "discord_id": discord_id,
            "nickname": stat.nickname,
            "rewards": new_rewards,
            "total": total,
            "multiplier": multiplier,
            "kills": stat.kills,
            "deaths": stat.deaths,
            "new_achievements": new_achs,
            "bp_xp_gained": bp_xp_gained,
            "bp_level_ups": bp_level_ups,
        })

    return results


def create_rewards_embed(
    match_id: str,
    reward_results: list[dict],
) -> discord.Embed:
    """Build the rewards embed to post in the channel."""
    embed = discord.Embed(
        title="Match Rewards",
        color=discord.Color.purple(),
    )

    for r in reward_results:
        lines: list[str] = []

        # Daily rewards
        if r["rewards"]:
            for _, rw in r["rewards"]:
                lines.append(f"{rw.emoji} **{rw.name}** — +{rw.coins}")
            multiplier = r.get("multiplier", 1.0)
            if multiplier > 1.0:
                lines.append(f"🔮 Multiplier **x{multiplier}**")

        # New achievements
        for _, ach in r.get("new_achievements", []):
            lines.append(f"🏆 **{ach.emoji} {ach.name}** — +{ach.coins} coins!")

        # Battle Pass
        bp_xp = r.get("bp_xp_gained", 0)
        if bp_xp:
            lines.append(f"🎖️ +{bp_xp} BP XP")
        for lvl in r.get("bp_level_ups", []):
            from cogs.battlepass import BP_REWARDS
            rw = BP_REWARDS.get(lvl)
            label = rw.label if rw else ""
            lines.append(f"🎖️ **BP Level {lvl}!** — {label} (`/bpclaim {lvl}`)")

        if not lines:
            continue

        stats_line = f"{r['kills']} kills / {r['deaths']} deaths"
        title_parts = [r['nickname']]
        if r['total'] > 0:
            title_parts.append(f"(+{r['total']} coins)")

        embed.add_field(
            name="  ".join(title_parts),
            value=f"{stats_line}\n" + "\n".join(lines),
            inline=False,
        )

    if not reward_results:
        embed.description = "No linked players in this match."

    embed.set_footer(text=match_id[:20] + "...")
    return embed


# ── Cog ───────────────────────────────────────────────────────


class RewardsCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(
        name="rewards",
        description="List of daily challenges",
    )
    async def rewards_list(self, interaction: discord.Interaction) -> None:
        today_challenges = get_today_challenges()
        claimed_today = await db.get_claimed_daily_rewards(str(interaction.user.id))

        lines: list[str] = []
        for key, reward in today_challenges:
            check = "✅" if key in claimed_today else "⬜"
            lines.append(
                f"{check} {reward.emoji} **{reward.name}** — +{reward.coins} coins\n"
                f"  _{reward.description}_"
            )
        done = sum(1 for k, _ in today_challenges if k in claimed_today)
        total_coins = sum(r.coins for _, r in today_challenges)

        embed = discord.Embed(
            title="Daily Challenges",
            description=(
                f"Completed: **{done}/{len(today_challenges)}**  |  "
                f"Max today: **{total_coins}** coins\n\n"
                + "\n\n".join(lines)
            ),
            color=discord.Color.purple(),
        )
        embed.set_footer(text="Challenges reset every day at 00:00 UTC")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RewardsCog(bot))
