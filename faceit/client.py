from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

import aiohttp
from curl_cffi.requests import AsyncSession

from config import config

logger = logging.getLogger(__name__)

# FACEIT internal API used for finding ongoing matches (the open API
# history endpoint only returns finished matches).
FACEIT_INTERNAL_API = "https://api.faceit.com"

# Match states that indicate an active (not yet finished) match.
ACTIVE_STATES = "CHECK_IN,VOTING,CONFIGURING,READY,ONGOING,MANUAL_RESULT,PAUSED"


@dataclass
class FaceitPlayer:
    player_id: str
    nickname: str
    game_player_id: str


@dataclass
class FaceitMatch:
    match_id: str
    status: str  # CONFIGURING, READY, ONGOING, FINISHED, CANCELLED
    game: str
    teams: dict  # faction1 / faction2 with rosters
    started_at: Optional[int] = None
    finished_at: Optional[int] = None


@dataclass
class MatchResult:
    winner_faction: str  # "faction1" or "faction2"
    score: dict[str, int]  # {"faction1": 13, "faction2": 7}
    total_rounds: int
    has_overtime: bool  # total_rounds > 24 (MR12)
    team_names: dict[str, str]  # {"faction1": "team_Alpha", ...}
    winner_roster: set[str]  # player IDs on winning team


@dataclass
class PlayerMatchStats:
    player_id: str
    nickname: str
    kills: int
    deaths: int
    assists: int
    kr_ratio: float


