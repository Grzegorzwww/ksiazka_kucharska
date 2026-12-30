import os
from io import BytesIO

import pytest
from PIL import Image

from app.config import get_settings
from tests.helpers import create_recipe, make_image_bytes


def _upload(client, recipe_id, data, filename="zdjecie.jpg", content_type="image/jpeg"):
    return client.post(
        f"/api/recipes/{recipe_id}/image", files={"file": (filename, data, content_type)}
    )


def _stored_files():
    directory = get_settings().recipe_images_path
    return sorted(p.name for p in directory.iterdir()) if directory.exists() else []


@pytest.mark.parametrize(
    ("fmt", "mode"), [("JPEG", "RGB"), ("PNG", "RGB"), ("PNG", "RGBA"), ("WEBP", "RGB")]
)
def test_upload_valid_image_is_reencoded_to_webp(auth_client, fmt, mode):
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], make_image_bytes(fmt, mode=mode))
    assert response.status_code == 200, response.text

    image_url = response.json()["image_url"]
    filename = image_url.rsplit("/", 1)[1]
    assert image_url.startswith("/media/recipes/") and filename.endswith(".webp")
    assert "zdjecie" not in filename  # nazwa od użytkownika nie trafia na dysk

    served = auth_client.get(image_url)
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/webp"
    assert Image.open(BytesIO(served.content)).format == "WEBP"


def test_large_image_is_downscaled(auth_client):
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], make_image_bytes("JPEG", size=(4000, 3000)))
    served = auth_client.get(response.json()["image_url"])
    assert max(Image.open(BytesIO(served.content)).size) == 1600


def test_exif_metadata_is_removed(auth_client):
    exif = Image.Exif()
    exif[0x010F] = "AparatPauliny"  # Make
    exif[0x8825] = {1: "N", 2: (52.0, 13.0, 0.0)}  # GPS
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], make_image_bytes("JPEG", exif=exif.tobytes()))
    served = auth_client.get(response.json()["image_url"]).content
    assert b"AparatPauliny" not in served
    assert not Image.open(BytesIO(served)).getexif()


@pytest.mark.parametrize(
    ("data", "filename", "content_type"),
    [
        (b"to nie jest obraz", "zdjecie.jpg", "image/jpeg"),
        (b"<script>alert(1)</script>", "zdjecie.png", "image/png"),
        (b"%PDF-1.4 fake", "zdjecie.webp", "image/webp"),
    ],
)
def test_fake_image_with_image_extension_rejected(auth_client, data, filename, content_type):
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], data, filename, content_type)
    assert response.status_code == 415
    assert _stored_files() == []


@pytest.mark.parametrize("fmt", ["GIF", "BMP", "TIFF"])
def test_disallowed_real_image_formats_rejected(auth_client, fmt):
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], make_image_bytes(fmt), "zdjecie.jpg")
    assert response.status_code == 415
    assert response.json()["errors"][0]["field"] == "file"


def test_truncated_image_rejected(auth_client):
    data = make_image_bytes("JPEG", size=(1200, 900))
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], data[: len(data) // 2])
    assert response.status_code == 422
    assert _stored_files() == []


def test_decompression_bomb_rejected(auth_client):
    image = Image.new("1", (8000, 8000))  # 64 Mpx, a plik ma kilka kB
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], buffer.getvalue(), "bomba.png", "image/png")
    assert response.status_code == 422
    assert "rozdzielczość" in response.json()["detail"]


def test_empty_file_rejected(auth_client):
    recipe = create_recipe(auth_client)
    assert _upload(auth_client, recipe["id"], b"").status_code == 422


def test_too_large_file_rejected(auth_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    noise = Image.frombytes("RGB", (800, 800), os.urandom(800 * 800 * 3))
    buffer = BytesIO()
    noise.save(buffer, format="PNG")  # ~1,9 MB, nie da się skompresować
    recipe = create_recipe(auth_client)
    response = _upload(auth_client, recipe["id"], buffer.getvalue(), "duze.png", "image/png")
    assert response.status_code == 413
    assert _stored_files() == []


def test_replacing_image_deletes_old_file(auth_client):
    recipe = create_recipe(auth_client)
    first = _upload(auth_client, recipe["id"], make_image_bytes()).json()["image_url"]
    second = _upload(auth_client, recipe["id"], make_image_bytes("PNG")).json()["image_url"]
    assert first != second
    assert _stored_files() == [second.rsplit("/", 1)[1]]
    assert auth_client.get(first).status_code == 404


def test_delete_image_and_recipe_remove_files(auth_client):
    recipe = create_recipe(auth_client)
    _upload(auth_client, recipe["id"], make_image_bytes())
    assert auth_client.delete(f"/api/recipes/{recipe['id']}/image").status_code == 204
    assert _stored_files() == []

    _upload(auth_client, recipe["id"], make_image_bytes())
    auth_client.delete(f"/api/recipes/{recipe['id']}")
    assert _stored_files() == []


def test_upload_to_missing_recipe(auth_client):
    assert _upload(auth_client, 999, make_image_bytes()).status_code == 404
    assert _stored_files() == []


def test_media_requires_login(auth_client, client):
    recipe = create_recipe(auth_client)
    url = _upload(auth_client, recipe["id"], make_image_bytes()).json()["image_url"]
    auth_client.post("/api/auth/logout")
    assert client.get(url).status_code == 401


@pytest.mark.parametrize(
    "filename",
    ["..%2F..%2Fpaulina_kitchen.db", "paulina_kitchen.db", "abc.webp", "%2Fetc%2Fpasswd"],
)
def test_media_path_traversal_blocked(auth_client, filename):
    response = auth_client.get(f"/media/recipes/{filename}")
    assert response.status_code == 404
    assert "paulina_kitchen" not in response.text
