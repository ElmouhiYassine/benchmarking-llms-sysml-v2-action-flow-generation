import requests
import time


url = "http://localhost:8080/completion"

payload = {
    "prompt": "Reply only with OK.",
    "temperature": 0.0,
    "n_predict": 10,
    "stream": False,
}

start = time.perf_counter()

try:
    response = requests.post(
        url,
        json=payload,
        timeout=(10, 60),
    )

    print("Elapsed:", time.perf_counter() - start)
    print("Status:", response.status_code)
    print("Response:", response.text)

except Exception as error:
    print("Elapsed:", time.perf_counter() - start)
    print("Error:", repr(error))