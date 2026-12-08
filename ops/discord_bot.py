"""Discord Gateway entry point for MCP-based service checks."""
import argparse
import asyncio
import fcntl
import logging
import os
from pathlib import Path
import stat

import discord
from discord import app_commands
from dotenv import dotenv_values

from ops.config import ROOT
from ops.discord_analysis import ACTIONS, CAUSES, CLASSIFICATIONS
from ops.discord_mcp import Playwright, TOOLS
from ops.discord_reports import recent
from ops.discord_service import Access, Operations, dispatch_alerts


def config(path: Path) -> dict:
    file = path.stat()
    if path.is_symlink() or not stat.S_ISREG(file.st_mode) or file.st_uid != os.getuid() or file.st_mode & 0o077:
        raise ValueError("Discord settings must be an owner-only file.")
    return dotenv_values(path, interpolate=False)


def summary(row) -> str:
    lines = [f'**{row["test_type"]} / {row["environment"]} · {row["status"]}**',
             f'실행 ID `{row["run_id"]}`',
             f'종료 UTC {row["ended_at"] or "진행 중"}',
             f'통과 {row["passed"]} · 실패 {row["failed"]} · 건너뜀 {row["skipped"]}',
             f'재검증 {"실행" if row["recheck"] else "해당 없음"}']
    if row["error"]:
        lines.append(row["error"])
    lines += [f'• {failure["name"]} — {failure["error"]}' for failure in row["failed_tests"][:3]]
    return "\n".join(lines)


def actor(interaction):
    return interaction.guild_id, interaction.channel_id, interaction.user.id


class Callback(discord.ui.Button):
    def __init__(self, label, handler, *, danger=False):
        super().__init__(label=label, style=discord.ButtonStyle.danger if danger else discord.ButtonStyle.secondary)
        self.handler = handler

    async def callback(self, interaction):
        await self.handler(interaction)


def view(*buttons, timeout=300):
    panel = discord.ui.View(timeout=timeout)
    for button in buttons:
        panel.add_item(button)
    return panel


