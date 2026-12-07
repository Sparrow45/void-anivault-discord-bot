# VOID + ANIVault Discord Bot

A single Discord bot designed to serve multiple servers with independent moderation settings.

## Features
- `/setup` — server Administrator configures that server's Moderator role and log channel
- `/settings` — show the current server's configuration
- `/warn`, `/kick`, `/ban`, `/timeout` — moderation actions; every action requires a reason
- Moderation logs are sent to the configured channel for that server
- Bot token is read only from the `DISCORD_BOT_TOKEN` environment variable

## Railway setup
1. Deploy this repository as a **worker/service**.
2. Add the variable `DISCORD_BOT_TOKEN` in Railway Variables. Never commit the token.
3. Add a Railway Volume mounted at `/data` so per-server settings persist across restarts.
4. Invite the bot to each Discord server with `bot` and `applications.commands` scopes and the permissions it needs: View Channels, Send Messages, Embed Links, Kick Members, Ban Members, Moderate Members, and Read Message History.
5. In each server, run `/setup` as a server Administrator, selecting that server's Moderator role and moderation log channel.

## Notes
- Settings are stored separately by Discord server ID.
- The bot must have a role higher than members it moderates.
- `/warn` currently posts a warning and logs it; it does not maintain a warning-count database or DM the member.
- Keep the repository private and never commit bot tokens or `.env` files.
