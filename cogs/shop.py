from __future__ import annotations

import asyncio
import datetime
import random
import logging
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands

import db

logger = logging.getLogger(__name__)


# ── Title definitions ────────────────────────────────────────


@dataclass
class ShopTitle:
    name: str
    emoji: str
    rarity: str  # "mil_spec", "restricted", "classified", "covert", "gold", "legendary"
    price: int
    buyable: bool = True  # False = only from case


SHOP_TITLES: dict[str, ShopTitle] = {
    # 🔵 Mil-Spec (mil_spec) — 100-700
    "player":       ShopTitle("Player", "🎮", "mil_spec", 100),
    "recruit":      ShopTitle("Recruit", "📋", "mil_spec", 100),
    "spectator":    ShopTitle("Spectator", "👁️", "mil_spec", 200),
    "resident":     ShopTitle("Local", "🏠", "mil_spec", 200),
    "regular":      ShopTitle("Regular", "☕", "mil_spec", 300),
    "fan":          ShopTitle("Fan", "📣", "mil_spec", 300),
    "amateur":      ShopTitle("Amateur", "🎲", "mil_spec", 400),
    "enthusiast":   ShopTitle("Enthusiast", "💡", "mil_spec", 500),
    "bot":          ShopTitle("Bot", "🤖", "mil_spec", 600),
    "sonya":        ShopTitle("Sleepyhead", "😴", "mil_spec", 700),
    # 🟣 Restricted — 700-1500
    "silver_soul":  ShopTitle("Silver at Heart", "🥈", "restricted", 700),
    "ecofragger":   ShopTitle("Eco Fragger", "🔪", "restricted", 800),
    "smoked":       ShopTitle("Smoke Baron", "🌫️", "restricted", 900),
    "saveking":     ShopTitle("Save King", "👑", "restricted", 1000),
    "baiter":       ShopTitle("Baiter", "🎣", "restricted", 1100),
    "bush":         ShopTitle("Bush", "🌿", "restricted", 1200),
    "decoy":        ShopTitle("Living Decoy", "💨", "restricted", 1300),
    "actor":        ShopTitle("Actor", "🎭", "restricted", 1500),
    # 🩷 Classified — 1600-5000
    "teamflash":    ShopTitle("Team Flasher", "🔦", "classified", 1600),
    "clutchfail":   ShopTitle("Clutch Failed", "🤡", "classified", 2000),
    "runboost":     ShopTitle("Run Boost Master", "🏃", "classified", 2500),
    "zerodmg":      ShopTitle("0 Damage per Round", "💀", "classified", 3000),
    "322master":    ShopTitle("322 Master", "💸", "classified", 4000),
    "molotov_self": ShopTitle("Self-Molotov'd", "🔥", "classified", 5000),
    # 🔴 Covert — 5000-10000
    "strogo":       ShopTitle("Low-tab Boss - StRoGo", "🐀", "covert", 9000),
    "aim_god":      ShopTitle("God-like Aim (Not Really)", "😇", "covert", 6000),
    "rush_b":       ShopTitle("RUSH B DON'T STOP", "🅱️", "covert", 7000),
    "dropped_awp":  ShopTitle("Dropped AWP and Died", "💚", "covert", 8000),
    "global":       ShopTitle("Budget Global Elite", "🌍", "covert", 10000),
    # 🟡 Gold — 11000-30000
    "deko":         ShopTitle("deko's Apprentice", "🐐", "gold", 11000),
    "donk":         ShopTitle("Budget donk", "🇷🇺", "gold", 20000),
    "royal":        ShopTitle("Royalty", "👑", "gold", 30000),
    # ⚡ Legendary — case only
    "stattrack":    ShopTitle("STATTRACK", "⚡", "legendary", 0, buyable=False),
    "gradient":     ShopTitle("GRADIENT", "🌈", "legendary", 0, buyable=False),
    "dragonlore":   ShopTitle("DRAGON LORE", "🐉", "legendary", 0, buyable=False),
    # 🎖️ Battle Pass (exclusive, not buyable, not in cases)
    "bp_scout":     ShopTitle("Scout", "🔭", "battlepass", 0, buyable=False),
    "bp_warrior":   ShopTitle("Season Warrior", "⚔️", "battlepass", 0, buyable=False),
    "bp_elite":     ShopTitle("Elite", "🌟", "battlepass", 0, buyable=False),
    "bp_champion":  ShopTitle("Season Champion", "🏆", "battlepass", 0, buyable=False),
    # 🎮 CS2 CASE — CS2 CASE only, cannot buy or sell
    # 🔵 Blue (79.92%)
    "cs2_nubik":            ShopTitle("NOOB", "🐣", "mil_spec", 500, buyable=False),
    "cs2_afk":              ShopTitle("AFK HERO", "😴", "mil_spec", 500, buyable=False),
    "cs2_beer_sniper":      ShopTitle("BEER SNIPER", "🍺", "mil_spec", 500, buyable=False),
    "cs2_camper":           ShopTitle("CAMPER", "🏕️", "mil_spec", 500, buyable=False),
    "cs2_lamer":            ShopTitle("LAMER", "💻", "mil_spec", 500, buyable=False),
    "cs2_troll":            ShopTitle("TROLL", "🧌", "mil_spec", 500, buyable=False),
    # 🟣 Purple (15.98%)
    "cs2_eco_frag":         ShopTitle("ECO FRAG", "🔪", "restricted", 1000, buyable=False),
    "cs2_teamkiller":       ShopTitle("TEAMKILLER", "💀", "restricted", 1000, buyable=False),
    "cs2_rusher":           ShopTitle("RUSH B", "🅱️", "restricted", 1000, buyable=False),
    "cs2_deserter":         ShopTitle("DESERTER", "🏃", "restricted", 1000, buyable=False),
    # 🩷 Pink (3.2%)
    "cs2_headshot":         ShopTitle("HEADSHOT MACHINE", "🎯", "classified", 2500, buyable=False),
    "cs2_glock_god":        ShopTitle("GLOCK 18 GOD", "🔫", "classified", 2500, buyable=False),
    "cs2_eco_winner":       ShopTitle("FULL ECO WINNER", "💰", "classified", 2500, buyable=False),
    "cs2_nitik":            ShopTitle("CRYBABY - SKYWHYWALKER", "😭", "classified", 2500, buyable=False),
    # 🔴 Red (0.64%)
    "cs2_faceit10":         ShopTitle("FACEIT LVL 10", "🏅", "covert", 6000, buyable=False),
    "cs2_global_elite":     ShopTitle("GLOBAL ELITE", "🌍", "covert", 6000, buyable=False),
    "cs2_strogo_mentality": ShopTitle("STROGO MENTALITY", "😤", "covert", 6000, buyable=False),
    "cs2_deko_mentality":   ShopTitle("DEKO MENTALITY", "🐐", "covert", 6000, buyable=False),
    # 🌟 Gold (0.26%)
    "cs2_vai_za_drop":      ShopTitle("GIMME THE DROP", "💸", "gold", 12000, buyable=False),
    "cs2_syn_shluhi":       ShopTitle("SON OF A GUN", "🤬", "gold", 12000, buyable=False),
}