class FaceitClient:
    """Async wrapper around the FACEIT Data API v4 + internal match API."""

    def __init__(self) -> None:
        self._session: Optional[aiohttp.ClientSession] = None
        self._internal_session: Optional[aiohttp.ClientSession] = None  # kept for compat
        self._semaphore = asyncio.Semaphore(5)
        self._base_url = config.FACEIT_BASE_URL
        self._headers = {
            "Authorization": f"Bearer {config.FACEIT_API_KEY}",
            "Accept": "application/json",
        }

    async def start(self) -> None:
        self._session = aiohttp.ClientSession(headers=self._headers)

    async def close(self) -> None:
        if self._session:
            await self._session.close()

    # ── Internal request helpers ──────────────────────────────

    async def _get(self, endpoint: str, params: dict | None = None) -> Optional[dict]:
        """Rate-limited GET to the open API (data/v4)."""
        return await self._request(f"{self._base_url}{endpoint}", params)

    async def _get_internal(self, url: str, params: dict | None = None) -> Optional[dict | list]:
        """GET to FACEIT internal API."""
        return await self._request(url, params)

    async def _request(self, url: str, params: dict | None = None) -> Optional[dict | list]:
        """Rate-limited GET with retry on 429."""
        if not self._session:
            raise RuntimeError("FaceitClient not started. Call .start() first.")

        async with self._semaphore:
            for attempt in range(3):
                try:
                    async with self._session.get(url, params=params) as resp:
                        if resp.status == 200:
                            return await resp.json()
                        if resp.status == 429:
                            retry_after = int(resp.headers.get("Retry-After", "5"))
                            logger.warning("FACEIT rate limited, waiting %ds", retry_after)
                            await asyncio.sleep(retry_after)
                            continue
                        if resp.status == 404:
                            return None
                        text = await resp.text()
                        logger.error("FACEIT API %s %s: %s", resp.status, url, text[:200])
                        return None
                except aiohttp.ClientError as exc:
                    logger.error("FACEIT request error: %s", exc)
                    if attempt < 2:
                        await asyncio.sleep(2)
                    continue
        return None

    # ── Public methods ────────────────────────────────────────

    async def get_player_by_nickname(self, nickname: str) -> Optional[FaceitPlayer]:
        data = await self._get("/players", params={"nickname": nickname, "game": config.GAME_ID})
        if not data:
            return None
        return FaceitPlayer(
            player_id=data["player_id"],
            nickname=data["nickname"],
            game_player_id=(
                data.get("games", {})
                .get(config.GAME_ID, {})
                .get("game_player_id", "")
            ),
        )

    async def get_player_ongoing_match(self, player_id: str) -> Optional[str]:
        """Check if a player is currently in an active match.

        Uses curl_cffi to impersonate Chrome TLS fingerprint and bypass
        Cloudflare on api.faceit.com. Returns the match_id or None.
        """
        url = f"{FACEIT_INTERNAL_API}/match/v1/matches/groupByState?userId={player_id}"

        async with self._semaphore:
            try:
                async with AsyncSession() as session:
                    resp = await session.get(
                        url,
                        impersonate="chrome110",
                        headers={"Accept": "application/json"},
                        timeout=15,
                    )
                    data = resp.json()
            except Exception as exc:
                logger.error("Internal API (curl_cffi) error for player %s: %s", player_id, exc)
                return None

        payload = data.get("payload", {})

        # Check all active states in priority order
        for state in ("ONGOING", "READY", "CONFIGURING", "VOTING", "CHECK_IN", "MANUAL_RESULT", "PAUSED"):
            matches = payload.get(state, [])
            if matches:
                match_id = matches[0].get("id")
                if match_id:
                    logger.info(
                        "Player %s has %s match: %s", player_id, state, match_id
                    )
                    return match_id

        return None

    async def get_match(self, match_id: str) -> Optional[FaceitMatch]:
        data = await self._get(f"/matches/{match_id}")
        if not data:
            return None
        return FaceitMatch(
            match_id=data["match_id"],
            status=data.get("status", "UNKNOWN"),
            game=data.get("game", ""),
            teams=data.get("teams", {}),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
        )

    async def get_match_result(self, match_id: str) -> Optional[MatchResult]:
        """Fetch match result with scores, winner, and round totals."""
        data = await self._get(f"/matches/{match_id}")
        if not data:
            return None
        results = data.get("results", {})
        winner_faction = results.get("winner")
        score = results.get("score", {})

        if not winner_faction or not score:
            return None

        f1_score = int(score.get("faction1", 0))
        f2_score = int(score.get("faction2", 0))
        total_rounds = f1_score + f2_score

        teams = data.get("teams", {})
        team_names = {}
        winner_roster: set[str] = set()
        for faction in ("faction1", "faction2"):
            team = teams.get(faction, {})
            team_names[faction] = team.get("name", faction)
            if faction == winner_faction:
                for p in team.get("roster", []):
                    winner_roster.add(p.get("player_id", ""))

        return MatchResult(
            winner_faction=winner_faction,
            score={"faction1": f1_score, "faction2": f2_score},
            total_rounds=total_rounds,
            has_overtime=total_rounds > 24,
            team_names=team_names,
            winner_roster=winner_roster,
        )

    async def get_match_stats(self, match_id: str) -> Optional[list[PlayerMatchStats]]:
        data = await self._get(f"/matches/{match_id}/stats")
        if not data or not data.get("rounds"):
            return None
        players: list[PlayerMatchStats] = []
        for round_data in data["rounds"]:
            for team in round_data.get("teams", []):
                for player in team.get("players", []):
                    stats = player.get("player_stats", {})
                    players.append(
                        PlayerMatchStats(
                            player_id=player["player_id"],
                            nickname=player.get("nickname", ""),
                            kills=int(stats.get("Kills", 0)),
                            deaths=int(stats.get("Deaths", 0)),
                            assists=int(stats.get("Assists", 0)),
                            kr_ratio=float(stats.get("K/R Ratio", 0.0)),
                        )
                    )
        return players

    async def find_active_match_for_players(
        self, player_ids: list[str]
    ) -> dict[str, dict]:
        """Check if any linked players are in active matches.

        Uses the internal FACEIT match API to find ongoing matches,
        then fetches full details via the open API.

        Returns ``{match_id: {"match": FaceitMatch, "linked_players": set[str]}}``
        for matches with >= 2 linked players.
        """
        # Check each player for an active match
        tasks = [self.get_player_ongoing_match(pid) for pid in player_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        player_match_map: dict[str, set[str]] = {}  # match_id -> {player_ids}
        for pid, result in zip(player_ids, results):
            if isinstance(result, Exception):
                logger.warning("Error checking player %s: %s", pid, result)
                continue
            if result is None:
                continue
            player_match_map.setdefault(result, set()).add(pid)

        if player_match_map:
            logger.info(
                "Active matches found: %s",
                {mid: len(pids) for mid, pids in player_match_map.items()},
            )
        else:
            logger.info("No active matches found for any linked player")

        active_matches: dict[str, dict] = {}
        for mid, pids in player_match_map.items():
            # Fetch full match details from open API
            match = await self.get_match(mid)
            if not match:
                logger.warning("  Match %s: could not fetch details", mid)
                continue

            logger.info("  Match %s: status=%s", mid, match.status)

            # Extract roster
            roster_ids: set[str] = set()
            for faction in ("faction1", "faction2"):
                team = match.teams.get(faction, {})
                for p in team.get("roster", []):
                    roster_ids.add(p.get("player_id", ""))

            linked_in_match = roster_ids.intersection(set(player_ids))
            logger.info("  Match %s: %d linked player(s) in roster", mid, len(linked_in_match))

            if len(linked_in_match) >= 1:
                active_matches[mid] = {
                    "match": match,
                    "linked_players": linked_in_match,
                }

        return active_matches
