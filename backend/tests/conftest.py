import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.chain.sim import SimChain
from app.config import Settings
from app.service import Service


@pytest.fixture()
def svc():
    return Service(Settings(), SimChain())


@pytest.fixture()
def client(svc):
    return TestClient(create_app(Settings(), svc))


def process(client, invoice_id):
    r = client.post(f"/api/invoices/{invoice_id}/process")
    assert r.status_code == 200, r.text
    return r.json()
