from __future__ import annotations

from datetime import datetime, timezone

import discord

import db


# Bet type definitions
BET_TYPES = {
    "kills": "Kills",
    "kills_solo": "Kills O/U",
    "team_win": "Team Win",
    "total": "Total",
    "overtime": "Overtime",
    "even_odd": "Even/Odd",
}

TOTAL_LINE = 22.5   # Over/under threshold for total rounds
KILLS_SOLO_LINE = 19.5  # Over/under threshold for solo player kills

# Fixed odds for each bet type / choice
ODDS: dict[str, dict[str, float]] = {
    "kills": {},  # per-player odds set dynamically based on player count
    "kills_solo": {"over": 1.85, "under": 1.85},
    "team_win": {"faction1": 1.85, "faction2": 1.85},
    "total": {"over": 1.90, "under": 1.90},
    "overtime": {"yes": 4.5, "no": 1.20},
    "even_odd": {"even": 1.90, "odd": 1.90},
}


def get_odds(bet_type: str, bet_choice: str, player_count: int = 2) -> float:
    """Return the fixed coefficient for a given bet."""
    if bet_type == "kills":
        # More players = higher odds per player
        return round(player_count * 0.95, 2) if player_count > 1 else 2.0
    return ODDS.get(bet_type, {}).get(bet_choice, 2.0)


# ── Embed builders ────────────────────────────────────────────


def create_match_embed(
    match_id: str,
    linked_players: list[dict],
    status: str,
    bets: list[dict] | None = None,
    nick_map: dict[str, str] | None = None,
    team_names: dict[str, str] | None = None,
) -> discord.Embed:
    """Build the main betting embed."""
    color_map = {
        "betting_open": discord.Color.green(),
        "betting_closed": discord.Color.orange(),
        "finished": discord.Color.blue(),
        "settled": discord.Color.gold(),
        "cancelled": discord.Color.red(),
    }
    status_label = {
        "betting_open": "Betting Open",
        "betting_closed": "Betting Closed",
        "finished": "Match Finished",
        "settled": "Results Settled",
        "cancelled": "Match Cancelled",
    }

    embed = discord.Embed(
        title="FACEIT Match — Betting",
        color=color_map.get(status, discord.Color.greyple()),
        timestamp=datetime.now(timezone.utc),
    )

    # Player list with team info
    player_lines: list[str] = []
    for i, p in enumerate(linked_players, 1):
        player_lines.append(f"**{i}.** {p['nickname']}  ({p['team']})")
    embed.add_field(
        name="Players",
        value="\n".join(player_lines),
        inline=False,
    )

    # Show available bet types with odds
    if status == "betting_open":
        player_count = len(linked_players)
        t1 = (team_names or {}).get("faction1", "Team 1")
        t2 = (team_names or {}).get("faction2", "Team 2")
        if player_count == 1:
            solo_name = linked_players[0]["nickname"]
            ko = get_odds("kills_solo", "over")
            ku = get_odds("kills_solo", "under")
            types_text = (
                f"🎯 **Kills Over {KILLS_SOLO_LINE}** — {solo_name} gets 20+ (x{ko})\n"
                f"🎯 **Kills Under {KILLS_SOLO_LINE}** — {solo_name} gets ≤19 (x{ku})\n"
                f"⚔️ **Team Win** — {t1} / {t2} (x{ODDS['team_win']['faction1']})\n"
                f"📊 **Total** — over/under {TOTAL_LINE} (x{ODDS['total']['over']})\n"
                f"⏱️ **Overtime** — Yes x{ODDS['overtime']['yes']} / No x{ODDS['overtime']['no']}\n"
                f"🎲 **Even/Odd** — (x{ODDS['even_odd']['even']})"
            )
        else:
            kill_odds = get_odds("kills", "", player_count)
            types_text = (
                f"🎯 **Kills** — who gets the most kills (x{kill_odds})\n"
                f"⚔️ **Team Win** — {t1} / {t2} (x{ODDS['team_win']['faction1']})\n"
                f"📊 **Total** — over/under {TOTAL_LINE} (x{ODDS['total']['over']})\n"
                f"⏱️ **Overtime** — Yes x{ODDS['overtime']['yes']} / No x{ODDS['overtime']['no']}\n"
                f"🎲 **Even/Odd** — (x{ODDS['even_odd']['even']})"
            )
        embed.add_field(name="Bet Types", value=types_text, inline=False)

    # Current bets grouped by type
    _nick = nick_map or {}
    if bets:
        by_type: dict[str, list[str]] = {}
        for b in bets:
            bt = b.get("bet_type", "kills")
            choice = b.get("bet_choice", b.get("target_faceit_player_id", "?"))
            # Resolve display name for choice
            display = _format_bet_choice(bt, choice, _nick, team_names)
            odds = get_odds(bt, choice, len(linked_players))
            line = f"<@{b['discord_id']}>  **{b['amount']}** на **{display}** (x{odds})"
            by_type.setdefault(bt, []).append(line)

        for bt, lines in by_type.items():
            embed.add_field(
                name=f"Bets — {BET_TYPES.get(bt, bt)}",
                value="\n".join(lines),
                inline=False,
            )
    elif status == "betting_open":
        embed.add_field(name="Bets", value="No bets placed yet", inline=False)

    embed.set_footer(text=f"{status_label.get(status, status)}  |  {match_id[:20]}...")
    return embed


