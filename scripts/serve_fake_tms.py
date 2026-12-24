"""Local stand-in for the TMS: python -m scripts.serve_fake_tms  (port 9100, keys key-a and key-b)."""
import os
import httpx, uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from tests.fake_tms import FakeTms

fake = FakeTms()
fake.random_500 = float(os.getenv("FAKE_500_RATE", "0.1"))
R = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED", "COD_NOT_READY"]
for i in range(40):
    fake.add(f"DEMO{i:03d}", R[i % 5], ["en", "hi", "ta", None][i % 4], ["", "Pincode mismatch"][i % 5 == 1], ["Plum", "boAt", "Snitch"][i % 3])


async def handle(req):
    if req.method == "POST" and req.url.path == "/v1/sandbox/ndr":
        b = await req.json()
        awb = fake.add(f"NEW{len(fake.ndrs)}", b["reason_code"], b["language"])
        return JSONResponse({"awb": awb})
    try:
        r = await fake(httpx.Request(req.method, str(req.url), headers=dict(req.headers), content=await req.body()))
    except httpx.TimeoutException:
        r = httpx.Response(504)
    return Response(r.content, r.status_code, {k: v for k, v in r.headers.items() if k in ("content-type", "retry-after")})


if __name__ == "__main__":
    uvicorn.run(Starlette(routes=[Route("/{p:path}", handle, methods=["GET", "POST"])]), port=9100, log_level="warning")
