"""HTTP entry points.

POST /enqueue   called by cio's webhook action; queues the job and answers 202 at once.
POST /generate  called by Cloud Tasks, one job per call, at the queue's throttled rate.
GET  /          health check.
"""
import hmac

from flask import Flask, jsonify, request

from app import log, settings, tasks, worker
from app.errors import PermanentError

app = Flask(__name__)


def _webhook_authorised():
    expected = settings.WEBHOOK_SECRET
    given = request.headers.get("Authorization", "")
    return bool(expected) and hmac.compare_digest(given.encode(), f"Bearer {expected}".encode())


@app.get("/")
def health():
    return {"ok": True}


@app.post("/enqueue")
def enqueue():
    if not _webhook_authorised():
        return jsonify(error="unauthorised"), 401
    try:
        job = worker.validate_job(request.get_json(silent=True))
    except PermanentError as e:
        log.warning("rejected webhook", error=str(e))
        return jsonify(error=str(e)), 400

    if settings.ENQUEUE_MODE == "inline":  # local testing: do the work now
        try:
            file = worker.process(job)
        except PermanentError as e:
            worker.mark_failed(job, str(e))
            return jsonify(error=str(e)), 422
        return jsonify(status="done", file_id=file["id"], url=file["webViewLink"]), 200

    task_name = tasks.enqueue(job)
    return jsonify(status="queued", task=task_name.rsplit("/", 1)[-1]), 202


@app.post("/generate")
def generate():
    if not tasks.is_from_queue(request.headers.get("Authorization")):
        return jsonify(error="unauthorised"), 401
    attempt = int(request.headers.get("X-CloudTasks-TaskRetryCount", "0")) + 1
    try:
        job = worker.validate_job(request.get_json(silent=True))
    except PermanentError as e:
        log.error("bad job in queue", error=str(e))
        return jsonify(error=str(e)), 200  # 2xx: do not retry

    try:
        file = worker.process(job)
        return jsonify(status="done", file_id=file["id"]), 200
    except PermanentError as e:
        log.error("cert failed permanently", person_id=job["id"], template_key=job["template_key"], error=str(e))
        worker.mark_failed(job, str(e))
        return jsonify(status="failed", error=str(e)), 200
    except Exception as e:
        if attempt >= settings.MAX_ATTEMPTS:
            log.error("cert failed after final attempt", person_id=job["id"], attempt=attempt, error=repr(e))
            worker.mark_failed(job, f"gave up after {attempt} attempts: {e}")
            return jsonify(status="failed", error=str(e)), 200
        log.warning("cert attempt failed, will retry", person_id=job["id"], attempt=attempt, error=repr(e))
        return jsonify(status="retry", error=str(e)), 500  # non-2xx: Cloud Tasks retries with backoff


if __name__ == "__main__":
    app.run(port=8080, debug=False)
