import discord
from discord import app_commands
from discord.ext import commands

import db


class EconomyCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="balance", description="Check your virtual currency balance")
    async def balance(self, interaction: discord.Interaction) -> None:
        await db.ensure_user_exists(str(interaction.user.id))
        bal = await db.get_balance(str(interaction.user.id))
        embed = discord.Embed(
            title="Your Balance",
            description=f"**{bal:,}** coins",
            color=discord.Color.gold(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="menu", description="List of all bot commands")
    async def menu(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="Command Menu",
            color=discord.Color.blurple(),
        )
        embed.add_field(
            name="FACEIT",
            value=(
                "**/linkfaceit** `<nickname>` — Link your FACEIT account\n"
                "**/unlinkfaceit** — Unlink your FACEIT account\n"
                "**/profile** — View your profile"
            ),
            inline=False,
        )
        embed.add_field(
            name="Economy",
            value=(
                "**/balance** — Check your coin balance\n"
                "**/transfer** `<player>` `<amount>` — Transfer coins\n"
                "**/leaderboard** — Top-10 by balance"
            ),
            inline=False,
        )
        embed.add_field(
            name="Betting",
            value=(
                "Categories: Kills, Team Win, Total, Overtime, Even/Odd\n"
                "**/testbet** `<match_id>` — Manually open betting for a match ID\n"
                "**/demo** — Demo match with fake players"
            ),
            inline=False,
        )
        embed.add_field(
            name="Rewards",
            value=(
                "**/rewards** — Daily challenges and progress\n"
                "**/achievements** — Global achievements\n"
                "**/title** `<name>` — Set a title\n"
                "**/activate** — View active multipliers"
            ),
            inline=False,
        )
        embed.add_field(
            name="Shop",
            value=(
                "**/shop** — Title and case shop\n"
                "**/buy** `<name>` — Buy a title directly\n"
                "**/sell** `<name>` — Sell a title for 30%\n"
                "**/lootbox** — Open a case (500 coins)\n"
                "**/casebattle** `<player>` — 1v1 case battle\n"
                "**/inventory** — Title collection"
            ),
            inline=False,
        )
        embed.add_field(
            name="Battle Pass",
            value=(
                "**/battlepass** — Season progress and rewards\n"
                "**/bpclaim** `<level>` — Claim a reward\n"
                "**/bpleaderboard** — Battle Pass leaderboard"
            ),
            inline=False,
        )
        embed.set_footer(text="Match bets appear automatically in the channel")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="addcoins", description="[Admin] Add coins to a user")
    @app_commands.describe(user="User", amount="Number of coins (negative to remove)")
    @app_commands.checks.has_permissions(administrator=True)
    async def addcoins(self, interaction: discord.Interaction, user: discord.Member, amount: int) -> None:
        discord_id = str(user.id)
        await db.ensure_user_exists(discord_id)
        await db.grant_reward(discord_id, amount, f"Admin: {interaction.user}")
        new_balance = await db.get_balance(discord_id)
        sign = "+" if amount >= 0 else ""
        await interaction.response.send_message(
            f"**{sign}{amount:,}** coins → {user.mention}\n"
            f"New balance: **{new_balance:,}**",
            ephemeral=True,
        )

    @app_commands.command(name="removetitle", description="[Admin] Remove a title from a user")
    @app_commands.describe(user="User", title="Title name (or 'all' to remove all)")
    @app_commands.checks.has_permissions(administrator=True)
    async def removetitle(self, interaction: discord.Interaction, user: discord.Member, title: str) -> None:
        from cogs.shop import SHOP_TITLES
        from cogs.achievements import _remove_title_display

        discord_id = str(user.id)
        await db.ensure_user_exists(discord_id)

        if title.lower() == "all":
            # Remove all inventory titles
            inventory = await db.get_inventory(discord_id)
            count = 0
            for item in inventory:
                await db.remove_item(discord_id, item["title_key"])
                count += 1
            # Clear active title and display
            await db.set_title(discord_id, None)
            member = interaction.guild.get_member(user.id) if interaction.guild else None
            if member:
                await _remove_title_display(member)
            await interaction.response.send_message(
                f"Removed **{count}** title(s) from {user.mention}. Active title cleared.",
                ephemeral=True,
            )
            return

        # Find title key by name
        found_key: str | None = None
        for key, t in SHOP_TITLES.items():
            if t.name.lower() == title.lower():
                found_key = key
                break

        if not found_key:
            await interaction.response.send_message(
                f"Title **{title}** not found in the system.", ephemeral=True
            )
            return

        removed = await db.remove_item(discord_id, found_key)
        if removed:
            # If this was the active title, clear it
            current_title = (await db.get_user(discord_id)).get("title")
            if current_title and current_title.lower() == title.lower():
                await db.set_title(discord_id, None)
                member = interaction.guild.get_member(user.id) if interaction.guild else None
                if member:
                    await _remove_title_display(member)
            await interaction.response.send_message(
                f"Title **{title}** removed from {user.mention}.", ephemeral=True
            )
        else:
            await interaction.response.send_message(
                f"{user.mention} doesn't have the title **{title}**.", ephemeral=True
            )

    @addcoins.error
    async def addcoins_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message("Only administrators can use this command.", ephemeral=True)

    @removetitle.error
    async def removetitle_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message("Only administrators can use this command.", ephemeral=True)

    @app_commands.command(name="transfer", description="Transfer coins to another player")
    @app_commands.describe(user="Who to transfer to", amount="Amount of coins")
    async def transfer(self, interaction: discord.Interaction, user: discord.Member, amount: int) -> None:
        if user.id == interaction.user.id:
            await interaction.response.send_message("You can't transfer coins to yourself!", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("You can't transfer coins to a bot!", ephemeral=True)
            return
        if amount <= 0:
            await interaction.response.send_message("Amount must be greater than 0!", ephemeral=True)
            return

        sender_id = str(interaction.user.id)
        receiver_id = str(user.id)
        await db.ensure_user_exists(sender_id)
        await db.ensure_user_exists(receiver_id)

        balance = await db.get_balance(sender_id)
        if balance < amount:
            await interaction.response.send_message(
                f"Not enough coins! You have **{balance:,}**, need **{amount:,}**.",
                ephemeral=True,
            )
            return

        await db.grant_reward(sender_id, -amount, f"Transfer to {user}")
        await db.grant_reward(receiver_id, amount, f"Transfer from {interaction.user}")

        new_sender_bal = await db.get_balance(sender_id)
        embed = discord.Embed(
            title="Transfer Complete",
            description=(
                f"{interaction.user.mention} → {user.mention}\n"
                f"Amount: **{amount:,}** coins\n"
                f"Your remaining balance: **{new_sender_bal:,}**"
            ),
            color=discord.Color.green(),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="leaderboard", description="Top 10 balances")
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        top_users = await db.get_top_balances(limit=10)
        lines: list[str] = []
        for i, row in enumerate(top_users, 1):
            user_mention = f"<@{row['discord_id']}>"
            lines.append(f"**{i}.** {user_mention} — {row['balance']:,} coins")
        embed = discord.Embed(
            title="Leaderboard — Top 10",
            description="\n".join(lines) if lines else "No users yet.",
            color=discord.Color.blue(),
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(EconomyCog(bot))
