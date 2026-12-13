import time

import requests


def retry(func, *args, attempts=3, **kwargs):
    for n in range(attempts):
        try:
            return func(*args, **kwargs)
        except (requests.ConnectionError, requests.Timeout):
            if n == attempts - 1:
                raise
            time.sleep(2**n)
