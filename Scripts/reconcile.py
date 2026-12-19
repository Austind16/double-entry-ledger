import sys

import requests

BASE = "http://127.0.0.1:8000"


def main():
    r = requests.get(f"{BASE}/admin/reconcile")
    r.raise_for_status()
    result = r.json()

    print("ok:", result["ok"])
    print("total of all entries:", result["total_of_all_entries"])
    print("unbalanced transactions:", result["unbalanced_transactions"])
    print("accounts with wrong balance:", result["accounts_with_wrong_balance"])

    if result["ok"]:
        print("BOOKS BALANCE")
    else:
        print("BOOKS DO NOT BALANCE")
        sys.exit(1)


if __name__ == "__main__":
    main()