from __future__ import annotations

import aiosqlite
from datetime import datetime, timezone, timedelta
from typing import Optional

from config import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    discord_id TEXT PRIMARY KEY,
    faceit_player_id TEXT UNIQUE,
    faceit_nickname TEXT,
    balance INTEGER NOT NULL DEFAULT 1000
);

CREATE TABLE IF NOT EXISTS matches (
    match_id TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'detected',
    channel_message_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id TEXT NOT NULL,
    discord_id TEXT NOT NULL,
    bet_type TEXT NOT NULL DEFAULT 'kills',
    bet_choice TEXT NOT NULL,
    amount INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (match_id) REFERENCES matches(match_id),
    FOREIGN KEY (discord_id) REFERENCES users(discord_id),
    UNIQUE(match_id, discord_id, bet_type)
);

CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    discord_id TEXT NOT NULL,
    delta INTEGER NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);

CREATE TABLE IF NOT EXISTS daily_rewards (
    discord_id TEXT NOT NULL,
    reward_key TEXT NOT NULL,
    claimed_date TEXT NOT NULL DEFAULT (date('now')),
    match_id TEXT,
    PRIMARY KEY (discord_id, reward_key, claimed_date),
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);

CREATE TABLE IF NOT EXISTS player_stats (
    discord_id TEXT PRIMARY KEY,
    total_kills INTEGER NOT NULL DEFAULT 0,
    total_deaths INTEGER NOT NULL DEFAULT 0,
    total_assists INTEGER NOT NULL DEFAULT 0,
    total_wins INTEGER NOT NULL DEFAULT 0,
    total_matches INTEGER NOT NULL DEFAULT 0,
    times_top_fragger INTEGER NOT NULL DEFAULT 0,
    times_low_deaths INTEGER NOT NULL DEFAULT 0,
    times_25_kills INTEGER NOT NULL DEFAULT 0,
    daily_streak INTEGER NOT NULL DEFAULT 0,
    last_daily_complete TEXT,
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);

CREATE TABLE IF NOT EXISTS achievements (
    discord_id TEXT NOT NULL,
    achievement_key TEXT NOT NULL,
    unlocked_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (discord_id, achievement_key),
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);

CREATE TABLE IF NOT EXISTS multipliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    discord_id TEXT NOT NULL,
    multiplier REAL NOT NULL DEFAULT 2.0,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);

