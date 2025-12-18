import time
from immudb.client import ImmudbClient
from concurrent.futures import ThreadPoolExecutor

def connect(port):
    immuUrl = f"localhost:{port}"
    client = ImmudbClient(immuUrl)
    client.login("immudb", "immudb")
    return client
