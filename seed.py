import requests

BASE = "http://127.0.0.1:8000"
def create_account(name, is_system=False):
    r = requests.post(f"{BASE}/accounts", json={"name": name, "is_system": is_system})
    r.raise_for_status()
    return r.json()["id"]

def transfer(from_id, to_id, amount, description=None):
    r = requests.post(
        f"{BASE}/transfers",
        json={
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount": amount,
            "description": description,
        },
    )
    r.raise_for_status()
    return r.json()

Bank = create_account("Bank", is_system=True)
Client1 = create_account("Client 1")
Client2 = create_account("Client 2")
transfer(Bank, Client1, 1000000, "Initial deposit to Client 1")
transfer(Bank, Client2, 1000000, "Initial deposit to Client 2")
transfer(Client1, Client2, 500000, "Payment for services")