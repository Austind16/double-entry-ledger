from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8000"


def create_account(name, is_system=False):
    r = requests.post(f"{BASE}/accounts", json={"name": name, "is_system": is_system})
    r.raise_for_status()
    return r.json()["id"]


def pay(payer, receiver):
    r = requests.post(
        f"{BASE}/transfers",
        json={"from_account_id": payer, "to_account_id": receiver, "amount": 100000},
    )
    r.raise_for_status()
    return r.json()


bank = create_account("Race Bank", is_system=True)
client1 = create_account("Race Client 1")
client2 = create_account("Race Client 2")

pay(bank, client1)
pay(bank, client2)
original_id = pay(client1, client2)["transaction_id"]


def reverse(_):
    r = requests.post(f"{BASE}/transactions/{original_id}/reverse")
    return r.status_code, r.json()


with ThreadPoolExecutor(max_workers=10) as pool:
    results = list(pool.map(reverse, range(10)))

print("status codes:", Counter(code for code, _ in results))
print("reversal ids:", {body.get("transaction_id") for _, body in results})
print("client 1:", requests.get(f"{BASE}/accounts/{client1}/balance").json())
print("client 2:", requests.get(f"{BASE}/accounts/{client2}/balance").json())