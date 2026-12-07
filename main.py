import os
import logging
from datetime import timedelta
import discord
from discord import app_commands
from discord.ext import commands

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("void-anivault-bot")

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
if not TOKEN:
    raise RuntimeError("Missing DISCORD_BOT_TOKEN environment variable")

intents = discord.Intents.default()
intents.guilds = True
intents.members = True

class ModerationBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)
        # Per-server settings are stored in Discord itself as role/channel IDs
        # via /setup; no shared settings are assumed between guilds.

    async def setup_hook(self):
        await self.tree.sync()
        log.info("Slash commands synced")

bot = ModerationBot()

async def get_settings(guild: discord.Guild):
    # Lightweight per-guild configuration persisted in a local JSON file.
    # Railway deployments should attach a persistent volume at /data.
    import json
    from pathlib import Path
    path = Path("/data/guild_settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except (json.JSONDecodeError, OSError):
        data = {}
    return data

async def save_settings(guild_id: int, **updates):
    import json
    from pathlib import Path
    path = Path("/data/guild_settings.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except (json.JSONDecodeError, OSError):
        data = {}
    entry = data.setdefault(str(guild_id), {})
    entry.update({k: int(v) if v is not None else None for k, v in updates.items()})
    path.write_text(json.dumps(data, indent=2))

async def guild_settings(guild: discord.Guild):
    data = await get_settings(guild)
    return data.get(str(guild.id), {})

async def is_moderator(interaction: discord.Interaction) -> bool:
    if not interaction.guild or not interaction.user:
        return False
    settings = await guild_settings(interaction.guild)
    role_id = settings.get("moderator_role_id")
    if not role_id:
        return interaction.user.guild_permissions.administrator
    member = interaction.user
    return isinstance(member, discord.Member) and (
        member.guild_permissions.administrator
        or any(role.id == int(role_id) for role in member.roles)
    )

async def require_moderator(interaction: discord.Interaction) -> bool:
    if not await is_moderator(interaction):
        await interaction.response.send_message(
            "You need the configured Moderator role (or Administrator permission) to use this command.",
            ephemeral=True,
        )
        return False
    return True

async def send_log(guild: discord.Guild, title: str, description: str, color: discord.Color):
    settings = await guild_settings(guild)
    channel_id = settings.get("log_channel_id")
    if not channel_id:
        return
    channel = guild.get_channel(int(channel_id))
    if not isinstance(channel, discord.TextChannel):
        return
    embed = discord.Embed(title=title, description=description, color=color, timestamp=discord.utils.utcnow())
    embed.set_footer(text=f"{guild.name} • Moderation")
    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        log.exception("Unable to send moderation log")

@bot.event
async def on_ready():
    log.info("Logged in as %s (%s)", bot.user, bot.user.id if bot.user else "unknown")

@bot.tree.command(name="setup", description="Configure this server's Moderator role and moderation log channel")
@app_commands.describe(moderator_role="Role allowed to use moderation commands", log_channel="Channel for moderation logs")
async def setup(interaction: discord.Interaction, moderator_role: discord.Role, log_channel: discord.TextChannel):
    if not interaction.guild or not isinstance(interaction.user, discord.Member) or not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("Only a server Administrator can configure the bot.", ephemeral=True)
        return
    await save_settings(interaction.guild.id, moderator_role_id=moderator_role.id, log_channel_id=log_channel.id)
    await interaction.response.send_message(
        f"Configured **{interaction.guild.name}**.\nModerator role: {moderator_role.mention}\nLog channel: {log_channel.mention}",
        ephemeral=True,
    )

@bot.tree.command(name="settings", description="Show this server's bot configuration")
async def settings_command(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use this command in a server.", ephemeral=True)
        return
    settings = await guild_settings(interaction.guild)
    role = interaction.guild.get_role(int(settings["moderator_role_id"])) if settings.get("moderator_role_id") else None
    channel = interaction.guild.get_channel(int(settings["log_channel_id"])) if settings.get("log_channel_id") else None
    await interaction.response.send_message(
        f"**Server:** {interaction.guild.name}\n"
        f"**Moderator role:** {role.mention if role else 'Not configured'}\n"
        f"**Log channel:** {channel.mention if channel else 'Not configured'}",
        ephemeral=True,
    )

@bot.tree.command(name="warn", description="Warn a member (reason required)")
@app_commands.describe(member="Member to warn", reason="Why this member is being warned")
async def warn(interaction: discord.Interaction, member: discord.Member, reason: str):
    if not await require_moderator(interaction):
        return
    if member.id == interaction.user.id:
        await interaction.response.send_message("You cannot warn yourself.", ephemeral=True)
        return
    embed = discord.Embed(title="⚠️ Member Warning", description=f"{member.mention} has been warned.", color=discord.Color.orange())
    embed.add_field(name="Reason", value=reason[:1024], inline=False)
    embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
    await interaction.response.send_message(embed=embed, ephemeral=True)
    await send_log(interaction.guild, "⚠️ Member Warned", f"**Member:** {member.mention} (`{member.id}`)\n**Moderator:** {interaction.user.mention}\n**Reason:** {reason}", discord.Color.orange())

@bot.tree.command(name="kick", description="Kick a member (reason required)")
@app_commands.describe(member="Member to kick", reason="Why this member is being kicked")
async def kick(interaction: discord.Interaction, member: discord.Member, reason: str):
    if not await require_moderator(interaction):
        return
    try:
        await member.kick(reason=f"{interaction.user}: {reason}")
        await interaction.response.send_message(f"**{member}** was kicked.\nReason: {reason}", ephemeral=True)
        await send_log(interaction.guild, "👢 Member Kicked", f"**Member:** {member} (`{member.id}`)\n**Moderator:** {interaction.user.mention}\n**Reason:** {reason}", discord.Color.orange())
    except discord.Forbidden:
        await interaction.response.send_message("I don't have permission to kick that member. Check my role position and permissions.", ephemeral=True)

@bot.tree.command(name="ban", description="Ban a member (reason required)")
@app_commands.describe(member="Member to ban", reason="Why this member is being banned")
async def ban(interaction: discord.Interaction, member: discord.Member, reason: str):
    if not await require_moderator(interaction):
        return
    try:
        await member.ban(reason=f"{interaction.user}: {reason}")
        embed = discord.Embed(title="🔨 Member Banned", description=f"**{member}** has been banned.", color=discord.Color.red())
        embed.add_field(name="Reason", value=reason[:1024], inline=False)
        embed.add_field(name="Moderator", value=interaction.user.mention, inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)
        await send_log(interaction.guild, "🔨 Member Banned", f"**Member:** {member} (`{member.id}`)\n**Moderator:** {interaction.user.mention}\n**Reason:** {reason}", discord.Color.red())
    except discord.Forbidden:
        await interaction.response.send_message("I don't have permission to ban that member. Check my role position and permissions.", ephemeral=True)

@bot.tree.command(name="timeout", description="Timeout a member (reason required)")
@app_commands.describe(member="Member to timeout", minutes="Timeout duration in minutes (1–40320)", reason="Why this member is being timed out")
async def timeout(interaction: discord.Interaction, member: discord.Member, minutes: app_commands.Range[int, 1, 40320], reason: str):
    if not await require_moderator(interaction):
        return
    try:
        await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes), reason=f"{interaction.user}: {reason}")
        await interaction.response.send_message(f"**{member}** was timed out for {minutes} minutes.\nReason: {reason}", ephemeral=True)
        await send_log(interaction.guild, "⏳ Member Timed Out", f"**Member:** {member.mention} (`{member.id}`)\n**Duration:** {minutes} minutes\n**Moderator:** {interaction.user.mention}\n**Reason:** {reason}", discord.Color.red())
    except discord.Forbidden:
        await interaction.response.send_message("I don't have permission to timeout that member. Check my role position and permissions.", ephemeral=True)

bot.run(TOKEN)
