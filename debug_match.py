"""Run this while a linked player is in queue / voting / warmup.
Usage: python debug_match.py
"""

import asyncio
import os
import json
from dotenv import load_dotenv
import aiohttp

load_dotenv()

API_KEY = os.environ["FACEIT_API_KEY"]
BASE = "https://open.faceit.com/data/v4"
HEADERS = {"Authorization": f"Bearer {API_KEY}", "Accept": "application/json"}

PLAYERS = [
    ("Saykoon", "9e68b693-a606-4359-80e5-d04bf0006681"),
    ("MopS280", "46565586-72f5-417c-84ce-7c15a5e7241f"),
    ("HeDESN1W", "03e094cb-6b92-4bac-828a-14ff9198e462"),
]


async def main():
    async with aiohttp.ClientSession(headers=HEADERS) as s:
        for nick, pid in PLAYERS:
            print(f"\n{'='*50}")
            print(f"Player: {nick} ({pid})")
            print(f"{'='*50}")

            # 1) History endpoint (what the bot uses)
            url = f"{BASE}/players/{pid}/history?game=cs2&offset=0&limit=3"
            async with s.get(url) as r:
                data = await r.json()
                items = data.get("items", [])
                print(f"\n  /history (last 3):")
                for item in items:
                    mid = item.get("match_id", "?")
                    st = item.get("status", "?")
                    started = item.get("started_at", "?")
                    finished = item.get("finished_at", "?")
                    print(f"    {mid}")
                    print(f"      status={st}  started={started}  finished={finished}")

            # 2) Direct match check on the most recent
            if items:
                mid = items[0]["match_id"]
                async with s.get(f"{BASE}/matches/{mid}") as r2:
                    mdata = await r2.json()
                    print(f"\n  /matches/{mid}:")
                    print(f"    status = {mdata.get('status')}")
                    print(f"    game   = {mdata.get('game')}")

            # 3) Check player detail for any match-related info
            async with s.get(f"{BASE}/players/{pid}") as r3:
                pdata = await r3.json()
                games = pdata.get("games", {}).get("cs2", {})
                print(f"\n  /players/{pid} (cs2 game data):")
                print(f"    {json.dumps(games, indent=6)}")

    print("\n" + "="*50)
    print("If all matches are FINISHED, no one is in a match right now.")
    print("Run this script DURING voting/warmup to see if the API shows it.")


asyncio.run(main())