CREATE TABLE IF NOT EXISTS inventory (
    discord_id TEXT NOT NULL,
    title_key TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'shop',
    acquired_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (discord_id, title_key),
    FOREIGN KEY (discord_id) REFERENCES users(discord_id)
);
"""


async def init_db() -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        await conn.executescript(SCHEMA)
        # Migrations for existing DBs
        cursor = await conn.execute("PRAGMA table_info(users)")
        columns = {row[1] for row in await cursor.fetchall()}
        if "title" not in columns:
            await conn.execute("ALTER TABLE users ADD COLUMN title TEXT")
        if "drop_cases" not in columns:
            await conn.execute("ALTER TABLE users ADD COLUMN drop_cases INTEGER NOT NULL DEFAULT 0")
        if "stattrack_kills" not in columns:
            await conn.execute("ALTER TABLE users ADD COLUMN stattrack_kills INTEGER NOT NULL DEFAULT 0")
        if "stattrack_active" not in columns:
            await conn.execute("ALTER TABLE users ADD COLUMN stattrack_active INTEGER NOT NULL DEFAULT 0")

        cursor = await conn.execute("PRAGMA table_info(bets)")
        bet_cols = {row[1] for row in await cursor.fetchall()}
        if "bet_type" not in bet_cols:
            # Old bets table lacks bet_type/bet_choice — recreate it
            await conn.execute("DROP TABLE IF EXISTS bets")
            await conn.execute("""
                CREATE TABLE bets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id TEXT NOT NULL,
                    discord_id TEXT NOT NULL,
                    bet_type TEXT NOT NULL DEFAULT 'kills',
                    bet_choice TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    FOREIGN KEY (match_id) REFERENCES matches(match_id),
                    FOREIGN KEY (discord_id) REFERENCES users(discord_id),
                    UNIQUE(match_id, discord_id, bet_type)
                )
            """)

        # Battle Pass tables
        cursor = await conn.execute("PRAGMA table_info(battle_pass_seasons)")
        if not await cursor.fetchall():
            await conn.executescript("""
                CREATE TABLE IF NOT EXISTS battle_pass_seasons (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    season_num INTEGER NOT NULL UNIQUE,
                    starts_at  TEXT NOT NULL,
                    ends_at    TEXT NOT NULL,
                    is_active  INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS battle_pass_progress (
                    discord_id     TEXT NOT NULL,
                    season_id      INTEGER NOT NULL,
                    xp             INTEGER NOT NULL DEFAULT 0,
                    level          INTEGER NOT NULL DEFAULT 0,
                    claimed_levels TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (discord_id, season_id),
                    FOREIGN KEY (discord_id) REFERENCES users(discord_id),
                    FOREIGN KEY (season_id)  REFERENCES battle_pass_seasons(id)
                );
            """)

        await conn.commit()


# ── Level thresholds (pure constants, no Discord dependency) ──

LEVEL_THRESHOLDS: list[int] = [0]
_running = 0
for _lvl in range(1, 31):
    _running += 100 + (_lvl - 1) * 15
    LEVEL_THRESHOLDS.append(_running)
# LEVEL_THRESHOLDS[30] == 9525

MAX_BP_LEVEL = 30


def xp_to_level(xp: int) -> int:
    """Return current BP level (0-30) for a given XP amount."""
    level = 0
    for lvl in range(1, MAX_BP_LEVEL + 1):
        if xp >= LEVEL_THRESHOLDS[lvl]:
            level = lvl
        else:
            break
    return level


# ── User helpers ──────────────────────────────────────────────


async def ensure_user_exists(discord_id: str) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (discord_id, balance) VALUES (?, ?)",
            (discord_id, config.STARTING_BALANCE),
        )
        await db.commit()


async def link_user(discord_id: str, faceit_player_id: str, faceit_nickname: str) -> None:
    await ensure_user_exists(discord_id)
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET faceit_player_id = ?, faceit_nickname = ? WHERE discord_id = ?",
            (faceit_player_id, faceit_nickname, discord_id),
        )
        await db.commit()


async def unlink_user(discord_id: str) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET faceit_player_id = NULL, faceit_nickname = NULL WHERE discord_id = ?",
            (discord_id,),
        )
        await db.commit()


async def get_user(discord_id: str) -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM users WHERE discord_id = ?", (discord_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_all_linked_users() -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM users WHERE faceit_player_id IS NOT NULL"
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def get_balance(discord_id: str) -> int:
    user = await get_user(discord_id)
    return user["balance"] if user else config.STARTING_BALANCE


# ── Economy helpers ───────────────────────────────────────────


async def place_bet(
    match_id: str,
    discord_id: str,
    bet_choice: str,
    amount: int,
    bet_type: str = "kills",
) -> bool:
    """Atomically check balance, deduct, insert bet, log to ledger.

    One bet per user per match per bet_type (UNIQUE constraint).
    Uses BEGIN IMMEDIATE for race-condition safety.
    """
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            cursor = await db.execute(
                "SELECT balance FROM users WHERE discord_id = ?", (discord_id,)
            )
            row = await cursor.fetchone()
            if row is None or row[0] < amount:
                await db.execute("ROLLBACK")
                return False

            await db.execute(
                "UPDATE users SET balance = balance - ? WHERE discord_id = ?",
                (amount, discord_id),
            )
            await db.execute(
                "INSERT INTO bets (match_id, discord_id, bet_type, bet_choice, amount) "
                "VALUES (?, ?, ?, ?, ?)",
                (match_id, discord_id, bet_type, bet_choice, amount),
            )
            await db.execute(
                "INSERT INTO ledger (discord_id, delta, reason) VALUES (?, ?, ?)",
                (discord_id, -amount, f"Bet ({bet_type}) on match {match_id}"),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            await db.execute("ROLLBACK")
            return False
        except Exception:
            await db.execute("ROLLBACK")
            raise


async def refund_bet(bet_id: int, discord_id: str, amount: int) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE discord_id = ?",
            (amount, discord_id),
        )
        await db.execute(
            "INSERT INTO ledger (discord_id, delta, reason) VALUES (?, ?, ?)",
            (discord_id, amount, f"Refund for bet #{bet_id}"),
        )
        await db.commit()


async def credit_winnings(discord_id: str, amount: int, reason: str) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE discord_id = ?",
            (amount, discord_id),
        )
        await db.execute(
            "INSERT INTO ledger (discord_id, delta, reason) VALUES (?, ?, ?)",
            (discord_id, amount, reason),
        )
        await db.commit()


async def get_top_balances(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT discord_id, balance FROM users ORDER BY balance DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


# ── Reward helpers ────────────────────────────────────────────


async def grant_reward(discord_id: str, amount: int, reason: str) -> None:
    """Credit coins and log to ledger."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE discord_id = ?",
            (amount, discord_id),
        )
        await db.execute(
            "INSERT INTO ledger (discord_id, delta, reason) VALUES (?, ?, ?)",
            (discord_id, amount, reason),
        )
        await db.commit()


