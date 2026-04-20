import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    DISCORD_TOKEN: str = os.environ["DISCORD_TOKEN"]
    FACEIT_API_KEY: str = os.environ["FACEIT_API_KEY"]
    BETTING_CHANNEL_ID: int = int(os.environ["BETTING_CHANNEL_ID"])
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "bot.db")
    GAME_ID: str = os.getenv("GAME_ID", "cs2")
    POLL_INTERVAL: int = int(os.getenv("POLL_INTERVAL", "30"))
    BET_WINDOW_SECONDS: int = int(os.getenv("BET_WINDOW_SECONDS", "120"))
    STARTING_BALANCE: int = int(os.getenv("STARTING_BALANCE", "1000"))
    FACEIT_BASE_URL: str = "https://open.faceit.com/data/v4"


config = Config()
