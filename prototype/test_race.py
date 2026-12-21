import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests

name = "user" + uuid.uuid4().hex[:8]  # new name on every run


def signup(i):
    body = {"username": name, "email": f"{name}_{i}@test.com"}
    return requests.post("http://127.0.0.1:8000/signup", json=body, timeout=30).status_code


with ThreadPoolExecutor(max_workers=100) as pool:
    print(Counter(pool.map(signup, range(100))))