async def get_claimed_daily_rewards(discord_id: str) -> set[str]:
    """Return reward keys already claimed today."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        cursor = await db.execute(
            "SELECT reward_key FROM daily_rewards "
            "WHERE discord_id = ? AND claimed_date = date('now')",
            (discord_id,),
        )
        rows = await cursor.fetchall()
        return {row[0] for row in rows}


async def mark_daily_rewards(
    discord_id: str, reward_keys: list[str], match_id: str,
) -> None:
    """Record reward keys as claimed for today."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.executemany(
            "INSERT OR IGNORE INTO daily_rewards (discord_id, reward_key, match_id) "
            "VALUES (?, ?, ?)",
            [(discord_id, key, match_id) for key in reward_keys],
        )
        await db.commit()


# ── Player stats helpers ──────────────────────────────────────


async def get_player_stats(discord_id: str) -> dict:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM player_stats WHERE discord_id = ?", (discord_id,)
        )
        row = await cursor.fetchone()
        if row:
            return dict(row)
        return {
            "discord_id": discord_id,
            "total_kills": 0, "total_deaths": 0, "total_assists": 0,
            "total_wins": 0, "total_matches": 0,
            "times_top_fragger": 0, "times_low_deaths": 0, "times_25_kills": 0,
            "daily_streak": 0, "last_daily_complete": None,
        }


