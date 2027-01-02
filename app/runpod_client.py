"""Send a job to a RunPod Serverless endpoint and wait for the file.

The key and endpoint IDs come from the server's environment. Never put them in the code, in GitHub, or in the web page.
"""
import base64
import json
import os
import time
import urllib.request

BASE = "https://api.runpod.ai/v2"


def _call(method: str, url: str, body=None) -> dict:
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["RUNPOD_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())


def picture(name: str, raw: bytes) -> dict:
    """One input file (jpg, png, webp, mp4, wav, mp3). `name` is the name the workflow loads."""
    return {"name": name, "data": base64.b64encode(raw).decode()}


def start(endpoint: str, job: dict, most_seconds: int = 1500) -> str:
    """Returns the job's id. Save it: a job goes on (and costs) even if the app restarts."""
    return _call("POST", f"{BASE}/{endpoint}/run", {"input": job, "policy": {"executionTimeout": most_seconds * 1000}})["id"]


def status(endpoint: str, job_id: str) -> dict:
    return _call("GET", f"{BASE}/{endpoint}/status/{job_id}")


def stop(endpoint: str, job_id: str) -> dict:
    return _call("POST", f"{BASE}/{endpoint}/cancel/{job_id}")


def wait(endpoint: str, job_id: str, most: int = 3600) -> dict:
    """RunPod's output: {"files": [{"name", "data" (base64)}], "seconds", "card"}. Gives up (and stops the job) after `most` seconds."""
    t0 = time.time()
    while time.time() - t0 < most:
        d = status(endpoint, job_id)
        if d.get("status") == "COMPLETED":
            out = d.get("output") or {}
            if isinstance(out, dict) and out.get("error"):
                raise RuntimeError(out["error"])
            return out
        if d.get("status") in ("FAILED", "CANCELLED", "TIMED_OUT"):
            raise RuntimeError(str(d.get("error") or d["status"])[:400])
        time.sleep(4)
    stop(endpoint, job_id)
    raise TimeoutError("That took too long, so it was stopped.")
