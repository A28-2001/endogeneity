"""Dataset adapters: raw event logs -> one canonical schema.

The viability check (and later the whole pipeline) should not care which dataset
it is looking at. Each adapter normalises a raw log into a single Polars frame:

    user_id       Int64
    timestamp     Int64, Unix MILLISECONDS
    item_id       Int64
    is_covariate  Bool -- counts toward pre-index covariates (the "engagement" signal)
    is_treatment  Bool -- the adoption event; a user's FIRST one is their index date
    is_outcome    Bool -- counts toward the post-index outcome

Splitting the event role into three booleans rather than one categorical matters:
in RetailRocket the three roles are disjoint event types, but in MovieLens a
single rating can be a covariate event, the treatment event, and an outcome event
at once. A categorical cannot express that; three flags can.

Adapters return (frame, meta) where meta carries the labels the report prints.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"

MS_PER_SEC = 1_000


# --------------------------------------------------------------- RetailRocket
def load_retailrocket(path: Path | None = None) -> tuple[pl.DataFrame, dict]:
    """RetailRocket ecommerce log. Treatment = first add-to-cart."""
    path = path or (RAW_DIR / "events.csv")
    if not path.exists():
        raise SystemExit(f"{path} not found. Run: python scripts/download_data.py")

    ev = pl.read_csv(
        path,
        schema_overrides={
            "timestamp": pl.Int64,
            "visitorid": pl.Int64,
            "event": pl.Categorical,
            "itemid": pl.Int64,
            "transactionid": pl.Float64,
        },
    )

    quality = {
        "duplicate_rows": ev.height - ev.unique().height,
        "event_type_counts": {
            r["event"]: r["count"]
            for r in ev["event"].value_counts().sort("count", descending=True).iter_rows(named=True)
        },
        "transactionid_on_non_transaction_rows": ev.filter(
            (pl.col("event") != "transaction") & pl.col("transactionid").is_not_null()
        ).height,
        "transactionid_missing_on_transaction_rows": ev.filter(
            (pl.col("event") == "transaction") & pl.col("transactionid").is_null()
        ).height,
    }

    canon = ev.select(
        pl.col("visitorid").alias("user_id"),
        pl.col("timestamp"),  # already milliseconds
        pl.col("itemid").alias("item_id"),
        (pl.col("event") == "view").alias("is_covariate"),
        (pl.col("event") == "addtocart").alias("is_treatment"),
        (pl.col("event") == "transaction").alias("is_outcome"),
    )

    meta = {
        "dataset": "retailrocket",
        "treatment_label": "first add-to-cart",
        "outcome_label": "transaction",
        "covariate_label": "view",
        "timestamp_unit_in_source": "milliseconds",
        "quality": quality,
        "license": "CC BY-NC-SA 4.0 (Retail Rocket, via Kaggle)",
    }
    return canon, meta


# ------------------------------------------------------------------ MovieLens
def movielens_genre_table(root: Path | None = None) -> pl.DataFrame:
    """Per-genre adoption rate: share of users who ever rate that genre.

    Reported in full so the genre choice is visibly evidence-based rather than
    picked to clear a threshold.
    """
    root = root or (RAW_DIR / "ml-32m")
    ratings = pl.read_csv(
        root / "ratings.csv",
        schema_overrides={"userId": pl.Int64, "movieId": pl.Int64,
                          "rating": pl.Float64, "timestamp": pl.Int64},
    )
    movies = pl.read_csv(root / "movies.csv",
                         schema_overrides={"movieId": pl.Int64, "genres": pl.Utf8})

    n_users = ratings["userId"].n_unique()
    exploded = movies.select(
        "movieId", pl.col("genres").str.split("|").alias("genre")
    ).explode("genre")

    joined = ratings.select("userId", "movieId").join(exploded, on="movieId", how="inner")
    per_genre = joined.group_by("genre").agg(
        pl.col("userId").n_unique().alias("adopters"),
        pl.len().alias("ratings"),
    ).with_columns(
        (100.0 * pl.col("adopters") / n_users).alias("pct_users")
    ).sort("pct_users", descending=True)
    return per_genre


def _read_movielens_raw(root: Path | None = None) -> tuple[pl.DataFrame, pl.DataFrame]:
    root = root or (RAW_DIR / "ml-32m")
    ratings_path, movies_path = root / "ratings.csv", root / "movies.csv"
    for p in (ratings_path, movies_path):
        if not p.exists():
            raise SystemExit(
                f"{p} not found. Run: python scripts/download_data.py --dataset movielens"
            )
    ratings = pl.read_csv(
        ratings_path,
        schema_overrides={"userId": pl.Int64, "movieId": pl.Int64,
                          "rating": pl.Float64, "timestamp": pl.Int64},
    )
    movies = pl.read_csv(movies_path,
                         schema_overrides={"movieId": pl.Int64, "genres": pl.Utf8})
    return ratings, movies


def load_movielens_movies(root: Path | None = None) -> pl.DataFrame:
    """movieId -> genre list. Genre-agnostic lookup, joined downstream."""
    _, movies = _read_movielens_raw(root)
    return movies.select(
        pl.col("movieId").alias("item_id"),
        pl.col("genres").str.split("|").alias("genres"),
    )


def load_movielens_events(root: Path | None = None) -> tuple[pl.DataFrame, dict]:
    """MovieLens ratings as canonical events, with NO treatment definition baked in.

    The treatment flag depends on the genre choice, which is a pre-registration
    decision. Keeping it out of this layer means changing genre later re-runs a
    small join instead of sessionizing 32M rows again.
    """
    ratings, movies = _read_movielens_raw(root)
    quality = {
        "duplicate_user_movie_pairs":
            ratings.height - ratings.unique(subset=["userId", "movieId"]).height,
        "movies_total": movies.height,
        "ratings_without_movie_row": ratings.join(
            movies.select("movieId"), on="movieId", how="anti").height,
        "rating_value_range": [float(ratings["rating"].min()), float(ratings["rating"].max())],
    }
    canon = ratings.select(
        pl.col("userId").alias("user_id"),
        # MovieLens timestamps are Unix SECONDS -> convert to milliseconds.
        (pl.col("timestamp") * MS_PER_SEC).alias("timestamp"),
        pl.col("movieId").alias("item_id"),
        pl.lit(True).alias("is_covariate"),   # every rating is engagement
        pl.lit(True).alias("is_outcome"),     # every rating is return activity
    )
    meta = {
        "dataset": "movielens-32m",
        "outcome_label": "any subsequent rating (return activity)",
        "covariate_label": "rating",
        "timestamp_unit_in_source": "seconds (converted to ms)",
        "quality": quality,
        "license": "GroupLens / MovieLens, research use with citation",
    }
    return canon, meta


def load_movielens(genre: str, root: Path | None = None) -> tuple[pl.DataFrame, dict]:
    """MovieLens ratings log with treatment = first rating of a movie in `genre`."""
    canon, meta = load_movielens_events(root)
    movies = load_movielens_movies(root)

    known = set(movies["genres"].explode().unique().drop_nulls().to_list())
    if genre not in known:
        raise SystemExit(
            f"genre {genre!r} not found. Available:\n  " + "\n  ".join(sorted(known))
        )

    in_genre = movies.select(
        "item_id", pl.col("genres").list.contains(genre).alias("is_treatment")
    )
    canon = canon.join(in_genre, on="item_id", how="left").with_columns(
        pl.col("is_treatment").fill_null(False)
    )

    meta = {
        **meta,
        "dataset": f"movielens-32m[{genre}]",
        "genre": genre,
        "treatment_label": f"first rating of a {genre} movie",
        "quality": {**meta["quality"], "movies_in_genre": int(in_genre["is_treatment"].sum())},
    }
    return canon, meta


def load_events(dataset: str, root: Path | None = None) -> tuple[pl.DataFrame, dict]:
    """Genre-agnostic canonical events for the Polars -> Parquet pipeline leg."""
    if dataset == "movielens":
        return load_movielens_events(root)
    if dataset == "retailrocket":
        return load_retailrocket(root)
    raise SystemExit(f"unknown dataset {dataset!r}")


LOADERS = {"retailrocket": load_retailrocket, "movielens": load_movielens}
