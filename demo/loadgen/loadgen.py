import asyncio
import os
import random

import httpx

BASE_URL = os.getenv("LEDGER_URL", "http://ledger-api:8000")
INTERVAL_SECONDS = float(os.getenv("LOADGEN_INTERVAL_SECONDS", "1.0"))
PAIRS = ["USD-EUR", "USD-GBP", "USD-JPY", "EUR-USD"]
ACCOUNTS = [1, 2, 3]


async def run():
    async with httpx.AsyncClient(timeout=5.0) as client:
        while True:
            account = random.choice(ACCOUNTS)
            for coro in (
                client.get(f"{BASE_URL}/balance/{account}"),
                client.get(f"{BASE_URL}/rate/{random.choice(PAIRS)}"),
            ):
                try:
                    await coro
                except httpx.HTTPError:
                    pass

            if random.random() < 0.2:
                from_acc, to_acc = random.sample(ACCOUNTS, 2)
                try:
                    await client.post(
                        f"{BASE_URL}/transfer",
                        json={"from_account": from_acc, "to_account": to_acc, "amount": 1.0},
                    )
                except httpx.HTTPError:
                    pass

            await asyncio.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    asyncio.run(run())
