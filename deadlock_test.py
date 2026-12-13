from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = "http://127.0.0.1:8000"


def create_account(name, is_system=False):
    r = requests.post(f"{BASE}/accounts", json={"name": name, "is_system": is_system})
    r.raise_for_status()
    return r.json()["id"]


def transfer(from_id, to_id, amount):
    r = requests.post(
        f"{BASE}/transfers",
        json={"from_account_id": from_id, "to_account_id": to_id, "amount": amount},
    )
    return r.status_code


def run(job):
    return transfer(job[0], job[1], 1)


bank = create_account("DL Bank", is_system=True)
a = create_account("DL A")
b = create_account("DL B")
transfer(bank, a, 10_000_000)
transfer(bank, b, 10_000_000)

jobs = [(a, b)] * 50 + [(b, a)] * 50

with ThreadPoolExecutor(max_workers=10) as pool:
    codes = list(pool.map(run, jobs))

print(Counter(codes))
print("A:", requests.get(f"{BASE}/accounts/{a}/balance").json())
print("B:", requests.get(f"{BASE}/accounts/{b}/balance").json())