async def update_player_stats(
    discord_id: str,
    kills: int,
    deaths: int,
    assists: int,
    won: bool,
    was_top_fragger: bool,
    had_low_deaths: bool,
    had_25_kills: bool,
) -> dict:
    """Increment cumulative stats after a match. Returns updated stats."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "INSERT INTO player_stats (discord_id, total_kills, total_deaths, "
            "total_assists, total_wins, total_matches, times_top_fragger, "
            "times_low_deaths, times_25_kills) "
            "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?) "
            "ON CONFLICT(discord_id) DO UPDATE SET "
            "total_kills = total_kills + excluded.total_kills, "
            "total_deaths = total_deaths + excluded.total_deaths, "
            "total_assists = total_assists + excluded.total_assists, "
            "total_wins = total_wins + excluded.total_wins, "
            "total_matches = total_matches + 1, "
            "times_top_fragger = times_top_fragger + excluded.times_top_fragger, "
            "times_low_deaths = times_low_deaths + excluded.times_low_deaths, "
            "times_25_kills = times_25_kills + excluded.times_25_kills",
            (
                discord_id, kills, deaths, assists,
                1 if won else 0,
                1 if was_top_fragger else 0,
                1 if had_low_deaths else 0,
                1 if had_25_kills else 0,
            ),
        )
        await db.commit()
    return await get_player_stats(discord_id)


async def update_daily_streak(discord_id: str) -> int:
    """Mark today as daily-complete. Returns new streak count."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        # Ensure row exists
        await db.execute(
            "INSERT OR IGNORE INTO player_stats (discord_id) VALUES (?)",
            (discord_id,),
        )
        cursor = await db.execute(
            "SELECT daily_streak, last_daily_complete FROM player_stats "
            "WHERE discord_id = ?", (discord_id,),
        )
        row = await cursor.fetchone()
        streak = row[0] if row else 0
        last_date = row[1] if row else None

        today = "date('now')"
        yesterday = "date('now', '-1 day')"

        if last_date:
            # Check if last complete was yesterday (continue streak) or today (already counted)
            check = await db.execute(
                f"SELECT ? = date('now'), ? = date('now', '-1 day')",
                (last_date, last_date),
            )
            result = await check.fetchone()
            is_today = result[0]
            is_yesterday = result[1]

            if is_today:
                await db.commit()
                return streak
            elif is_yesterday:
                streak += 1
            else:
                streak = 1
        else:
            streak = 1

        await db.execute(
            "UPDATE player_stats SET daily_streak = ?, last_daily_complete = date('now') "
            "WHERE discord_id = ?",
            (streak, discord_id),
        )
        await db.commit()
        return streak


# ── Achievement helpers ──────────────────────────────────────


async def get_unlocked_achievements(discord_id: str) -> set[str]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        cursor = await db.execute(
            "SELECT achievement_key FROM achievements WHERE discord_id = ?",
            (discord_id,),
        )
        rows = await cursor.fetchall()
        return {row[0] for row in rows}


async def unlock_achievement(discord_id: str, key: str) -> bool:
    """Unlock an achievement. Returns True if newly unlocked."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        try:
            await db.execute(
                "INSERT INTO achievements (discord_id, achievement_key) VALUES (?, ?)",
                (discord_id, key),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False


async def set_title(discord_id: str, title: str | None) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "UPDATE users SET title = ? WHERE discord_id = ?",
            (title, discord_id),
        )
        await db.commit()


# ── Multiplier helpers ───────────────────────────────────────


async def add_multiplier(discord_id: str, multiplier: float, hours: int) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "INSERT INTO multipliers (discord_id, multiplier, expires_at) "
            "VALUES (?, ?, datetime('now', ? || ' hours'))",
            (discord_id, multiplier, str(hours)),
        )
        await db.commit()


async def get_active_multiplier(discord_id: str) -> float:
    """Return the highest active multiplier, or 1.0 if none."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        cursor = await db.execute(
            "SELECT MAX(multiplier) FROM multipliers "
            "WHERE discord_id = ? AND expires_at > datetime('now')",
            (discord_id,),
        )
        row = await cursor.fetchone()
        return row[0] if row and row[0] else 1.0


async def consume_multiplier_charge(discord_id: str) -> float:
    """Get and clean up active multiplier. Returns the multiplier value."""
    mult = await get_active_multiplier(discord_id)
    # Clean expired
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "DELETE FROM multipliers WHERE expires_at <= datetime('now')"
        )
        await db.commit()
    return mult


# ── Match helpers ─────────────────────────────────────────────


async def upsert_match(match_id: str, status: str) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute(
            "INSERT INTO matches (match_id, status) VALUES (?, ?) "
            "ON CONFLICT(match_id) DO UPDATE SET status = excluded.status",
            (match_id, status),
        )
        await db.commit()


