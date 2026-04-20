from __future__ import annotations

import asyncio
import logging
import random
import uuid

import discord
from discord import app_commands
from discord.ext import commands, tasks

import db
from config import config
from faceit.client import FaceitClient, MatchResult
from cogs.rewards import process_match_rewards, create_rewards_embed
from views.betting_views import (
    BettingView, create_match_embed, create_results_embed, TOTAL_LINE, KILLS_SOLO_LINE, get_odds,
)

logger = logging.getLogger(__name__)


class BettingCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.faceit: FaceitClient = bot.faceit_client  # type: ignore[attr-defined]
        self._match_ctx: dict[str, dict] = {}

    async def cog_load(self) -> None:
        self.poll_matches.start()

    async def cog_unload(self) -> None:
        self.poll_matches.cancel()

    # ── Polling loop ──────────────────────────────────────────

    @tasks.loop(seconds=config.POLL_INTERVAL)
    async def poll_matches(self) -> None:
        logger.info("Polling FACEIT for active matches...")
        try:
            await self._check_for_new_matches()
            await self._check_ongoing_matches()
        except Exception:
            logger.exception("Error in poll_matches")

    @poll_matches.before_loop
    async def _before_poll(self) -> None:
        await self.bot.wait_until_ready()
        logger.info("Polling loop ready, interval=%ds", config.POLL_INTERVAL)

    # ── New-match detection ───────────────────────────────────

    async def _check_for_new_matches(self) -> None:
        linked_users = await db.get_all_linked_users()
        if not linked_users:
            logger.info("No linked users, skipping poll")
            return

        player_ids = [u["faceit_player_id"] for u in linked_users]
        id_to_nick: dict[str, str] = {
            u["faceit_player_id"]: u["faceit_nickname"] for u in linked_users
        }

        logger.info(
            "Checking %d linked players: %s",
            len(player_ids),
            ", ".join(id_to_nick.values()),
        )

        active = await self.faceit.find_active_match_for_players(player_ids)

        if not active:
            logger.info("No active matches found with linked players")

        for match_id, info in active.items():
            existing = await db.get_match(match_id)
            if existing:
                logger.info("Match %s already tracked (status=%s)", match_id, existing["status"])
                continue

            match_obj = info["match"]
            linked_pids: set[str] = info["linked_players"]

            logger.info(
                "New match %s [%s] with linked players: %s",
                match_id,
                match_obj.status,
                ", ".join(id_to_nick.get(p, p) for p in linked_pids),
            )

            player_info: list[dict] = []
            team_names: dict[str, str] = {}
            for faction in ("faction1", "faction2"):
                team = match_obj.teams.get(faction, {})
                team_name = team.get("name", faction)
                team_names[faction] = team_name
                for p in team.get("roster", []):
                    pid = p.get("player_id", "")
                    if pid in linked_pids:
                        player_info.append(
                            {
                                "faceit_id": pid,
                                "nickname": id_to_nick.get(pid, p.get("nickname", "Unknown")),
                                "team": team_name,
                            }
                        )

            if len(player_info) < 1:
                logger.info("Match %s: no linked players found, skipping", match_id)
                continue

            await self._open_betting(match_id, player_info, team_names)

    async def _open_betting(
        self,
        match_id: str,
        player_info: list[dict],
        team_names: dict[str, str] | None = None,
    ) -> discord.Message | None:
        nick_map: dict[str, str] = {p["faceit_id"]: p["nickname"] for p in player_info}

        await db.upsert_match(match_id, "betting_open")

        embed = create_match_embed(
            match_id, player_info, "betting_open",
            nick_map=nick_map, team_names=team_names,
        )
        view = BettingView(match_id, player_info, team_names, config.BET_WINDOW_SECONDS)

        channel = self.bot.get_channel(config.BETTING_CHANNEL_ID)
        if not channel:
            logger.error("Betting channel %s not found", config.BETTING_CHANNEL_ID)
            return None

        msg = await channel.send(embed=embed, view=view)  # type: ignore[union-attr]
        await db.update_match_status(match_id, "betting_open", str(msg.id))

        self._match_ctx[match_id] = {
            "view": view,
            "message": msg,
            "player_info": player_info,
            "nick_map": nick_map,
            "team_names": team_names,
        }

        logger.info("Betting opened for match %s, closing in %ds", match_id, config.BET_WINDOW_SECONDS)
        asyncio.create_task(self._close_betting(match_id))
        return msg

    async def _close_betting(self, match_id: str) -> None:
        await asyncio.sleep(config.BET_WINDOW_SECONDS)

        match = await db.get_match(match_id)
        if not match or match["status"] != "betting_open":
            return

        await db.update_match_status(match_id, "betting_closed")
        logger.info("Betting closed for match %s", match_id)

        ctx = self._match_ctx.get(match_id)
        if not ctx:
            return

        bets = await db.get_bets_for_match(match_id)
        embed = create_match_embed(
            match_id,
            ctx["player_info"],
            "betting_closed",
            bets=bets,
            nick_map=ctx["nick_map"],
            team_names=ctx.get("team_names"),
        )

        view: BettingView = ctx["view"]
        for item in view.children:
            if hasattr(item, "disabled"):
                item.disabled = True  # type: ignore[union-attr]

        try:
            await ctx["message"].edit(embed=embed, view=view)
        except discord.NotFound:
            pass

    # ── Ongoing-match check & settlement ──────────────────────

    async def _check_ongoing_matches(self) -> None:
        active_matches = await db.get_active_matches()
        if active_matches:
            logger.info("Checking %d tracked match(es)", len(active_matches))

        for match_row in active_matches:
            match_id = match_row["match_id"]
            status = match_row["status"]

            if status in ("finished", "settled"):
                continue

            faceit_match = await self.faceit.get_match(match_id)
            if not faceit_match:
                logger.warning("Could not fetch match %s from FACEIT", match_id)
                continue

            logger.info("Match %s: local=%s, FACEIT=%s", match_id, status, faceit_match.status)

            if faceit_match.status == "CANCELLED":
                await self._handle_cancelled(match_id, match_row)
            elif faceit_match.status == "FINISHED":
                await self._handle_finished(match_id, match_row)

    async def _handle_cancelled(self, match_id: str, match_row: dict) -> None:
        logger.info("Match %s cancelled, refunding bets", match_id)
        await db.update_match_status(match_id, "cancelled")
        bets = await db.get_bets_for_match(match_id)
        for bet in bets:
            await db.refund_bet(bet["id"], bet["discord_id"], bet["amount"])
        await self._update_match_message(match_id, match_row, "cancelled")
        self._match_ctx.pop(match_id, None)

    async def _handle_finished(self, match_id: str, match_row: dict) -> None:
        logger.info("Match %s finished, fetching stats...", match_id)
        await db.update_match_status(match_id, "finished")

        stats = await self.faceit.get_match_stats(match_id)
        if not stats:
            logger.warning("Stats not available yet for match %s, will retry", match_id)
            await db.update_match_status(match_id, "betting_closed")
            return

        # Get match result (scores, winner, rounds)
        match_result = await self.faceit.get_match_result(match_id)

        # Get linked player IDs from context or from bets
        ctx = self._match_ctx.get(match_id)
        if ctx:
            linked_ids = {p["faceit_id"] for p in ctx["player_info"]}
        else:
            bets = await db.get_bets_for_match(match_id)
            linked_ids = {b["bet_choice"] for b in bets if b.get("bet_type") == "kills"}

        # Settle all bets
        bets = await db.get_bets_for_match(match_id)
        results = await self._settle_bets(match_id, bets, stats, linked_ids, match_result)

        await db.update_match_status(match_id, "settled")
        logger.info("Match %s settled: %d result(s)", match_id, len(results))

        channel = self.bot.get_channel(config.BETTING_CHANNEL_ID)
        if channel:
            embed = create_results_embed(match_id, results, stats, linked_ids, match_result)
            await channel.send(embed=embed)  # type: ignore[union-attr]

        # ── Match rewards ──────────────────────────────────────
        try:
            winner_team_roster = match_result.winner_roster if match_result else None
            linked_users = await db.get_all_linked_users()
            reward_results = await process_match_rewards(
                match_id, stats, linked_users, winner_team_roster,
            )
            if reward_results and channel:
                rewards_embed = create_rewards_embed(match_id, reward_results)
                await channel.send(embed=rewards_embed)  # type: ignore[union-attr]
        except Exception:
            logger.exception("Failed to process rewards for match %s", match_id)

        # ── Update StatTrack nicknames ─────────────────────
        try:
            from cogs.achievements import _apply_title_display
            from cogs.shop import SHOP_TITLES
            for user in (linked_users if 'linked_users' in dir() else await db.get_all_linked_users()):
                discord_id = user["discord_id"]
                user_data = await db.get_user(discord_id)
                if user_data and user_data.get("title") == "STATTRACK" and user_data.get("stattrack_active"):
                    kills = user_data.get("stattrack_kills", 0)
                    display = f"STATTRACK ({kills:,})"
                    if channel and channel.guild:
                        member = channel.guild.get_member(int(discord_id))
                        if member:
                            st = SHOP_TITLES.get("stattrack")
                            await _apply_title_display(member, display, st.emoji if st else "⚡", "legendary")
        except Exception:
            logger.exception("Failed to update stattrack nicknames for match %s", match_id)

        # ── Case drops (only for players who were in the match) ──
        try:
            from cogs.shop import DROP_CASE_CHANCE
            import random as _rng
            # Build set of discord_ids who actually played in this match
            match_player_ids = {s.player_id for s in stats} if stats else set()
            all_linked = linked_users if 'linked_users' in dir() else await db.get_all_linked_users()
            match_linked = [u for u in all_linked if u.get("faceit_player_id") in match_player_ids]
            drop_users: list[str] = []
            for user in match_linked:
                discord_id = user["discord_id"]
                if _rng.random() < DROP_CASE_CHANCE:
                    await db.add_drop_case(discord_id)
                    drop_users.append(discord_id)
            if drop_users and channel:
                mentions = ", ".join(f"<@{uid}>" for uid in drop_users)
                drop_embed = discord.Embed(
                    title="📦 Post-match Case Drop!",
                    description=(
                        f"{mentions}\n\n"
                        f"You received a **match drop case**! Better odds than usual.\n"
                        f"Use `/lootbox drop` to open it."
                    ),
                    color=discord.Color.green(),
                )
                await channel.send(embed=drop_embed)  # type: ignore[union-attr]
        except Exception:
            logger.exception("Failed to process case drops for match %s", match_id)

        self._match_ctx.pop(match_id, None)

    async def _settle_bets(
        self,
        match_id: str,
        bets: list[dict],
        stats: list,
        linked_ids: set[str],
        match_result: MatchResult | None,
    ) -> list[dict]:
        """Settle all bets for a match using fixed odds."""
        results: list[dict] = []
        player_count = len(linked_ids)

        # Determine correct answer for each bet type
        # Kills — who got the most
        kill_map: dict[str, int] = {}
        for s in stats:
            if s.player_id in linked_ids:
                kill_map[s.player_id] = s.kills

        kills_winner: str | None = None
        kills_tie = False
        if kill_map:
            max_kills = max(kill_map.values())
            top_players = [pid for pid, k in kill_map.items() if k == max_kills]
            if len(top_players) == 1:
                kills_winner = top_players[0]
            else:
                kills_tie = True

        # Match result answers
        correct_answers: dict[str, str | None] = {
            "team_win": None,
            "total": None,
            "overtime": None,
            "even_odd": None,
        }
        if match_result:
            correct_answers["team_win"] = match_result.winner_faction
            correct_answers["total"] = "over" if match_result.total_rounds > TOTAL_LINE else "under"
            correct_answers["overtime"] = "yes" if match_result.has_overtime else "no"
            correct_answers["even_odd"] = "even" if match_result.total_rounds % 2 == 0 else "odd"

        # Solo kills over/under answer (for solo match)
        solo_kills_correct: str | None = None
        if kill_map and len(linked_ids) >= 1:
            solo_id = next(iter(linked_ids))
            solo_kills = kill_map.get(solo_id)
            if solo_kills is not None:
                solo_kills_correct = "over" if solo_kills > KILLS_SOLO_LINE else "under"

        # Settle each bet individually with fixed odds
        for bet in bets:
            bet_type = bet.get("bet_type", "kills")
            choice = bet.get("bet_choice", "")
            amount = bet["amount"]

            if bet_type == "kills":
                if kills_tie or kills_winner is None:
                    await db.refund_bet(bet["id"], bet["discord_id"], amount)
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "tie_refund", "bet_type": bet_type})
                elif choice == kills_winner:
                    odds = get_odds("kills", choice, player_count)
                    payout = int(amount * odds)
                    await db.credit_winnings(bet["discord_id"], payout, f"Won kills bet on {match_id}")
                    results.append({"discord_id": bet["discord_id"], "amount": payout,
                                    "outcome": "win", "bet_type": bet_type, "odds": odds})
                else:
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "loss", "bet_type": bet_type})
            elif bet_type == "kills_solo":
                if solo_kills_correct is None:
                    await db.refund_bet(bet["id"], bet["discord_id"], amount)
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "tie_refund", "bet_type": bet_type})
                elif choice == solo_kills_correct:
                    odds = get_odds("kills_solo", choice)
                    payout = int(amount * odds)
                    await db.credit_winnings(bet["discord_id"], payout, f"Won kills_solo bet on {match_id}")
                    results.append({"discord_id": bet["discord_id"], "amount": payout,
                                    "outcome": "win", "bet_type": bet_type, "odds": odds})
                else:
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "loss", "bet_type": bet_type})
            else:
                correct = correct_answers.get(bet_type)
                if correct is None:
                    await db.refund_bet(bet["id"], bet["discord_id"], amount)
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "tie_refund", "bet_type": bet_type})
                elif choice == correct:
                    odds = get_odds(bet_type, choice)
                    payout = int(amount * odds)
                    await db.credit_winnings(bet["discord_id"], payout, f"Won {bet_type} bet on {match_id}")
                    results.append({"discord_id": bet["discord_id"], "amount": payout,
                                    "outcome": "win", "bet_type": bet_type, "odds": odds})
                else:
                    results.append({"discord_id": bet["discord_id"], "amount": amount,
                                    "outcome": "loss", "bet_type": bet_type})

        return results

    # ── /testbet command ──────────────────────────────────────

    @app_commands.command(
        name="testbet",
        description="Manually create a betting round from a FACEIT match ID",
    )
    @app_commands.describe(match_id="FACEIT match ID (e.g. 1-abc123...)")
    async def testbet(self, interaction: discord.Interaction, match_id: str) -> None:
        await interaction.response.defer(ephemeral=True)

        existing = await db.get_match(match_id)
        if existing:
            await interaction.followup.send(
                f"Match `{match_id}` is already tracked (status: {existing['status']})."
            )
            return

        faceit_match = await self.faceit.get_match(match_id)
        if not faceit_match:
            await interaction.followup.send(f"Match `{match_id}` not found on FACEIT.")
            return

        linked_users = await db.get_all_linked_users()
        linked_ids = {u["faceit_player_id"] for u in linked_users}
        id_to_nick = {u["faceit_player_id"]: u["faceit_nickname"] for u in linked_users}

        player_info: list[dict] = []
        team_names: dict[str, str] = {}
        for faction in ("faction1", "faction2"):
            team = faceit_match.teams.get(faction, {})
            team_name = team.get("name", faction)
            team_names[faction] = team_name
            for p in team.get("roster", []):
                pid = p.get("player_id", "")
                if pid in linked_ids:
                    player_info.append({
                        "faceit_id": pid,
                        "nickname": id_to_nick.get(pid, p.get("nickname", "Unknown")),
                        "team": team_name,
                    })

        if len(player_info) < 1:
            await interaction.followup.send(
                f"No linked players found in this match.\n"
                f"Match status: `{faceit_match.status}`"
            )
            return

        msg = await self._open_betting(match_id, player_info, team_names)
        if msg:
            await interaction.followup.send(
                f"Test bet opened for match `{match_id}` "
                f"({faceit_match.status}), {len(player_info)} player(s).\n"
                f"Betting closes in {config.BET_WINDOW_SECONDS}s."
            )
        else:
            await interaction.followup.send("Failed to send embed. Check the channel.")

    # ── /demo command ───────────────────────────────────────

    @app_commands.command(
        name="demo",
        description="Run a demo bet with fake players (for UI testing)",
    )
    async def demo(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        fake_names = [
            "xDarkStar", "NiKo_fan99", "s1mple_jr", "AceHunter",
            "ShadowKill", "CyberFox", "NeonBlade", "PixelSniper",
        ]
        chosen = random.sample(fake_names, k=random.randint(2, 4))
        teams = ["Team Alpha", "Team Bravo"]
        team_names = {"faction1": teams[0], "faction2": teams[1]}

        player_info: list[dict] = []
        for i, name in enumerate(chosen):
            player_info.append({
                "faceit_id": f"fake-{uuid.uuid4().hex[:12]}",
                "nickname": name,
                "team": teams[i % 2],
            })

        fake_match_id = f"demo-{uuid.uuid4().hex[:8]}"

        msg = await self._open_betting(fake_match_id, player_info, team_names)
        if not msg:
            await interaction.followup.send("Failed to send embed.")
            return

        await interaction.followup.send(
            f"Demo started! Match `{fake_match_id}` with players: "
            f"{', '.join(chosen)}.\n"
            f"Betting is open for {config.BET_WINDOW_SECONDS}s.\n"
            f"30s after betting closes, the bot will generate random results."
        )

        asyncio.create_task(self._demo_settle(fake_match_id, player_info, team_names))

    async def _demo_settle(
        self, match_id: str, player_info: list[dict], team_names: dict[str, str],
    ) -> None:
        """Wait for betting window + 30s, then settle with random stats."""
        await asyncio.sleep(config.BET_WINDOW_SECONDS + 30)

        match = await db.get_match(match_id)
        if not match or match["status"] == "settled":
            return

        from faceit.client import PlayerMatchStats

        linked_ids = {p["faceit_id"] for p in player_info}

        # Generate realistic CS2 match score
        overtime = random.random() < 0.25  # 25% chance of overtime
        if overtime:
            # OT: 15-15 regulation, then OT rounds (MR3)
            ot_wins = random.randint(1, 3)
            if random.random() < 0.5:
                f1_score = 15 + ot_wins + random.randint(0, ot_wins - 1)
                f2_score = 15 + (ot_wins * 2 - (f1_score - 15))
                # Ensure one side actually wins the OT
                f1_score, f2_score = max(f1_score, f2_score), min(f1_score, f2_score)
                if f1_score == f2_score:
                    f1_score += 1
            else:
                f1_score = 15 + ot_wins
                f2_score = 15 + ot_wins - 1
        else:
            # Normal game: winner gets 13, loser 0-12
            f1_score = 13
            f2_score = random.randint(3, 12)
            if random.random() < 0.5:
                f1_score, f2_score = f2_score, f1_score

        winner = "faction1" if f1_score > f2_score else "faction2"
        total = f1_score + f2_score

        # Build winner roster from player_info
        winner_team = team_names.get(winner, "")
        winner_ids = {p["faceit_id"] for p in player_info if p["team"] == winner_team}

        fake_result = MatchResult(
            winner_faction=winner,
            score={"faction1": f1_score, "faction2": f2_score},
            total_rounds=total,
            has_overtime=overtime,
            team_names=team_names,
            winner_roster=winner_ids,
        )

        # Generate random kill stats scaled to round count
        from faceit.client import PlayerMatchStats

        fake_stats: list[PlayerMatchStats] = []
        for p in player_info:
            is_winner_team = p["faceit_id"] in winner_ids
            base_kills = int(total * random.uniform(0.5, 1.1))
            if is_winner_team:
                base_kills = int(base_kills * random.uniform(1.0, 1.3))
            kills = max(3, base_kills)
            deaths = max(3, int(total * random.uniform(0.4, 0.9)))
            assists = random.randint(1, kills // 2 + 1)
            fake_stats.append(PlayerMatchStats(
                player_id=p["faceit_id"],
                nickname=p["nickname"],
                kills=kills,
                deaths=deaths,
                assists=assists,
                kr_ratio=round(kills / max(total, 1), 2),
            ))

        logger.info("Demo match %s: %s %d:%d", match_id, winner, f1_score, f2_score)

        bets = await db.get_bets_for_match(match_id)
        results = await self._settle_bets(match_id, bets, fake_stats, linked_ids, fake_result)

        await db.update_match_status(match_id, "settled")

        channel = self.bot.get_channel(config.BETTING_CHANNEL_ID)
        if channel:
            embed = create_results_embed(match_id, results, fake_stats, linked_ids, fake_result)
            embed.title = "DEMO — Match Results"
            await channel.send(embed=embed)  # type: ignore[union-attr]

        self._match_ctx.pop(match_id, None)

    # ── Helpers ───────────────────────────────────────────────

    async def _update_match_message(
        self, match_id: str, match_row: dict, new_status: str
    ) -> None:
        msg_id = match_row.get("channel_message_id")
        if not msg_id:
            return
        channel = self.bot.get_channel(config.BETTING_CHANNEL_ID)
        if not channel:
            return
        try:
            msg = await channel.fetch_message(int(msg_id))  # type: ignore[union-attr]
            embed = msg.embeds[0] if msg.embeds else discord.Embed()
            embed.set_footer(text=f"Status: {new_status}")
            embed.color = (
                discord.Color.red() if new_status == "cancelled" else discord.Color.gold()
            )
            await msg.edit(embed=embed, view=None)
        except discord.NotFound:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BettingCog(bot))