def _format_bet_choice(
    bet_type: str,
    choice: str,
    nick_map: dict[str, str],
    team_names: dict[str, str] | None,
) -> str:
    """Format bet choice for display."""
    if bet_type == "kills":
        return nick_map.get(choice, choice)
    elif bet_type == "kills_solo":
        player_name = next(iter(nick_map.values()), "Player") if nick_map else "Player"
        side = "Over" if choice == "over" else "Under"
        return f"{side} {KILLS_SOLO_LINE} ({player_name})"
    elif bet_type == "team_win":
        if team_names:
            return team_names.get(choice, choice)
        return choice
    elif bet_type == "total":
        return f"{'Over' if choice == 'over' else 'Under'} {TOTAL_LINE}"
    elif bet_type == "overtime":
        return "Yes" if choice == "yes" else "No"
    elif bet_type == "even_odd":
        return "Even" if choice == "even" else "Odd"
    return choice


def create_results_embed(
    match_id: str,
    results: list[dict],
    stats: list,
    linked_player_ids: set[str] | None = None,
    match_result=None,
) -> discord.Embed:
    """Build the results embed after match settlement."""
    embed = discord.Embed(
        title="Match Results",
        color=discord.Color.gold(),
        timestamp=datetime.now(timezone.utc),
    )

    # Score line
    if match_result:
        f1 = match_result.score.get("faction1", 0)
        f2 = match_result.score.get("faction2", 0)
        t1 = match_result.team_names.get("faction1", "Team 1")
        t2 = match_result.team_names.get("faction2", "Team 2")
        score_text = f"**{t1}** {f1} : {f2} **{t2}**"
        total = f1 + f2
        extras = []
        if match_result.has_overtime:
            extras.append("OT")
        extras.append(f"{'Even' if total % 2 == 0 else 'Odd'}")
        score_text += f"  ({total} rounds, {', '.join(extras)})"
        embed.add_field(name="Score", value=score_text, inline=False)

    # Kill stats for linked players only
    if linked_player_ids:
        relevant_stats = [s for s in stats if s.player_id in linked_player_ids]
    else:
        relevant_stats = stats
    relevant_stats.sort(key=lambda s: s.kills, reverse=True)

    stat_lines: list[str] = []
    for i, s in enumerate(relevant_stats):
        medal = {0: "🥇", 1: "🥈", 2: "🥉"}.get(i, "")
        stat_lines.append(f"{medal} **{s.nickname}** — {s.kills} kills / {s.deaths} deaths")
    embed.add_field(name="Stats", value="\n".join(stat_lines) or "N/A", inline=False)

    # Bet outcomes grouped by type
    by_type: dict[str, list[str]] = {}
    for r in results:
        bt = r.get("bet_type", "kills")
        if r["outcome"] == "win":
            odds = r.get("odds", 0)
            odds_str = f" (x{odds})" if odds else ""
            line = f"<@{r['discord_id']}> won **+{r['amount']}** coins!{odds_str}"
        elif r["outcome"] == "loss":
            line = f"<@{r['discord_id']}> lost **{r['amount']}** coins"
        elif r["outcome"] == "tie_refund":
            line = f"<@{r['discord_id']}> refund **{r['amount']}** coins"
        else:
            continue
        by_type.setdefault(bt, []).append(line)

    if by_type:
        for bt, lines in by_type.items():
            embed.add_field(
                name=f"Results — {BET_TYPES.get(bt, bt)}",
                value="\n".join(lines),
                inline=False,
            )
    else:
        embed.add_field(name="Bet Results", value="No bets were placed", inline=False)

    embed.set_footer(text=match_id[:20] + "...")
    return embed