async def get_match(match_id: str) -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM matches WHERE match_id = ?", (match_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_active_matches() -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM matches WHERE status NOT IN ('settled', 'cancelled')"
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def update_match_status(
    match_id: str, status: str, message_id: Optional[str] = None
) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        if message_id is not None:
            await db.execute(
                "UPDATE matches SET status = ?, channel_message_id = ? WHERE match_id = ?",
                (status, message_id, match_id),
            )
        else:
            await db.execute(
                "UPDATE matches SET status = ? WHERE match_id = ?",
                (status, match_id),
            )
        await db.commit()


async def get_bets_for_match(match_id: str) -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM bets WHERE match_id = ?", (match_id,))
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


# ── Inventory / shop helpers ────────────────────────────────


async def buy_item(discord_id: str, title_key: str, price: int, source: str = "shop") -> bool:
    """Atomically check balance, deduct, add to inventory, log to ledger."""
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            cursor = await db.execute(
                "SELECT balance FROM users WHERE discord_id = ?", (discord_id,)
            )
            row = await cursor.fetchone()
            if row is None or row[0] < price:
                await db.execute("ROLLBACK")
                return False

            await db.execute(
                "UPDATE users SET balance = balance - ? WHERE discord_id = ?",
                (price, discord_id),
            )
            await db.execute(
                "INSERT INTO inventory (discord_id, title_key, source) VALUES (?, ?, ?)",
                (discord_id, title_key, source),
            )
            await db.execute(
                "INSERT INTO ledger (discord_id, delta, reason) VALUES (?, ?, ?)",
                (discord_id, -price, f"Shop: {title_key}"),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            await db.execute("ROLLBACK")
            return False
        except Exception:
            await db.execute("ROLLBACK")
            raise


async def get_inventory(discord_id: str) -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT title_key, source FROM inventory WHERE discord_id = ?",
            (discord_id,),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]


async def has_item(discord_id: str, title_key: str) -> bool:
    async with aiosqlite.connect(config.DATABASE_PATH) as db:
        cursor = await db.execute(
            "SELECT 1 FROM inventory WHERE discord_id = ? AND title_key = ?",
            (discord_id, title_key),
        )
        return await cursor.fetchone() is not None


async def remove_item(discord_id: str, title_key: str) -> bool:
    """Remove a title from user's inventory. Returns True if it existed."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        cursor = await conn.execute(
            "DELETE FROM inventory WHERE discord_id = ? AND title_key = ?",
            (discord_id, title_key),
        )
        await conn.commit()
        return cursor.rowcount > 0


async def add_drop_case(discord_id: str, count: int = 1) -> None:
    """Add drop case(s) to user."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE users SET drop_cases = drop_cases + ? WHERE discord_id = ?",
            (count, discord_id),
        )
        await conn.commit()


async def get_drop_cases(discord_id: str) -> int:
    """Get number of drop cases user has."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        cursor = await conn.execute(
            "SELECT drop_cases FROM users WHERE discord_id = ?",
            (discord_id,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0


async def use_drop_case(discord_id: str) -> bool:
    """Use one drop case. Returns True if user had one."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        cursor = await conn.execute(
            "UPDATE users SET drop_cases = drop_cases - 1 WHERE discord_id = ? AND drop_cases > 0",
            (discord_id,),
        )
        await conn.commit()
        return cursor.rowcount > 0


# ── StatTrack helpers ─────────────────────────────────────


async def reset_stattrack(discord_id: str) -> None:
    """Reset stattrack kills to 0 and deactivate tracking."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE users SET stattrack_kills = 0, stattrack_active = 0 WHERE discord_id = ?",
            (discord_id,),
        )
        await conn.commit()


async def activate_stattrack(discord_id: str) -> None:
    """Activate stattrack — start counting kills from now (reset counter)."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE users SET stattrack_kills = 0, stattrack_active = 1 WHERE discord_id = ?",
            (discord_id,),
        )
        await conn.commit()