# Pre-group by rarity for lootbox rolls
_BY_RARITY: dict[str, list[str]] = {}
for _key, _t in SHOP_TITLES.items():
    _BY_RARITY.setdefault(_t.rarity, []).append(_key)


# ── Case definition ──────────────────────────────────────────

CASE_PRICE = 500
CASE_CHANCES: dict[str, float] = {
    "mil_spec": 0.4974,
    "restricted": 0.25,
    "classified": 0.15,
    "covert": 0.08,
    "gold": 0.02,
    "legendary": 0.0026,
}

# Drop case — drops after matches, better odds
DROP_CASE_CHANCE = 0.25  # 25% chance to drop after a match
DROP_CASE_CHANCES: dict[str, float] = {
    "mil_spec": 0.2948,
    "restricted": 0.30,
    "classified": 0.22,
    "covert": 0.13,
    "gold": 0.05,
    "legendary": 0.0052,
}

DUPLICATE_REFUND_RATIO = 0.40  # 40% of case price back on duplicate

# Rarity order (worst to best) for display
RARITY_ORDER = ["mil_spec", "restricted", "classified", "covert", "gold", "legendary", "battlepass"]

RARITY_DISPLAY: dict[str, str] = {
    "mil_spec": "🔵 Mil-Spec",
    "restricted": "🟣 Restricted",
    "classified": "🩷 Classified",
    "covert": "🔴 Covert",
    "gold": "🟡 Gold",
    "legendary": "⚡ Legendary",
    "battlepass": "🎖️ Battle Pass",
}

RARITY_COLOR: dict[str, discord.Color] = {
    "mil_spec": discord.Color.blue(),
    "restricted": discord.Color.purple(),
    "classified": discord.Color.fuchsia(),
    "covert": discord.Color.red(),
    "gold": discord.Color.gold(),
    "legendary": discord.Color.from_rgb(255, 125, 0),  # bright orange
    "battlepass": discord.Color.from_rgb(100, 200, 255),  # light blue
}


def roll_case(
    owned_keys: set[str],
    chances: dict[str, float] | None = None,
) -> tuple[str, ShopTitle, bool]:
    """Roll the case. Returns (title_key, ShopTitle, is_duplicate)."""
    if chances is None:
        chances = CASE_CHANCES
    roll = random.random()
    cumulative = 0.0
    chosen_rarity = "mil_spec"
    for rarity, chance in chances.items():
        cumulative += chance
        if roll <= cumulative:
            chosen_rarity = rarity
            break

    # Exclude CS2 case titles — they only drop from /cs2case
    pool = [k for k in _BY_RARITY.get(chosen_rarity, []) if k not in _CS2_CASE_KEYS]
    unowned = [k for k in pool if k not in owned_keys]

    if unowned:
        key = random.choice(unowned)
        return key, SHOP_TITLES[key], False
    else:
        key = random.choice(pool)
        return key, SHOP_TITLES[key], True


# ── CS2 Case ─────────────────────────────────────────────────

CS2_CASE_PRICE = 1000

# Exact CS2 case drop chances
CS2_CASE_CHANCES: dict[str, float] = {
    "mil_spec":   0.7992,
    "restricted": 0.1598,
    "classified": 0.032,
    "covert":     0.0064,
    "gold":       0.0026,
}

_CS2_CASE_KEYS: set[str] = {
    "cs2_nubik", "cs2_afk", "cs2_beer_sniper", "cs2_camper", "cs2_lamer", "cs2_troll",
    "cs2_eco_frag", "cs2_teamkiller", "cs2_rusher", "cs2_deserter",
    "cs2_headshot", "cs2_glock_god", "cs2_eco_winner", "cs2_nitik",
    "cs2_faceit10", "cs2_global_elite", "cs2_strogo_mentality", "cs2_deko_mentality",
    "cs2_vai_za_drop", "cs2_syn_shluhi",
}

