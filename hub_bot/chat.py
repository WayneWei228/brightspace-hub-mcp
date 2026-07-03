"""One-shot CLI for testing the agent without Telegram: python3 -m hub_bot.chat "question"."""
import argparse
import sys

from hub_lib.storage import FileStorage

from .agent import HubAgent
from .config import load_bot_config


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hub_bot.chat")
    parser.add_argument("question", nargs="+", help="what to ask")
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)

    config = load_bot_config()
    agent = HubAgent(
        FileStorage(),
        model=args.model or config["model"],
        max_tool_rounds=config["max_tool_rounds"],
        api_key=config["anthropic_api_key"],
    )
    reply, _ = agent.ask(" ".join(args.question))
    print(reply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
