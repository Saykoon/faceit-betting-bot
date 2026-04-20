# FACEIT Betting Bot

A Discord bot that automatically detects live FACEIT CS2 matches for linked players and opens interactive betting rounds in a designated channel. Features a full economy system with daily challenges, achievements, a title shop with case openings, and a season Battle Pass.

---

## Features

### Betting
- Automatically polls FACEIT for active matches of linked players
- Opens a betting embed with interactive buttons when a match is detected
- **Bet categories:** Kills (who gets the most), Team Win, Total rounds (over/under 22.5), Overtime (yes/no), Even/Odd round count
- Fixed odds per category; bets settle automatically when the match ends
- Ties and cancelled matches trigger automatic refunds

### Economy
- Virtual coin currency earned through match performance
- Transfer coins between players
- Leaderboard of top balances

### Daily Challenges
- 7 randomly selected challenges per day (same for all players, seeded by date)
- Examples: Top Fragger, 20+ kills, Win + K/D > 1.5, 10+ assists
- Coins awarded on match completion; daily streak tracking with streak bonuses

### Achievements
- 16 permanent global achievements (matches played, wins, kills, streaks, etc.)
- Unlock titles and coin bonuses; some grant temporary coin multipliers

### Title Shop & Cases
- **Direct purchase** titles in 5 rarity tiers: Mil-Spec → Restricted → Classified → Covert → Gold
- **Case opening** (`/lootbox`) with animated spin — 500 coins per case
- **Drop cases** — free cases that drop after matches (25% chance), with better odds
- **CS2 CASE** (`/cs2case`) — exact CS2 game odds, CS2-themed titles only
- **Case Battle** (`/casebattle`) — challenge another player; higher rarity wins both titles
- Legendary titles (STATTRACK, GRADIENT, DRAGON LORE) — case-only, special abilities
  - **STATTRACK** — tracks your kill count live in your nickname
  - **DRAGON LORE** — `/shot` command to timeout a player for 1 minute (10-min cooldown)
  - **GIMME THE DROP** — `/drop` command to gift coins to a random member (24h cooldown)
- Duplicate protection: duplicates refund 30–40% of the title's value

### Battle Pass
- 30-level seasonal pass; XP earned from matches and daily challenges
- Rewards: coins, drop cases, coin multipliers, and exclusive BP titles
- Auto-rotates seasons; `/bpleaderboard` shows top players by level

---

## Commands

| Command | Description |
|---|---|
| `/linkfaceit <nickname>` | Link your Discord to a FACEIT account |
| `/unlinkfaceit` | Unlink your FACEIT account |
| `/profile [user]` | View profile, balance, and stats |
| `/balance` | Check your coin balance |
| `/transfer <user> <amount>` | Send coins to another player |
| `/leaderboard` | Top-10 balances |
| `/rewards` | Today's daily challenges |
| `/achievements` | Global achievements and progress |
| `/title <name>` | Equip a title (`none` to remove) |
| `/activate` | View active coin multipliers |
| `/shop` | Browse titles and cases |
| `/buy <name>` | Purchase a title directly |
| `/sell <name>` | Sell a title for 30% of its price |
| `/lootbox [drop] [count]` | Open regular or drop cases |
| `/cs2case [count]` | Open CS2 CASE (1000 coins) |
| `/casebattle <user>` | 1v1 case battle |
| `/inventory [user]` | View title collection |
| `/shot <user>` | (DRAGON LORE) Timeout a player for 1 min |
| `/drop` | (GIMME THE DROP) Gift coins to a random member |
| `/battlepass [user]` | View Battle Pass progress |
| `/bpclaim <level>` | Claim a BP level reward |
| `/bpleaderboard` | Battle Pass top-10 |
| `/testbet <match_id>` | Manually open betting for a FACEIT match ID |
| `/demo` | Demo betting round with fake players |
| `/menu` | Full command list |
| `/addcoins <user> <amount>` | **[Admin]** Add/remove coins |
| `/removetitle <user> <title\|all>` | **[Admin]** Remove a title from a user |
| `/newseason` | **[Admin]** Force-start a new Battle Pass season |

---

## Setup

### Requirements
- Python 3.11+
- A Discord bot token ([Discord Developer Portal](https://discord.com/developers/applications))
- A FACEIT API key ([FACEIT Developers](https://developers.faceit.com))

### Installation

```bash
git clone https://github.com/Saykoon/faceit-betting-bot.git
cd your-repo

python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r requirements.txt
```

### Configuration

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|---|---|---|
| `DISCORD_TOKEN` | Yes | Discord bot token |
| `FACEIT_API_KEY` | Yes | FACEIT server-side API key |
| `BETTING_CHANNEL_ID` | Yes | Channel ID for betting embeds |
| `DATABASE_PATH` | No | SQLite path (default: `bot.db`) |
| `GAME_ID` | No | FACEIT game ID (default: `cs2`) |
| `POLL_INTERVAL` | No | Match poll interval in seconds (default: `30`) |
| `BET_WINDOW_SECONDS` | No | How long betting stays open (default: `300`) |
| `STARTING_BALANCE` | No | Starting coins for new users (default: `1000`) |

### Discord Bot Permissions

In the Discord Developer Portal, enable the following under **Privileged Gateway Intents**:
- **Server Members Intent**

The bot needs these server permissions:
- Manage Roles
- Manage Nicknames
- Send Messages
- Embed Links
- Moderate Members (for `/shot` timeout)

### Running

```bash
python bot.py
```

Slash commands sync globally on startup (can take up to 1 hour to propagate) and instantly to any guild the bot is in on ready.

---

## How Betting Works

1. The bot polls FACEIT every `POLL_INTERVAL` seconds for active matches involving linked players.
2. When a match is found, a betting embed is posted in `BETTING_CHANNEL_ID` with interactive buttons.
3. Players have `BET_WINDOW_SECONDS` to place bets by clicking a button and entering an amount in the modal.
4. When the match finishes, the bot fetches stats, settles all bets with fixed odds, posts results, and grants match rewards.

---

## Project Structure

```
├── bot.py              # Bot entry point
├── config.py           # Environment config
├── db.py               # Database layer (SQLite via aiosqlite)
├── cogs/
│   ├── linking.py      # FACEIT account linking & profile
│   ├── economy.py      # Balance, transfers, leaderboard
│   ├── betting.py      # Match polling and bet settlement
│   ├── rewards.py      # Daily challenges and match rewards
│   ├── achievements.py # Global achievements and title roles
│   ├── shop.py         # Title shop, cases, and special commands
│   └── battlepass.py   # Seasonal Battle Pass
├── views/
│   └── betting_views.py  # Discord UI views and buttons
├── faceit/
│   └── client.py       # FACEIT API client
├── .env.example        # Environment variable template
└── requirements.txt
```
