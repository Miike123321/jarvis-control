"""Read-only probe for a local Dify installation. No credentials or workflow execution."""
import http.client
import os


def local_status():
    try:
        port = int(os.environ.get("JARVIS_DIFY_PORT", "8088"))
        if not 1024 <= port <= 65535:
            raise ValueError
    except ValueError:
        return {"configured": False, "reachable": False, "error": "Invalid local port"}
    result = {"configured": True, "url": f"http://127.0.0.1:{port}", "reachable": False}
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        result.update(reachable=200 <= response.status < 400, http_status=response.status)
    except (OSError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return result