_CS2_BY_RARITY: dict[str, list[str]] = {}
for _cs2_key in _CS2_CASE_KEYS:
    _CS2_BY_RARITY.setdefault(SHOP_TITLES[_cs2_key].rarity, []).append(_cs2_key)


def roll_cs2_case(owned_keys: set[str]) -> tuple[str, ShopTitle, bool]:
    """Roll the CS2 case. Returns (title_key, ShopTitle, is_duplicate)."""
    roll = random.random()
    cumulative = 0.0
    chosen_rarity = "mil_spec"
    for rarity, chance in CS2_CASE_CHANCES.items():
        cumulative += chance
        if roll <= cumulative:
            chosen_rarity = rarity
            break

    pool = _CS2_BY_RARITY.get(chosen_rarity, [])
    unowned = [k for k in pool if k not in owned_keys]

    if unowned:
        key = random.choice(unowned)
        return key, SHOP_TITLES[key], False
    else:
        key = random.choice(pool)
        return key, SHOP_TITLES[key], True


# ── Cog ──────────────────────────────────────────────────────


class ShopCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="shop", description="Title and case shop")
    async def shop(self, interaction: discord.Interaction) -> None:
        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)
        balance = await db.get_balance(discord_id)
        owned = {item["title_key"] for item in await db.get_inventory(discord_id)}

        drop_cases = await db.get_drop_cases(discord_id)

        embed = discord.Embed(title="Shop", color=discord.Color.teal())
        embed.set_footer(text=f"Balance: {balance:,} coins | Drop cases: {drop_cases}")

        # Show titles by rarity (best to worst), skip battlepass (shown in /battlepass)
        for rarity in reversed(RARITY_ORDER):
            if rarity == "battlepass":
                continue
            keys = _BY_RARITY.get(rarity, [])
            if not keys:
                continue
            lines: list[str] = []
            for key in keys:
                title = SHOP_TITLES[key]
                if key in owned:
                    lines.append(f"  ✅ {title.emoji} **{title.name}**")
                elif not title.buyable:
                    case_label = "CS2 CASE" if key in _CS2_CASE_KEYS else "case only"
                    lines.append(f"  {title.emoji} **{title.name}** — {case_label} only")
                else:
                    lines.append(f"  {title.emoji} **{title.name}** — {title.price:,}")
            chance_val = CASE_CHANCES.get(rarity, 0) * 100
            chance_str = f"{chance_val:.2f}%" if chance_val < 1 else f"{int(chance_val)}%"
            display = RARITY_DISPLAY[rarity]
            embed.add_field(
                name=f"{display} ({chance_str})",
                value="\n".join(lines),
                inline=False,
            )

        # Case info
        embed.add_field(
            name="🎰 Case — {0:,} coins".format(CASE_PRICE),
            value=(
                f"Duplicate = **30%** of title price refunded\n"
                f"`/lootbox` — open a case"
            ),
            inline=True,
        )
        embed.add_field(
            name="📦 Drop Case — free",
            value=(
                f"Drops after a match ({int(DROP_CASE_CHANCE * 100)}% chance)\n"
                f"Better odds than a regular case\n"
                f"`/lootbox drop` — open"
                + (f"\n**You have: {drop_cases}**" if drop_cases > 0 else "")
            ),
            inline=True,
        )
        embed.add_field(
            name=f"🎮 CS2 CASE — {CS2_CASE_PRICE:,} coins",
            value=(
                "Exact CS2 odds:\n"
                "🔵 79.92% / 🟣 15.98% / 🩷 3.2% / 🔴 0.64% / 🌟 0.26%\n"
                "Duplicate = **300 coins**\n"
                "`/cs2case` — open"
            ),
            inline=True,
        )
        embed.add_field(
            name="Commands",
            value=(
                f"`/buy <name>` — buy a title directly\n"
                f"`/sell <name>` — sell for 30%"
            ),
            inline=False,
        )

        # Collection stats
        total = len(SHOP_TITLES)
        embed.add_field(
            name="Collection",
            value=f"Collected: **{len(owned)}/{total}**",
            inline=False,
        )

        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="buy", description="Buy a title from the shop")
    @app_commands.describe(name="Title name")
    async def buy(self, interaction: discord.Interaction, name: str) -> None:
        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Find title by name (case-insensitive)
        found_key: str | None = None
        found_title: ShopTitle | None = None
        for key, title in SHOP_TITLES.items():
            if title.name.lower() == name.lower():
                found_key = key
                found_title = title
                break

        if not found_key or not found_title:
            await interaction.response.send_message(
                f"Title **{name}** not found. Use `/shop` to see available titles.",
                ephemeral=True,
            )
            return

        if not found_title.buyable:
            await interaction.response.send_message(
                f"Title **{found_title.name}** cannot be purchased — case only!",
                ephemeral=True,
            )
            return

        # Check if already owned
        if await db.has_item(discord_id, found_key):
            await interaction.response.send_message(
                f"You already own the title **{found_title.name}**!",
                ephemeral=True,
            )
            return

        rarity_label = RARITY_DISPLAY.get(found_title.rarity, "")
        success = await db.buy_item(discord_id, found_key, found_title.price, "shop")
        if success:
            balance = await db.get_balance(discord_id)
            await interaction.response.send_message(
                f"{found_title.emoji} Purchased title **{found_title.name}** ({rarity_label})\n"
                f"Spent **{found_title.price:,}** coins. Balance: **{balance:,}**\n"
                f"Use `/title {found_title.name}` to equip it.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"Not enough coins! Need **{found_title.price:,}**.",
                ephemeral=True,
            )

    @app_commands.command(name="sell", description="Sell a title for 30% of its price")
    @app_commands.describe(name="Title name")
    async def sell(self, interaction: discord.Interaction, name: str) -> None:
        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Find title by name
        found_key: str | None = None
        found_title: ShopTitle | None = None
        for key, title in SHOP_TITLES.items():
            if title.name.lower() == name.lower():
                found_key = key
                found_title = title
                break

        if not found_key or not found_title:
            await interaction.response.send_message(
                f"Title **{name}** not found.", ephemeral=True,
            )
            return

        if not found_title.buyable:
            await interaction.response.send_message(
                f"Title **{found_title.name}** cannot be sold!", ephemeral=True,
            )
            return

        if not await db.has_item(discord_id, found_key):
            await interaction.response.send_message(
                f"You don't own the title **{found_title.name}**!", ephemeral=True,
            )
            return

        sell_price = int(found_title.price * 0.30)
        await db.remove_item(discord_id, found_key)
        await db.grant_reward(discord_id, sell_price, f"Sell title: {found_title.name}")

        # If this was the active title, clear it
        user_data = await db.get_user(discord_id)
        if user_data and user_data.get("title") == found_title.name:
            await db.set_title(discord_id, None)
            from cogs.achievements import _remove_title_display
            member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None
            if member:
                await _remove_title_display(member)

        balance = await db.get_balance(discord_id)
        rarity_label = RARITY_DISPLAY.get(found_title.rarity, "")
        await interaction.response.send_message(
            f"Sold {found_title.emoji} **{found_title.name}** ({rarity_label})\n"
            f"Received **{sell_price:,}** coins. Balance: **{balance:,}**",
            ephemeral=True,
        )

    # Titles eligible for regular case spin animation (exclude battlepass and CS2 case titles)
    _CASE_TITLES: list[ShopTitle] = [
        t for k, t in SHOP_TITLES.items()
        if t.rarity != "battlepass" and k not in _CS2_CASE_KEYS
    ]
    # Titles eligible for CS2 case spin animation
    _CS2_ANIM_TITLES: list[ShopTitle] = [SHOP_TITLES[k] for k in _CS2_CASE_KEYS]

    _lootbox_cooldowns: dict[str, float] = {}
    _LOOTBOX_COOLDOWN = 15  # seconds between case openings

    @app_commands.command(name="lootbox", description="Open a case (or multiple)")
    @app_commands.describe(
        type="Case type: regular (500 coins) or drop (free)",
        count="How many cases to open (1-10)",
    )
    async def lootbox(self, interaction: discord.Interaction, type: str = "обычный", count: int = 1) -> None:
        import time

        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Cooldown check
        now = time.time()
        last_used = self._lootbox_cooldowns.get(discord_id, 0)
        remaining = self._LOOTBOX_COOLDOWN - (now - last_used)
        if remaining > 0:
            await interaction.response.send_message(
                f"Wait **{int(remaining)}s** before opening another case!",
                ephemeral=True,
            )
            return

        count = max(1, min(count, 10))
        is_drop = type.lower().strip() in ("drop",)

        # Validate resources upfront
        if is_drop:
            drop_count = await db.get_drop_cases(discord_id)
            if drop_count < count:
                await interaction.response.send_message(
                    f"You only have **{drop_count}** drop cases, but need **{count}**.\n"
                    f"They drop after matches with a **{int(DROP_CASE_CHANCE * 100)}%** chance.",
                    ephemeral=True,
                )
                return
            case_name = "📦 Drop Case"
            chances = DROP_CASE_CHANCES
            cost_per = 0
        else:
            total_cost = CASE_PRICE * count
            balance = await db.get_balance(discord_id)
            if balance < total_cost:
                max_afford = balance // CASE_PRICE
                await interaction.response.send_message(
                    f"Not enough coins! Need **{total_cost:,}**, you have **{balance:,}**."
                    + (f"\nYou can open at most **{max_afford}** cases." if max_afford > 0 else ""),
                    ephemeral=True,
                )
                return
            case_name = "🎰 Case"
            chances = CASE_CHANCES
            cost_per = CASE_PRICE

        # Reserve drop cases upfront
        if is_drop:
            for _ in range(count):
                await db.use_drop_case(discord_id)

        self._lootbox_cooldowns[discord_id] = now

        # Open cases one by one with animation
        await interaction.response.send_message(
            embed=discord.Embed(
                title=f"{case_name} x{count}" if count > 1 else case_name,
                description="Opening...",
                color=discord.Color.dark_theme(),
            )
        )

        all_results: list[str] = []

        for case_num in range(count):
            owned = {item["title_key"] for item in await db.get_inventory(discord_id)}
            title_key, title, is_duplicate = roll_case(owned, chances)

            # ── Spin animation ──────────────────────────────
            spin_frames = 8
            delays = [0.4, 0.45, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2]
            reel: list[ShopTitle] = [random.choice(self._CASE_TITLES) for _ in range(spin_frames)]

            header = f"{case_name} ({case_num + 1}/{count})" if count > 1 else case_name

            for i in range(spin_frames):
                fake = reel[i]
                fake_rarity = RARITY_DISPLAY.get(fake.rarity, fake.rarity)
                fake_color = RARITY_COLOR.get(fake.rarity, discord.Color.greyple())
                prev_t = reel[i - 1] if i > 0 else random.choice(self._CASE_TITLES)
                next_t = reel[i + 1] if i + 1 < spin_frames else title

                lines = (
                    f"  {prev_t.emoji} ~~{prev_t.name}~~\n"
                    f"▸ {fake.emoji} **{fake.name}** ({fake_rarity})\n"
                    f"  {next_t.emoji} ~~{next_t.name}~~"
                )
                progress = "▓" * (i + 1) + "░" * (spin_frames - i - 1)

                prev_results = "\n".join(all_results) + "\n\n" if all_results else ""
                embed = discord.Embed(
                    title=header,
                    description=f"{prev_results}Spinning...\n\n{lines}\n\n`{progress}`",
                    color=fake_color,
                )
                await asyncio.sleep(delays[i])
                await interaction.edit_original_response(embed=embed)

            # ── Reveal + process ──────────────────────────────
            await asyncio.sleep(1.5)

            color = RARITY_COLOR.get(title.rarity, discord.Color.greyple())
            rarity_label = RARITY_DISPLAY.get(title.rarity, title.rarity)

            if is_duplicate:
                refund = int(title.price * 0.30)
                if cost_per > 0:
                    await db.grant_reward(discord_id, -cost_per, "Case opening")
                await db.grant_reward(discord_id, refund, f"Duplicate refund: {title.name}")
                all_results.append(
                    f"▸ {title.emoji} **{title.name}** ({rarity_label}) — "
                    f"duplicate, +{refund:,} coins"
                )
            else:
                if cost_per > 0:
                    success = await db.buy_item(discord_id, title_key, cost_per, "case")
                    if not success:
                        all_results.append(f"▸ ❌ Not enough coins")
                        break
                else:
                    await db.buy_item(discord_id, title_key, 0, "drop")

                if title_key == "stattrack":
                    await db.reset_stattrack(discord_id)

                extra = " ⚡" if title_key == "stattrack" else ""
                all_results.append(
                    f"▸ {title.emoji} **{title.name}** ({rarity_label}) — "
                    f"NEW!{extra}"
                )

        # ── Final summary ────────────────────────────────────
        new_balance = await db.get_balance(discord_id)
        total_spent = cost_per * count if not is_drop else 0
        cost_line = f"Spent: **{total_spent:,}**" if total_spent > 0 else "Free cases"

        embed = discord.Embed(
            title=f"{case_name} — Results" if count > 1 else case_name,
            description=(
                "\n".join(all_results) + "\n\n"
                f"{cost_line} | Balance: **{new_balance:,}**"
            ),
            color=color,
        )
        await interaction.edit_original_response(embed=embed)

    _cs2case_cooldowns: dict[str, float] = {}

    @app_commands.command(name="cs2case", description="🎮 Open a CS2 CASE with exact CS2 odds (1000 coins)")
    @app_commands.describe(count="How many cases to open (1-10)")
    async def cs2case(self, interaction: discord.Interaction, count: int = 1) -> None:
        import time

        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Cooldown check
        now = time.time()
        last_used = self._cs2case_cooldowns.get(discord_id, 0)
        remaining = 15 - (now - last_used)
        if remaining > 0:
            await interaction.response.send_message(
                f"Wait **{int(remaining)}s** before opening another case!",
                ephemeral=True,
            )
            return

        count = max(1, min(count, 10))
        total_cost = CS2_CASE_PRICE * count
        balance = await db.get_balance(discord_id)
        if balance < total_cost:
            max_afford = balance // CS2_CASE_PRICE
            await interaction.response.send_message(
                f"Not enough coins! Need **{total_cost:,}**, you have **{balance:,}**."
                + (f"\nYou can open at most **{max_afford}** cases." if max_afford > 0 else ""),
                ephemeral=True,
            )
            return

        self._cs2case_cooldowns[discord_id] = now

        await interaction.response.send_message(
            embed=discord.Embed(
                title=f"🎮 CS2 CASE x{count}" if count > 1 else "🎮 CS2 CASE",
                description="Opening...",
                color=discord.Color.dark_theme(),
            )
        )

        all_results: list[str] = []
        color = discord.Color.blue()

        for case_num in range(count):
            owned = {item["title_key"] for item in await db.get_inventory(discord_id)}
            title_key, title, is_duplicate = roll_cs2_case(owned)

            # ── Spin animation ──────────────────────────────
            spin_frames = 8
            delays = [0.4, 0.45, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2]
            reel: list[ShopTitle] = [random.choice(self._CS2_ANIM_TITLES) for _ in range(spin_frames)]

            header = f"🎮 CS2 CASE ({case_num + 1}/{count})" if count > 1 else "🎮 CS2 CASE"

            for i in range(spin_frames):
                fake = reel[i]
                fake_rarity = RARITY_DISPLAY.get(fake.rarity, fake.rarity)
                fake_color = RARITY_COLOR.get(fake.rarity, discord.Color.greyple())
                prev_t = reel[i - 1] if i > 0 else random.choice(self._CS2_ANIM_TITLES)
                next_t = reel[i + 1] if i + 1 < spin_frames else title

                lines = (
                    f"  {prev_t.emoji} ~~{prev_t.name}~~\n"
                    f"▸ {fake.emoji} **{fake.name}** ({fake_rarity})\n"
                    f"  {next_t.emoji} ~~{next_t.name}~~"
                )
                progress = "▓" * (i + 1) + "░" * (spin_frames - i - 1)
                prev_results = "\n".join(all_results) + "\n\n" if all_results else ""
                embed = discord.Embed(
                    title=header,
                    description=f"{prev_results}Spinning...\n\n{lines}\n\n`{progress}`",
                    color=fake_color,
                )
                await asyncio.sleep(delays[i])
                await interaction.edit_original_response(embed=embed)

            # ── Reveal + process ──────────────────────────────
            await asyncio.sleep(1.5)

            color = RARITY_COLOR.get(title.rarity, discord.Color.greyple())
            rarity_label = RARITY_DISPLAY.get(title.rarity, title.rarity)

            if is_duplicate:
                refund = int(CS2_CASE_PRICE * 0.30)
                await db.grant_reward(discord_id, -CS2_CASE_PRICE, "CS2 Case opening")
                await db.grant_reward(discord_id, refund, f"CS2 Case duplicate: {title.name}")
                all_results.append(
                    f"▸ {title.emoji} **{title.name}** ({rarity_label}) — "
                    f"duplicate, +{refund:,} coins"
                )
            else:
                success = await db.buy_item(discord_id, title_key, CS2_CASE_PRICE, "cs2case")
                if not success:
                    all_results.append("▸ ❌ Not enough coins")
                    break
                all_results.append(
                    f"▸ {title.emoji} **{title.name}** ({rarity_label}) — NEW!"
                )

        # ── Final summary ────────────────────────────────────
        new_balance = await db.get_balance(discord_id)
        embed = discord.Embed(
            title="🎮 CS2 CASE — Results" if count > 1 else "🎮 CS2 CASE",
            description=(
                "\n".join(all_results) + "\n\n"
                f"Spent: **{total_cost:,}** | Balance: **{new_balance:,}**"
            ),
            color=color,
        )
        await interaction.edit_original_response(embed=embed)

    _drop_cooldowns: dict[str, float] = {}
    _DROP_COOLDOWN = 86400  # 24 hours

    @app_commands.command(name="drop", description="💸 GIMME THE DROP — give coins to a random member")
    async def drop(self, interaction: discord.Interaction) -> None:
        import time

        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Check ownership
        if not await db.has_item(discord_id, "cs2_vai_za_drop"):
            await interaction.response.send_message(
                "This command is only available to owners of the **GIMME THE DROP** 💸 title!\n"
                "Get it from `/cs2case`.",
                ephemeral=True,
            )
            return

        # Cooldown check (24 hours)
        now = time.time()
        last_used = self._drop_cooldowns.get(discord_id, 0)
        remaining = self._DROP_COOLDOWN - (now - last_used)
        if remaining > 0:
            hours = int(remaining // 3600)
            mins = int((remaining % 3600) // 60)
            await interaction.response.send_message(
                f"On cooldown! Wait **{hours}h {mins}m**.",
                ephemeral=True,
            )
            return

        balance = await db.get_balance(discord_id)
        if balance < 500:
            await interaction.response.send_message(
                "You need at least **500 coins** to drop!",
                ephemeral=True,
            )
            return

        if not interaction.guild:
            await interaction.response.send_message("This command only works in a server!", ephemeral=True)
            return

        # Pick random guild member (not self, not bots)
        eligible = [
            m for m in interaction.guild.members
            if not m.bot and m.id != interaction.user.id
        ]
        if not eligible:
            await interaction.response.send_message("No eligible members to drop to!", ephemeral=True)
            return

        target = random.choice(eligible)
        target_id = str(target.id)
        await db.ensure_user_exists(target_id)

        # Random amount (capped at balance)
        amount = random.randint(500, min(1000, balance))

        await db.grant_reward(discord_id, -amount, "ВАЙ ЗА ДРОП gift")
        await db.grant_reward(target_id, amount, "ВАЙ ЗА ДРОП receive")
        self._drop_cooldowns[discord_id] = now

        new_balance = await db.get_balance(discord_id)
        embed = discord.Embed(
            title="💸 GIMME THE DROP",
            description=(
                f"{interaction.user.mention} drops coins to a random member...\n\n"
                f"🎉 **{target.display_name}** receives **{amount:,} coins**!\n\n"
                f"{interaction.user.display_name}'s balance: **{new_balance:,}**\n"
                f"*Next drop available in 24 hours*"
            ),
            color=discord.Color.gold(),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="inventory", description="Title collection")
    @app_commands.describe(user="Whose inventory to view (default: your own)")
    async def inventory(self, interaction: discord.Interaction, user: discord.Member | None = None) -> None:
        target = user or interaction.user
        discord_id = str(target.id)
        await db.ensure_user_exists(discord_id)

        items = await db.get_inventory(discord_id)
        owned_keys = {item["title_key"] for item in items}

        # Achievement titles
        unlocked_achievements = await db.get_unlocked_achievements(discord_id)
        from cogs.achievements import ACHIEVEMENTS
        ach_titles: list[str] = []
        for key in unlocked_achievements:
            if key in ACHIEVEMENTS:
                ach_titles.append(f"🏆 **{ACHIEVEMENTS[key].title}** (achievement)")

        title_text = f"Title Collection — {target.display_name}" if user else "Title Collection"
        embed = discord.Embed(title=title_text, color=discord.Color.teal())

        # Group by rarity (best to worst)
        for rarity in reversed(RARITY_ORDER):
            rarity_keys = _BY_RARITY.get(rarity, [])
            lines: list[str] = []
            for key in rarity_keys:
                t = SHOP_TITLES[key]
                if key in owned_keys:
                    if key == "stattrack":
                        st_kills = await db.get_stattrack_kills(discord_id)
                        lines.append(f"✅ {t.emoji} **STATTRACK ({st_kills:,})**")
                    else:
                        lines.append(f"✅ {t.emoji} **{t.name}**")
                else:
                    lines.append(f"⬜ {t.emoji} ~~{t.name}~~")
            if lines:
                display = RARITY_DISPLAY.get(rarity, rarity)
                embed.add_field(name=display, value="\n".join(lines), inline=False)

        if ach_titles:
            embed.add_field(
                name="Achievement Titles",
                value="\n".join(ach_titles),
                inline=False,
            )

        total_shop = len([k for k, t in SHOP_TITLES.items() if t.rarity != "battlepass"])
        owned_shop = len(owned_keys & set(SHOP_TITLES.keys()))
        embed.set_footer(text=f"Shop: {owned_shop}/{total_shop} | Achievements: {len(ach_titles)}")

        await interaction.response.send_message(embed=embed, ephemeral=True)


    _shot_cooldowns: dict[str, float] = {}

    @app_commands.command(name="shot", description="🐉 Dragon Lore shot — put a player in timeout for 1 minute")
    @app_commands.describe(user="Who to shoot")
    async def shot(self, interaction: discord.Interaction, user: discord.Member) -> None:
        import time

        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)

        # Check if user has DRAGON LORE title equipped
        user_data = await db.get_user(discord_id)
        if not user_data or user_data.get("title") != "DRAGON LORE":
            await interaction.response.send_message(
                "Only the owner of the active **DRAGON LORE** 🐉 title can use this command!",
                ephemeral=True,
            )
            return

        # Cooldown check (10 minutes)
        now = time.time()
        last_used = self._shot_cooldowns.get(discord_id, 0)
        remaining = 600 - (now - last_used)
        if remaining > 0:
            mins = int(remaining // 60)
            secs = int(remaining % 60)
            await interaction.response.send_message(
                f"On cooldown! Wait **{mins}m {secs}s**.",
                ephemeral=True,
            )
            return

        # Can't shoot yourself or bots
        if user.id == interaction.user.id:
            await interaction.response.send_message("You can't shoot yourself!", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("You can't shoot a bot!", ephemeral=True)
            return

        # Timeout the target for 1 minute
        try:
            until = discord.utils.utcnow() + datetime.timedelta(minutes=1)
            await user.timeout(until, reason=f"Dragon Lore shot by {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(
                "Could not timeout the user — the bot cannot mute this member.",
                ephemeral=True,
            )
            return

        self._shot_cooldowns[discord_id] = now

        embed = discord.Embed(
            title="🐉 DRAGON LORE",
            description=(
                f"{interaction.user.mention} shot {user.mention}!\n\n"
                f"**{user.display_name}** has been put in timeout for 1 minute."
            ),
            color=discord.Color.from_rgb(255, 125, 0),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="casebattle", description="Challenge a player to a case battle! Whoever rolls rarer wins both titles")
    @app_commands.describe(user="Who to challenge")
    async def casebattle(self, interaction: discord.Interaction, user: discord.Member) -> None:
        if user.id == interaction.user.id:
            await interaction.response.send_message("You can't challenge yourself!", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("You can't challenge a bot!", ephemeral=True)
            return

        discord_id = str(interaction.user.id)
        await db.ensure_user_exists(discord_id)
        balance = await db.get_balance(discord_id)
        if balance < CASE_PRICE:
            await interaction.response.send_message(
                f"Недостаточно монет! Нужно **{CASE_PRICE:,}**.", ephemeral=True
            )
            return

        view = CaseBattleView(interaction.user, user, self)
        embed = discord.Embed(
            title="⚔️ Case Battle — Challenge!",
            description=(
                f"{interaction.user.mention} challenges {user.mention} to a case battle!\n\n"
                f"Each player puts in **{CASE_PRICE:,}** coins.\n"
                f"Both spin a case — whoever rolls the rarer title wins **both titles**!\n\n"
                f"{user.mention}, do you accept?"
            ),
            color=discord.Color.orange(),
        )
        await interaction.response.send_message(embed=embed, view=view)


# ── Case Battle View ──────────────────────────────────────────

# Rarity rank for comparison (higher = better)
_RARITY_RANK: dict[str, int] = {r: i for i, r in enumerate(RARITY_ORDER)}


class CaseBattleView(discord.ui.View):
    def __init__(
        self,
        challenger: discord.Member,
        opponent: discord.Member,
        cog: ShopCog,
    ) -> None:
        super().__init__(timeout=60)
        self.challenger = challenger
        self.opponent = opponent
        self.cog = cog
        self.accepted = False

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.green, emoji="⚔️")
    async def accept(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("This challenge is not for you!", ephemeral=True)
            return

        self.accepted = True
        self.stop()

        # Respond immediately to avoid interaction timeout
        embed = discord.Embed(
            title="⚔️ Case Battle",
            description=(
                f"{self.challenger.mention} vs {self.opponent.mention}\n\n"
                f"Preparing..."
            ),
            color=discord.Color.dark_theme(),
        )
        await interaction.response.edit_message(embed=embed, view=None)

        # Check both players can afford
        ch_id = str(self.challenger.id)
        op_id = str(self.opponent.id)
        await db.ensure_user_exists(ch_id)
        await db.ensure_user_exists(op_id)

        ch_bal = await db.get_balance(ch_id)
        op_bal = await db.get_balance(op_id)

        if ch_bal < CASE_PRICE:
            await interaction.edit_original_response(
                embed=discord.Embed(
                    title="⚔️ Case Battle — Cancelled",
                    description=f"{self.challenger.mention} doesn't have enough coins!",
                    color=discord.Color.red(),
                ),
            )
            return
        if op_bal < CASE_PRICE:
            await interaction.edit_original_response(
                embed=discord.Embed(
                    title="⚔️ Case Battle — Cancelled",
                    description=f"{self.opponent.mention} doesn't have enough coins!",
                    color=discord.Color.red(),
                ),
            )
            return

        # Charge both
        await db.grant_reward(ch_id, -CASE_PRICE, "Case battle entry")
        await db.grant_reward(op_id, -CASE_PRICE, "Case battle entry")

        # Roll for both
        ch_owned = {item["title_key"] for item in await db.get_inventory(ch_id)}
        op_owned = {item["title_key"] for item in await db.get_inventory(op_id)}

        ch_key, ch_title, ch_dup = roll_case(ch_owned)
        op_key, op_title, op_dup = roll_case(op_owned)

        # ── Animation ──────────────────────────────────────
        case_titles = self.cog._CASE_TITLES
        spin_frames = 8
        delays = [0.4, 0.45, 0.5, 0.6, 0.7, 0.85, 1.0, 1.2]
        ch_reel = [random.choice(case_titles) for _ in range(spin_frames)]
        op_reel = [random.choice(case_titles) for _ in range(spin_frames)]

        for i in range(spin_frames):
            ch_fake = ch_reel[i]
            op_fake = op_reel[i]
            ch_color = RARITY_DISPLAY.get(ch_fake.rarity, "")
            op_color = RARITY_DISPLAY.get(op_fake.rarity, "")

            progress = "▓" * (i + 1) + "░" * (spin_frames - i - 1)
            embed = discord.Embed(
                title="⚔️ Case Battle",
                description=(
                    f"{self.challenger.mention} vs {self.opponent.mention}\n\n"
                    f"**{self.challenger.display_name}:**\n"
                    f"▸ {ch_fake.emoji} **{ch_fake.name}** ({ch_color})\n\n"
                    f"**{self.opponent.display_name}:**\n"
                    f"▸ {op_fake.emoji} **{op_fake.name}** ({op_color})\n\n"
                    f"`{progress}`"
                ),
                color=discord.Color.dark_theme(),
            )
            await asyncio.sleep(delays[i])
            await interaction.edit_original_response(embed=embed)

        # ── Determine winner ──────────────────────────────
        await asyncio.sleep(1.5)

        ch_rank = _RARITY_RANK.get(ch_title.rarity, 0)
        op_rank = _RARITY_RANK.get(op_title.rarity, 0)

        if ch_rank != op_rank:
            winner_is_challenger = ch_rank > op_rank
        else:
            winner_is_challenger = ch_title.price >= op_title.price

        if winner_is_challenger:
            winner, loser = self.challenger, self.opponent
            w_id, l_id = ch_id, op_id
            w_key, w_title, w_dup = ch_key, ch_title, ch_dup
            l_key, l_title, l_dup = op_key, op_title, op_dup
        else:
            winner, loser = self.opponent, self.challenger
            w_id, l_id = op_id, ch_id
            w_key, w_title, w_dup = op_key, op_title, op_dup
            l_key, l_title, l_dup = ch_key, ch_title, ch_dup

        # Winner gets both titles
        result_lines: list[str] = []
        for t_key, t_title, t_dup, owner_id in [
            (ch_key, ch_title, ch_dup, w_id),
            (op_key, op_title, op_dup, w_id),
        ]:
            if await db.has_item(owner_id, t_key):
                # Duplicate — refund 30%
                refund = int(t_title.price * 0.30)
                await db.grant_reward(w_id, refund, f"Case battle dup: {t_title.name}")
                result_lines.append(f"  {t_title.emoji} **{t_title.name}** — duplicate (+{refund:,})")
            else:
                await db.buy_item(w_id, t_key, 0, "casebattle")
                result_lines.append(f"  {t_title.emoji} **{t_title.name}** — NEW!")

        ch_rarity_label = RARITY_DISPLAY.get(ch_title.rarity, "")
        op_rarity_label = RARITY_DISPLAY.get(op_title.rarity, "")
        ch_color = RARITY_COLOR.get(ch_title.rarity, discord.Color.greyple())
        op_color = RARITY_COLOR.get(op_title.rarity, discord.Color.greyple())
        win_color = RARITY_COLOR.get(w_title.rarity, discord.Color.green())

        embed = discord.Embed(
            title="⚔️ Case Battle — Result",
            description=(
                f"**{self.challenger.display_name}:**\n"
                f"▸ {ch_title.emoji} **{ch_title.name}** ({ch_rarity_label})\n\n"
                f"**{self.opponent.display_name}:**\n"
                f"▸ {op_title.emoji} **{op_title.name}** ({op_rarity_label})\n\n"
                f"🏆 **Winner: {winner.mention}!**\n"
                + "\n".join(result_lines)
            ),
            color=win_color,
        )
        await interaction.edit_original_response(embed=embed)

    @discord.ui.button(label="Decline", style=discord.ButtonStyle.red, emoji="✖️")
    async def decline(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if interaction.user.id != self.opponent.id:
            await interaction.response.send_message("This challenge is not for you!", ephemeral=True)
            return

        self.stop()
        await interaction.response.edit_message(
            content=f"{self.opponent.mention} declined the challenge.",
            embed=None,
            view=None,
        )

    async def on_timeout(self) -> None:
        pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ShopCog(bot))