async def deactivate_stattrack(discord_id: str) -> None:
    """Deactivate stattrack tracking (keeps kill count)."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE users SET stattrack_active = 0 WHERE discord_id = ?",
            (discord_id,),
        )
        await conn.commit()


async def add_stattrack_kills(discord_id: str, kills: int) -> int:
    """Add kills to stattrack counter if active. Returns new total."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE users SET stattrack_kills = stattrack_kills + ? "
            "WHERE discord_id = ? AND stattrack_active = 1",
            (kills, discord_id),
        )
        await conn.commit()
    user = await get_user(discord_id)
    return user.get("stattrack_kills", 0) if user else 0


async def get_stattrack_kills(discord_id: str) -> int:
    """Get current stattrack kill count."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        cursor = await conn.execute(
            "SELECT stattrack_kills FROM users WHERE discord_id = ?",
            (discord_id,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0


# ── Battle Pass helpers ──────────────────────────────────────

SEASON_DURATION_DAYS = 30


async def get_active_season() -> Optional[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cursor = await conn.execute(
            "SELECT * FROM battle_pass_seasons WHERE is_active = 1 LIMIT 1"
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def create_new_season(season_num: int) -> dict:
    starts_at = datetime.now(timezone.utc)
    ends_at = starts_at + timedelta(days=SEASON_DURATION_DAYS)
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "INSERT INTO battle_pass_seasons (season_num, starts_at, ends_at, is_active) "
            "VALUES (?, ?, ?, 1)",
            (season_num, starts_at.isoformat(), ends_at.isoformat()),
        )
        await conn.commit()
    return await get_active_season()


async def close_active_season(season_id: int) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE battle_pass_seasons SET is_active = 0 WHERE id = ?",
            (season_id,),
        )
        await conn.commit()


async def get_or_create_bp_progress(discord_id: str, season_id: int) -> dict:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute(
            "INSERT OR IGNORE INTO battle_pass_progress (discord_id, season_id) "
            "VALUES (?, ?)",
            (discord_id, season_id),
        )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT * FROM battle_pass_progress WHERE discord_id = ? AND season_id = ?",
            (discord_id, season_id),
        )
        row = await cursor.fetchone()
        return dict(row)


async def grant_bp_xp(discord_id: str, season_id: int, xp_amount: int) -> dict:
    """Add XP, recalculate level, return updated progress dict."""
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute(
            "INSERT INTO battle_pass_progress (discord_id, season_id, xp) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(discord_id, season_id) DO UPDATE SET "
            "xp = xp + excluded.xp",
            (discord_id, season_id, xp_amount),
        )
        await conn.commit()
        cursor = await conn.execute(
            "SELECT xp FROM battle_pass_progress WHERE discord_id = ? AND season_id = ?",
            (discord_id, season_id),
        )
        row = await cursor.fetchone()
        new_xp = row["xp"]

    new_level = xp_to_level(new_xp)

    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE battle_pass_progress SET level = ? "
            "WHERE discord_id = ? AND season_id = ?",
            (new_level, discord_id, season_id),
        )
        await conn.commit()

    return await get_or_create_bp_progress(discord_id, season_id)


async def update_bp_claimed_levels(
    discord_id: str, season_id: int, claimed_levels_str: str
) -> None:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        await conn.execute(
            "UPDATE battle_pass_progress SET claimed_levels = ? "
            "WHERE discord_id = ? AND season_id = ?",
            (claimed_levels_str, discord_id, season_id),
        )
        await conn.commit()


async def get_bp_leaderboard(season_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(config.DATABASE_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        cursor = await conn.execute(
            "SELECT discord_id, level, xp FROM battle_pass_progress "
            "WHERE season_id = ? ORDER BY level DESC, xp DESC LIMIT ?",
            (season_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(r) for r in rows]