# ── Bet amount modal ──────────────────────────────────────────


class BetAmountModal(discord.ui.Modal, title="Place Bet"):
    amount_input = discord.ui.TextInput(
        label="Bet Amount",
        placeholder="Enter amount (e.g. 100)",
        min_length=1,
        max_length=10,
    )

    def __init__(
        self,
        match_id: str,
        bet_type: str,
        bet_choice: str,
        display_name: str,
        odds: float = 2.0,
    ) -> None:
        super().__init__()
        self.match_id = match_id
        self.bet_type = bet_type
        self.bet_choice = bet_choice
        self.display_name = display_name
        self.odds = odds
        self.amount_input.label = f"Bet Amount (odds x{odds})"

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            amount = int(self.amount_input.value)
            if amount <= 0:
                raise ValueError
        except ValueError:
            await interaction.response.send_message(
                "Invalid amount. Enter a positive number.", ephemeral=True
            )
            return

        match = await db.get_match(self.match_id)
        if not match or match["status"] != "betting_open":
            await interaction.response.send_message(
                "Betting for this match is closed.", ephemeral=True
            )
            return

        await db.ensure_user_exists(str(interaction.user.id))

        success = await db.place_bet(
            self.match_id,
            str(interaction.user.id),
            self.bet_choice,
            amount,
            bet_type=self.bet_type,
        )
        if success:
            potential = int(amount * self.odds)
            await interaction.response.send_message(
                f"Bet placed! **{amount}** coins on **{self.display_name}**"
                f" ({BET_TYPES.get(self.bet_type, self.bet_type)})\n"
                f"Odds: **x{self.odds}** | Potential winnings: **{potential}** coins",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                "Insufficient coins or you already bet in this category.",
                ephemeral=True,
            )


# ── Solo kills over/under button ─────────────────────────────


class SoloKillsButton(discord.ui.Button["BettingView"]):
    """Button for betting over/under on solo player kills."""

    def __init__(self, match_id: str, player_name: str, over: bool) -> None:
        choice = "over" if over else "under"
        odds = get_odds("kills_solo", choice)
        side = f"Over {KILLS_SOLO_LINE}" if over else f"Under {KILLS_SOLO_LINE}"
        super().__init__(
            label=f"🎯 {side} x{odds}",
            style=discord.ButtonStyle.success if over else discord.ButtonStyle.danger,
            row=0,
        )
        self.match_id = match_id
        self.choice = choice
        self.player_name = player_name
        self._odds = odds

    async def callback(self, interaction: discord.Interaction) -> None:
        side = "Over" if self.choice == "over" else "Under"
        modal = BetAmountModal(
            self.match_id,
            bet_type="kills_solo",
            bet_choice=self.choice,
            display_name=f"{side} {KILLS_SOLO_LINE} ({self.player_name})",
            odds=self._odds,
        )
        await interaction.response.send_modal(modal)


# ── Player kill buttons ──────────────────────────────────────


class PlayerBetButton(discord.ui.Button["BettingView"]):
    """Button for betting on a specific player (kills)."""

    def __init__(self, player: dict, match_id: str, index: int, player_count: int) -> None:
        style_map = [
            discord.ButtonStyle.primary,
            discord.ButtonStyle.success,
            discord.ButtonStyle.danger,
            discord.ButtonStyle.secondary,
        ]
        self._odds = get_odds("kills", player["faceit_id"], player_count)
        super().__init__(
            label=f"{player['nickname']} x{self._odds}",
            style=style_map[index % len(style_map)],
            row=0,
        )
        self.player = player
        self.match_id = match_id
        self.player_count = player_count

    async def callback(self, interaction: discord.Interaction) -> None:
        modal = BetAmountModal(
            self.match_id,
            bet_type="kills",
            bet_choice=self.player["faceit_id"],
            display_name=self.player["nickname"],
            odds=self._odds,
        )
        await interaction.response.send_modal(modal)


# ── Category buttons ─────────────────────────────────────────


