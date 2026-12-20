import json
from pathlib import Path

import httpx

from gateway.main import create_app

COLLECTION = Path(__file__).parent.parent / "postman" / "VyshMarket.postman_collection.json"


def collection_routes() -> set[str]:
    data = json.loads(COLLECTION.read_text(encoding="utf-8"))
    routes = set()
    for folder in data["item"]:
        for item in folder["item"]:
            path = "/" + "/".join(item["request"]["url"]["path"])
            path = path.replace("{{orderId}}", "{order_id}").replace("unknown", "{order_id}")
            routes.add(item["request"]["method"] + " " + path)
    return routes


def test_collection_covers_all_gateway_routes():
    app = create_app(httpx.Client(), httpx.Client())
    covered = collection_routes()
    for route in app.routes:
        if route.path in ("/docs", "/docs/oauth2-redirect", "/openapi.json", "/redoc"):
            continue
        for method in route.methods:
            assert method + " " + route.path in covered