class Bot(discord.Client):
    def __init__(self, operations, outbox, alerts, *, gateway_check=False):
        super().__init__(intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none())
        self.ops, self.outbox, self.alerts = operations, outbox, alerts
        self.gateway_check = gateway_check
        self.gateway_verified = False
        self.tree = app_commands.CommandTree(self)
        self.guild = discord.Object(id=operations.access.guild)
        self.alert_loop = None
        self.gateway_announced = False
        self.register()

    async def setup_hook(self):
        if await self.ops.mcp.request() != TOOLS:
            raise ValueError("Unexpected MCP tool inventory.")
        commands = await self.tree.sync(guild=self.guild)
        print(f"Discord guild commands synced ({len(commands)}); MCP inventory verified.", flush=True)

    async def on_ready(self):
        if not self.gateway_announced:
            print("Discord Gateway ready.", flush=True)
            self.gateway_announced = True
        if self.gateway_check:
            try:
                channel = await self.fetch_channel(self.ops.access.channel)
            except discord.DiscordException:
                channel = None
            if not isinstance(channel, discord.TextChannel) or channel.guild.id != self.ops.access.guild:
                print("Gateway connected but configured channel could not be verified.", flush=True)
            else:
                self.gateway_verified = True
                print("Discord Gateway connected and configured text channel verified.", flush=True)
            await self.close()
        elif self.alerts and self.alert_loop is None:
            self.alert_loop = asyncio.create_task(self.alerts_forever())

    async def close(self):
        if self.alert_loop:
            self.alert_loop.cancel()
            await asyncio.gather(self.alert_loop, return_exceptions=True)
        await super().close()

    async def alerts_forever(self):
        while not self.is_closed():
            try:
                await self.wait_until_ready()
                rows = await asyncio.to_thread(recent, self.outbox)
                await dispatch_alerts(rows, self.ops.state, self.send_alert)
            except (OSError, ValueError, discord.DiscordException):
                logging.warning("Discord alert processing failed; will retry.")
            await asyncio.sleep(15)

    async def send_alert(self, row):
        try:
            channel = self.get_channel(self.ops.access.channel) or await self.fetch_channel(self.ops.access.channel)
            if not isinstance(channel, discord.TextChannel) or channel.guild.id != self.ops.access.guild:
                raise RuntimeError("Configured Discord destination could not be validated.")
            await channel.send(embed=discord.Embed(title="DCO 테스트 실패", description=summary(row)),
                               view=self.alert_view(row))
        except discord.DiscordException:
            raise RuntimeError("Discord rejected alert delivery.") from None

    def alert_view(self, row):
        async def inspect(interaction):
            await self.run(interaction, self.show_analysis, row["run_id"])

        async def retry(interaction):
            await self.run(interaction, self.retry, row["run_id"])

        return view(Callback("테스트 재실행", retry), Callback("오류 분석", inspect), timeout=900)

    async def run(self, interaction, handler, *args):
        try:
            self.ops.authorize(actor(interaction))
        except PermissionError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return
        command = getattr(interaction, "command", None)
        print(f"Accepted Discord interaction: {getattr(command, 'name', 'button')}.", flush=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await handler(interaction, *args)
        except (ValueError, OSError, TimeoutError, discord.DiscordException) as error:
            logging.warning("Discord handler %s failed (%s).", handler.__name__, type(error).__name__)
            try:
                await interaction.followup.send("요청을 완료하지 못했습니다. 입력·권한·실행 상태를 확인해 주세요.", ephemeral=True)
            except discord.DiscordException:
                pass

    async def launch(self, interaction, kind, environment):
        initial = await self.ops.mcp.start(kind, environment)
        await interaction.followup.send(f'테스트 실행 ID `{initial["run_id"]}`', ephemeral=True)
        result = await self.ops.mcp.wait(initial["run_id"])
        await self.report_completion(interaction, summary(await self.ops.inspect(actor(interaction), result["run_id"])))

    async def report_completion(self, interaction, message):
        try:
            await interaction.followup.send(message, ephemeral=True)
        except discord.NotFound:
            self.ops.authorize(actor(interaction))
            channel = self.get_channel(interaction.channel_id) or await self.fetch_channel(interaction.channel_id)
            if isinstance(channel, discord.TextChannel) and channel.guild.id == self.ops.access.guild:
                await channel.send(message)

    async def retry(self, interaction, run_id):
        row = await self.ops.inspect(actor(interaction), run_id)
        await self.launch(interaction, row["test_type"], row["environment"])

    async def show_analysis(self, interaction, run_id):
        analysis, row = await self.ops.analyze_failure(actor(interaction), run_id)
        await interaction.followup.send(
            f'{summary(row)}\n분류 **{CLASSIFICATIONS[analysis["incident_type"]]}**\n'
            f'추정 원인 · {CAUSES[analysis["suspected_cause"]]}\n'
            f'제안 · {ACTIONS[analysis["recommended_action"]]}', ephemeral=True,
        )

    async def confirm(self, interaction, run_id):
        plan = await self.ops.plan(actor(interaction), run_id)
        async def handle(request, approve):
            async def complete(reply):
                verification_id = None

                async def acknowledge(run):
                    nonlocal verification_id
                    verification_id = run
                    try:
                        await reply.followup.send(f'재검증 ID `{run}`', ephemeral=True)
                    except discord.DiscordException:
                        pass

                try:
                    outcome = await self.ops.decide(actor(reply), plan.id, approve, acknowledge)
                except ValueError:
                    await self.report_completion(reply, (
                        f'최초 장애 `{run_id}` · 계획 `{plan.id}`\n'
                        f'재검증 ID {verification_id or "시작 전"} · 복구 미확인\n'
                        '승인 상태 또는 재검증 결과에 대한 관리자 확인이 필요합니다.'
                    ))
                    return
                if outcome is None:
                    await reply.followup.send("복구 요청을 거절했습니다.", ephemeral=True)
                    return
                row, duration = outcome
                completed = row["status"] == "passed"
                await self.report_completion(reply, (
                    f'최초 장애 `{run_id}` · 계획 `{plan.id}`\n{ACTIONS[plan.action]}\n{summary(row | {"recheck": True})}\n'
                    f'복구 {"완료" if completed else "미확인"} · 소요 {duration}초 · '
                    f'추가 관리자 조치 {"없음" if completed else "필요"}'
                ))
            await self.run(request, complete)

        await interaction.followup.send(
            f'복구 계획 `{plan.id}` · 장애 실행 `{plan.run_id}`\n'
            f'확인된 근거 · {plan.evidence}\n추정 원인 · {CAUSES[plan.cause]}\n'
            f'대상 · 격리 QA\n작업 · {ACTIONS[plan.action]}\n'
            f'영향 · 합성 QA만\n재검증 · MCP `run_{plan.kind}_test`\n승인 유효시간 5분',
            ephemeral=True,
            view=view(Callback("승인", lambda r: handle(r, True), danger=True),
                      Callback("거절", lambda r: handle(r, False))),
        )

    def register(self):
        command = lambda **kwargs: self.tree.command(guild=self.guild, **kwargs)

        @command(description="최근 저장된 테스트 결과 확인")
        async def status(interaction: discord.Interaction):
            async def output(reply):
                rows = await asyncio.to_thread(recent, self.outbox)
                prefix = "최근 저장된 결과입니다. 실시간 상태는 /smoke로 확인하세요."
                if rows:
                    receipt = self.ops.state / (rows[0]["run_id"] + ".alert")
                    failed_delivery = receipt.with_name(rows[0]["run_id"] + ".alert-error")
                    delivery = receipt.read_text() if receipt.exists() else (
                        "재전송 대기" if failed_delivery.exists() else "기록 없음"
                    )
                    await reply.followup.send(f"{prefix}\n{summary(rows[0])}\nDiscord 알림 · {delivery}", ephemeral=True)
                else:
                    await reply.followup.send("아직 저장된 결과가 없습니다.", ephemeral=True)
            await self.run(interaction, output)

        @command(description="MCP Smoke 실행")
        @app_commands.choices(environment=[app_commands.Choice(name=value, value=value) for value in ("qa", "production")])
        async def smoke(interaction: discord.Interaction, environment: str = "qa"):
            await self.run(interaction, self.launch, "smoke", environment)

        @command(description="격리 QA 전체 회귀 실행")
        async def regression(interaction: discord.Interaction):
            await self.run(interaction, self.launch, "regression", "qa")

        @command(description="실행 ID로 테스트 조회")
        async def result(interaction: discord.Interaction, run_id: str):
            async def output(reply):
                await reply.followup.send(summary(await self.ops.inspect(actor(reply), run_id)), ephemeral=True)
            await self.run(interaction, output)

        @command(description="실패 실행을 Codex로 분석")
        async def analyze(interaction: discord.Interaction, run_id: str):
            await self.run(interaction, self.show_analysis, run_id)

        @command(description="분석된 QA 복구에 대한 승인 요청")
        async def recover(interaction: discord.Interaction, run_id: str):
            await self.run(interaction, self.confirm, run_id)

        @command(description="DCO 운영 명령어 안내")
        async def help(interaction: discord.Interaction):
            async def output(reply):
                await reply.followup.send("/status · /smoke · /regression · /result · /analyze · /recover · /help",
                                          ephemeral=True)
            await self.run(interaction, output)


async def main(args):
    settings = config(args.env_file)
    entries = (settings.get("DISCORD_ALLOWED_USER_IDS") or "").split(",")
    users = frozenset(int(value.strip()) for value in entries if value.strip().isdigit())
    if not args.gateway_check and (not users or any(not value.strip().isdigit() for value in entries)):
        raise ValueError("Discord operator IDs must be numeric.")
    access = Access(int(settings["DISCORD_GUILD_ID"]), int(settings["DISCORD_CHANNEL_ID"]), users)
    token = settings.get("DISCORD_BOT_TOKEN")
    if not token or min(access.guild, access.channel, *access.users) <= 0:
        raise ValueError("Discord token and positive IDs are required.")
    args.state.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.state.stat().st_uid != os.getuid() or args.state.stat().st_mode & 0o077:
        raise ValueError("Discord state must be private.")
    ops = Operations(access, Playwright(args.socket), args.state,
                     recovery=settings.get("DISCORD_RECOVERY_ENABLED", "").lower() == "true", demo_dir=args.demo_dir)
    with (args.state / "bot.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        await connect(ops, args, settings, token)


async def connect(ops, args, settings, token):
    async with Bot(ops, args.outbox, settings.get("DISCORD_ALERT_ENABLED", "").lower() == "true",
                   gateway_check=args.gateway_check) as bot:
        if args.gateway_check:
            await asyncio.wait_for(bot.start(token, reconnect=False), 45)
            if not bot.gateway_verified:
                raise ValueError("Discord destination is unavailable.")
        else:
            await bot.start(token)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.discord")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--outbox", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--demo-dir", type=Path)
    parser.add_argument("--gateway-check", action="store_true")
    try:
        asyncio.run(main(parser.parse_args()))
    except (discord.DiscordException, OSError, ValueError, TimeoutError, KeyError, TypeError):
        raise SystemExit("Discord operations startup failed. Verify local permissions, authentication and MCP availability.") from None
