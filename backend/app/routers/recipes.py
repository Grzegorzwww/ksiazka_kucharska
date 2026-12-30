from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_auth
from app.config import get_settings
from app.database import get_db
from app.errors import PayloadTooLargeError
from app.schemas.recipe import (
    FavoriteIn,
    ImportedRecipe,
    RecipeCard,
    RecipeIn,
    RecipeOut,
    StatsOut,
    UrlIn,
)
from app.services import recipe_import, recipes, search

router = APIRouter(prefix="/api", tags=["recipes"], dependencies=[Depends(require_auth)])


@router.get("/recipes", response_model=list[RecipeCard])
def list_recipes(
    q: str | None = Query(default=None, max_length=100),
    scope: search.SearchScope = "all",
    category_id: int | None = Query(default=None, gt=0),
    favorite: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[RecipeCard]:
    """Lista przepisów. Z parametrem `q` - wyszukiwanie sortowane wg trafności,
    bez niego - od najnowszych."""
    found = search.search_recipes(
        db, q=q, scope=scope, category_id=category_id, favorite=favorite, limit=limit
    )
    return [RecipeCard.from_model(recipe) for recipe in found]


@router.post("/recipes", response_model=RecipeOut, status_code=status.HTTP_201_CREATED)
def create_recipe(payload: RecipeIn, db: Session = Depends(get_db)) -> RecipeOut:
    return RecipeOut.from_model(recipes.create_recipe(db, payload))


@router.get("/recipes/{recipe_id}", response_model=RecipeOut)
def get_recipe(recipe_id: int, db: Session = Depends(get_db)) -> RecipeOut:
    return RecipeOut.from_model(recipes.get_recipe(db, recipe_id))


@router.put("/recipes/{recipe_id}", response_model=RecipeOut)
def update_recipe(recipe_id: int, payload: RecipeIn, db: Session = Depends(get_db)) -> RecipeOut:
    recipe = recipes.get_recipe(db, recipe_id)
    return RecipeOut.from_model(recipes.update_recipe(db, recipe, payload))


@router.delete("/recipes/{recipe_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recipe(recipe_id: int, db: Session = Depends(get_db)) -> None:
    recipes.delete_recipe(db, recipes.get_recipe(db, recipe_id))


@router.put("/recipes/{recipe_id}/favorite", response_model=RecipeOut)
def set_favorite(recipe_id: int, payload: FavoriteIn, db: Session = Depends(get_db)) -> RecipeOut:
    recipe = recipes.get_recipe(db, recipe_id)
    return RecipeOut.from_model(recipes.set_favorite(db, recipe, payload.is_favorite))


@router.post("/recipes/{recipe_id}/image", response_model=RecipeOut)
def upload_image(
    recipe_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)
) -> RecipeOut:
    recipe = recipes.get_recipe(db, recipe_id)
    settings = get_settings()
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(
            f"Zdjęcie jest za duże (maks. {settings.max_upload_mb} MB).", field="file"
        )
    return RecipeOut.from_model(recipes.set_image(db, recipe, data))


@router.delete("/recipes/{recipe_id}/image", status_code=status.HTTP_204_NO_CONTENT)
def delete_image(recipe_id: int, db: Session = Depends(get_db)) -> None:
    recipes.remove_image(db, recipes.get_recipe(db, recipe_id))


@router.post("/recipes/{recipe_id}/image-url", response_model=RecipeOut)
def upload_image_from_url(recipe_id: int, payload: UrlIn, db: Session = Depends(get_db)) -> RecipeOut:
    """Pobiera zdjęcie z podanego linku i zapisuje je tak samo jak przesłany plik."""
    recipe = recipes.get_recipe(db, recipe_id)
    settings = get_settings()
    data = recipe_import.download_image(
        payload.url, settings.max_upload_bytes, settings.max_upload_mb
    )
    return RecipeOut.from_model(recipes.set_image(db, recipe, data))


@router.post("/import-recipe", response_model=ImportedRecipe)
def import_recipe(payload: UrlIn) -> ImportedRecipe:
    """Odczytuje przepis ze strony (schema.org/Recipe). Nic nie zapisuje."""
    return recipe_import.import_recipe(payload.url)


@router.get("/stats", response_model=StatsOut)
def stats(db: Session = Depends(get_db)) -> StatsOut:
    return recipes.get_stats(db)
