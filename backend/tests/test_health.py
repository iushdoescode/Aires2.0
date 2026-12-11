def test_health_answers_get_and_head(client):
    assert client.get("/api/health").json()["ok"] is True
    assert client.head("/api/health").status_code == 200


def test_deep_health_checks_the_database(client):
    body = client.get("/api/health?deep=true").json()
    assert body["ok"] is True and body["databaseReachable"] is True


def test_deep_health_reports_a_broken_database(client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    import app.main as main

    class Down:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    monkeypatch.setattr(main, "engine", Down())
    r = client.get("/api/health?deep=true")
    assert r.status_code == 503 and r.json()["databaseReachable"] is False


def test_damaged_pdf_is_a_clear_400_not_a_crash(client):
    r = client.post("/api/resume", files={"file": ("broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")},
                    headers={"X-Client-Id": "test-damaged"})
    assert r.status_code in (400, 422) and "damaged" in r.text
