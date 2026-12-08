from conftest import ADMIN_ID, ADMIN_PASSWORD, admin_post
from core.rate_limiter import RateLimiter

NEW_HOTEL = {
    "hotel_name": "Maple Leaf Residency",
    "agent_name": "Kabir",
    "knowledge_base": "Check-in: 12 PM.\nPets: not allowed.",
    "is_active": "on",
}


def test_admin_pages_need_login(client):
    for url in ("/admin/", "/admin/hotels/new", "/admin/hotels/1/edit"):
        response = client.get(url)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/admin/login")


def test_login_page(client):
    response = client.get("/admin/login")
    assert response.status_code == 200
    assert b"Admin ID" in response.data


def test_wrong_password_is_rejected(client):
    response = admin_post(client, "/admin/login", {"admin_id": ADMIN_ID, "password": "wrong"})
    assert response.status_code == 401
    assert b"Wrong admin ID or password" in response.data
    assert client.get("/admin/").status_code == 302


def test_login_and_logout(admin_client):
    assert admin_client.get("/admin/").status_code == 200
    assert admin_post(admin_client, "/admin/logout").status_code == 302
    assert admin_client.get("/admin/").status_code == 302


def test_form_without_csrf_token_is_rejected(client):
    response = client.post("/admin/login", data={"admin_id": ADMIN_ID, "password": ADMIN_PASSWORD})
    assert response.status_code == 400


def test_login_attempts_are_limited(app, client):
    app.extensions["admin_login_limiter"] = RateLimiter(max_requests=2, window_seconds=300)
    for _ in range(2):
        admin_post(client, "/admin/login", {"admin_id": ADMIN_ID, "password": "wrong"})
    response = admin_post(client, "/admin/login", {"admin_id": ADMIN_ID, "password": ADMIN_PASSWORD})
    assert response.status_code == 429


def test_add_hotel_then_guests_can_chat_with_it(admin_client, gemini):
    response = admin_post(admin_client, "/admin/hotels/new", NEW_HOTEL)
    assert response.status_code == 302

    hotels_page = admin_client.get("/admin/").get_data(as_text=True)
    assert "Maple Leaf Residency" in hotels_page and "Kabir" in hotels_page

    assert admin_client.post("/api/chat", json={"agent_id": 1, "message": "Pets?"}).status_code == 200
    assert "Pets: not allowed." in gemini.calls[0]["system_instruction"]


def test_add_hotel_form_shows_errors(admin_client):
    response = admin_post(admin_client, "/admin/hotels/new", {"hotel_name": "", "agent_name": "", "knowledge_base": ""})
    assert response.status_code == 400
    page = response.get_data(as_text=True)
    assert "Hotel name is required" in page
    assert "Agent name is required" in page
    assert "knowledge base is required" in page


def test_json_knowledge_base_is_checked_and_formatted(app, admin_client):
    bad = admin_post(admin_client, "/admin/hotels/new", {**NEW_HOTEL, "knowledge_base": '{"check_in": }'})
    assert bad.status_code == 400
    assert "looks like JSON but has an error" in bad.get_data(as_text=True)

    good = admin_post(admin_client, "/admin/hotels/new", {**NEW_HOTEL, "knowledge_base": '{"check_in": "12 PM"}'})
    assert good.status_code == 302
    edit_page = admin_client.get("/admin/hotels/1/edit").get_data(as_text=True)
    assert '{\n  &#34;check_in&#34;: &#34;12 PM&#34;\n}' in edit_page


def test_duplicate_agent_name_for_same_hotel(admin_client):
    admin_post(admin_client, "/admin/hotels/new", NEW_HOTEL)
    response = admin_post(admin_client, "/admin/hotels/new", NEW_HOTEL)
    assert response.status_code == 400
    assert "already has an agent with this name" in response.get_data(as_text=True)


def test_edit_hotel(admin_client, gemini):
    admin_post(admin_client, "/admin/hotels/new", NEW_HOTEL)
    response = admin_post(admin_client, "/admin/hotels/1/edit", {**NEW_HOTEL, "knowledge_base": "Pets: welcome!"})
    assert response.status_code == 302

    admin_client.post("/api/chat", json={"agent_id": 1, "message": "Pets?"})
    assert "Pets: welcome!" in gemini.calls[0]["system_instruction"]


def test_turning_chat_off_stops_guest_chats(admin_client):
    admin_post(admin_client, "/admin/hotels/new", NEW_HOTEL)
    assert admin_post(admin_client, "/admin/hotels/1/toggle").status_code == 302
    assert admin_client.post("/api/chat", json={"agent_id": 1, "message": "Hi"}).status_code == 404

    admin_post(admin_client, "/admin/hotels/1/toggle")
    assert admin_client.post("/api/chat", json={"agent_id": 1, "message": "Hi"}).status_code == 200


def test_unknown_hotel_is_404(admin_client):
    assert admin_client.get("/admin/hotels/999/edit").status_code == 404


def test_non_ascii_csrf_token_is_rejected_not_a_crash(client):
    with client.session_transaction() as session:
        session["csrf_token"] = "test-csrf-token"
    response = client.post("/admin/login", data={"csrf_token": "é", "admin_id": ADMIN_ID, "password": ADMIN_PASSWORD})
    assert response.status_code == 400


def test_id_too_big_for_the_database_is_404(admin_client):
    huge = 2**64
    assert admin_client.get(f"/admin/hotels/{huge}/edit").status_code == 404
    assert admin_client.get(f"/admin/hotels/{huge}/rooms/").status_code == 404
    assert admin_post(admin_client, f"/admin/hotels/{huge}/toggle").status_code == 404


def test_long_hindi_knowledge_base_can_be_saved(admin_client, gemini):
    # 150,000 Devanagari characters are about 1.35 MB once form-encoded: more than the 512 KB API limit.
    response = admin_post(admin_client, "/admin/hotels/new", {**NEW_HOTEL, "knowledge_base": "क" * 150_000})
    assert response.status_code == 302


def test_head_request_is_not_a_login_attempt(app, client):
    app.extensions["admin_login_limiter"] = RateLimiter(max_requests=1, window_seconds=300)
    assert client.head("/admin/login").status_code == 200
    response = admin_post(client, "/admin/login", {"admin_id": ADMIN_ID, "password": ADMIN_PASSWORD})
    assert response.status_code == 302   # the HEAD request did not use up the only attempt