class TeamWinButton(discord.ui.Button["BettingView"]):
    def __init__(self, match_id: str, faction: str, team_name: str) -> None:
        odds = get_odds("team_win", faction)
        super().__init__(
            label=f"⚔️ {team_name} x{odds}",
            style=discord.ButtonStyle.primary if faction == "faction1" else discord.ButtonStyle.danger,
            row=1,
        )
        self.match_id = match_id
        self.faction = faction
        self.team_name = team_name
        self._odds = odds

    async def callback(self, interaction: discord.Interaction) -> None:
        modal = BetAmountModal(
            self.match_id, "team_win", self.faction, self.team_name, self._odds,
        )
        await interaction.response.send_modal(modal)


class TotalButton(discord.ui.Button["BettingView"]):
    def __init__(self, match_id: str, over: bool) -> None:
        choice = "over" if over else "under"
        odds = get_odds("total", choice)
        side = "Over" if over else "Under"
        super().__init__(
            label=f"📊 {side} {TOTAL_LINE} x{odds}",
            style=discord.ButtonStyle.success if over else discord.ButtonStyle.secondary,
            row=2,
        )
        self.match_id = match_id
        self.choice = choice
        self._display = f"{side} {TOTAL_LINE}"
        self._odds = odds

    async def callback(self, interaction: discord.Interaction) -> None:
        modal = BetAmountModal(
            self.match_id, "total", self.choice, self._display, self._odds,
        )
        await interaction.response.send_modal(modal)


class OvertimeButton(discord.ui.Button["BettingView"]):
    def __init__(self, match_id: str, yes: bool) -> None:
        choice = "yes" if yes else "no"
        odds = get_odds("overtime", choice)
        side = "Yes" if yes else "No"
        super().__init__(
            label=f"⏱️ OT {side} x{odds}",
            style=discord.ButtonStyle.success if yes else discord.ButtonStyle.danger,
            row=3,
        )
        self.match_id = match_id
        self.choice = choice
        self._display = f"Overtime — {side}"
        self._odds = odds

    async def callback(self, interaction: discord.Interaction) -> None:
        modal = BetAmountModal(
            self.match_id, "overtime", self.choice, self._display, self._odds,
        )
        await interaction.response.send_modal(modal)


class EvenOddButton(discord.ui.Button["BettingView"]):
    def __init__(self, match_id: str, even: bool) -> None:
        choice = "even" if even else "odd"
        odds = get_odds("even_odd", choice)
        side = "Even" if even else "Odd"
        super().__init__(
            label=f"🎲 {side} x{odds}",
            style=discord.ButtonStyle.primary if even else discord.ButtonStyle.secondary,
            row=3,
        )
        self.match_id = match_id
        self.choice = choice
        self._display = f"{'Even' if even else 'Odd'} round count"
        self._odds = odds

    async def callback(self, interaction: discord.Interaction) -> None:
        modal = BetAmountModal(
            self.match_id, "even_odd", self.choice, self._display, self._odds,
        )
        await interaction.response.send_modal(modal)


# ── Main betting view ─────────────────────────────────────────


class BettingView(discord.ui.View):
    """View with all bet category buttons."""

    def __init__(
        self,
        match_id: str,
        linked_players: list[dict],
        team_names: dict[str, str] | None = None,
        timeout_seconds: int = 120,
    ) -> None:
        super().__init__(timeout=timeout_seconds)
        self.match_id = match_id

        # Row 0: Kill buttons — solo mode or multi-player
        player_count = len(linked_players)
        if player_count == 1:
            solo_name = linked_players[0]["nickname"]
            self.add_item(SoloKillsButton(match_id, solo_name, over=True))
            self.add_item(SoloKillsButton(match_id, solo_name, over=False))
        else:
            for i, player in enumerate(linked_players):
                self.add_item(PlayerBetButton(player, match_id, i, player_count))

        # Row 1: Team win buttons
        t_names = team_names or {}
        self.add_item(TeamWinButton(match_id, "faction1", t_names.get("faction1", "Team 1")))
        self.add_item(TeamWinButton(match_id, "faction2", t_names.get("faction2", "Team 2")))

        # Row 2: Total over/under
        self.add_item(TotalButton(match_id, over=True))
        self.add_item(TotalButton(match_id, over=False))

        # Row 3: Overtime + Even/Odd
        self.add_item(OvertimeButton(match_id, yes=True))
        self.add_item(OvertimeButton(match_id, yes=False))
        self.add_item(EvenOddButton(match_id, even=True))
        self.add_item(EvenOddButton(match_id, even=False))

    async def on_timeout(self) -> None:
        for item in self.children:
            if hasattr(item, "disabled"):
                item.disabled = True  # type: ignore[union-attr]
