"""Telegram front-end: python3 -m hub_bot.telegram_bot.

Setup (one-time):
1. Create a bot with @BotFather -> token.
2. Put it in ~/.brightspace-student-hub/bot_config.json:
   {"telegram_token": "...", "allowed_telegram_ids": []}
3. Run, send /start, copy your ID into allowed_telegram_ids, restart.
"""
import sys
from datetime import datetime, timezone

from hub_lib import tools
from hub_lib.storage import FileStorage

from .agent import HubAgent
from .config import load_bot_config

TELEGRAM_LIMIT = 4000  # hard API limit is 4096


def is_allowed(config, user_id):
    return user_id in (config.get("allowed_telegram_ids") or [])


class QuotaTracker:
    """Per-user daily message counter (in-memory; resets on UTC day change)."""

    def __init__(self, limit):
        self.limit = limit
        self._day = None
        self._counts = {}

    def allow(self, user_id):
        today = datetime.now(timezone.utc).date()
        if today != self._day:
            self._day = today
            self._counts = {}
        self._counts[user_id] = self._counts.get(user_id, 0) + 1
        return self._counts[user_id] <= self.limit


def truncate(text, limit=TELEGRAM_LIMIT):
    return text if len(text) <= limit else text[: limit - 1] + "…"


def render_deadlines(envelope):
    rows = envelope["data"]
    if not rows:
        return "接下来没有已知的 deadline 🎉"
    lines = [f"• [{r['course']}] {r['name']} — {r['due_date_local']}" for r in rows]
    lines.append(f"(数据截至 {envelope['age_minutes']} 分钟前)")
    return "\n".join(lines)


def render_summary(envelope):
    d = envelope["data"]
    lines = ["📋 本周概览"]
    deadlines = d.get("learn_deadlines_this_week", [])
    lines.append("Learn deadlines:" if deadlines else "Learn deadlines: 无")
    lines += [f"• [{x['course']}] {x['name']} — {x['due_local']}" for x in deadlines]
    if d.get("crowdmark_skipped"):
        lines.append(f"Crowdmark: 跳过（{d['crowdmark_skipped']}）")
    else:
        lines.append(f"Crowdmark: {len(d.get('crowdmark_not_submitted_this_week', []))} 项未交, "
                     f"{len(d.get('crowdmark_awaiting_grade', []))} 项等成绩")
    if d.get("piazza_skipped"):
        lines.append(f"Piazza: 跳过（{d['piazza_skipped']}）")
    else:
        unread = d.get("piazza_unread_instructor_answers", [])
        lines.append(f"Piazza: {len(unread)} 门课有未读教师回答" if unread else "Piazza: 无未读教师回答")
    return "\n".join(lines)


def main():
    config = load_bot_config()
    if not config["telegram_token"]:
        print("ERROR: no telegram_token in bot_config.json — see module docstring.", file=sys.stderr)
        return 2

    from telegram import Update
    from telegram.constants import ChatAction
    from telegram.ext import (Application, CommandHandler, ContextTypes,
                              MessageHandler, filters)

    storage = FileStorage()
    agent = HubAgent(storage, model=config["model"],
                     max_tool_rounds=config["max_tool_rounds"],
                     history_max_messages=config["history_max_messages"],
                     api_key=config["anthropic_api_key"])
    quota = QuotaTracker(config["daily_message_quota"])
    histories = {}

    async def guard(update):
        user = update.effective_user
        if not is_allowed(config, user.id):
            await update.message.reply_text(
                f"你的 Telegram ID 是 {user.id}。把它加进 bot_config.json 的 "
                f"allowed_telegram_ids 后重启 bot 即可使用。")
            return False
        if not quota.allow(user.id):
            await update.message.reply_text("今日消息额度已用完，明天再来吧。")
            return False
        return True

    async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            f"你好！我可以查你的 Learn/Crowdmark/Piazza。\n"
            f"直接用自然语言问（如“这周有什么 due”），或用命令：\n"
            f"/deadlines [天数]  /summary\n你的 Telegram ID: {update.effective_user.id}")

    async def cmd_deadlines(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await guard(update):
            return
        days = int(context.args[0]) if context.args else 14
        env = tools.get_deadlines(storage, days=days)
        await update.message.reply_text(truncate(render_deadlines(env)))

    async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await guard(update):
            return
        env = tools.get_weekly_summary(storage)
        await update.message.reply_text(truncate(render_summary(env)))

    async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await guard(update):
            return
        chat_id = update.effective_chat.id
        await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
        reply, histories[chat_id] = agent.ask(update.message.text, histories.get(chat_id))
        await update.message.reply_text(truncate(reply))

    app = Application.builder().token(config["telegram_token"]).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("deadlines", cmd_deadlines))
    app.add_handler(CommandHandler("summary", cmd_summary))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("brightspace-hub bot polling... Ctrl+C to stop")
    app.run_polling()
    return 0


if __name__ == "__main__":
    sys.exit(main())
