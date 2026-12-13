import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8000"
KEY = uuid.uuid4().hex


def create_account(name, is_system=False):
    r = requests.post(f"{BASE}/accounts", json={"name": name, "is_system": is_system})
    r.raise_for_status()
    return r.json()["id"]


def pay(i):
    r = requests.post(
        f"{BASE}/transfers",
        json={"from_account_id": bank, "to_account_id": client, "amount": 100000},
        headers={"Idempotency-Key": KEY},
    )
    return  i, r.status_code, r.json()


bank = create_account("Race Bank", is_system=True)
client = create_account("Race Client")

with ThreadPoolExecutor(max_workers=10) as pool:
    results = list(pool.map(pay, range(10)))

print("status codes:", {code for _, code, _ in results})
print("transaction ids:", {body["transaction_id"] for _, _, body in results})
print("replayed true:", sum(1 for _, _, body in results if body.get("replayed")))
print("client balance:", requests.get(f"{BASE}/accounts/{client}/balance").json())
print("winner:", [i for i, _, body in results if "replayed" not in body])