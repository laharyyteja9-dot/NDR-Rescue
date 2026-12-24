"""Per-brand rules. Editable in the console, enforced in code by the engine."""
from .clock import ts
from .db import brand_config, one, rows, run, upsert

ACTIONS = ["reattempt", "address", "prepaid", "rto"]
LANGS = ["en", "hinglish", "hi", "ta"]
TONES = ["friendly", "formal"]
DEFAULT = {"tone": "friendly", "allowed_actions": ACTIONS, "languages": LANGS, "voice_calls": True}


def validate(cfg: dict) -> dict:
    out = {**DEFAULT, **{k: v for k, v in cfg.items() if k in DEFAULT}}
    if out["tone"] not in TONES:
        raise ValueError("tone must be friendly or formal")
    if not isinstance(out["allowed_actions"], list) or set(out["allowed_actions"]) - set(ACTIONS):
        raise ValueError("unknown action")
    if not isinstance(out["languages"], list) or not out["languages"] or set(out["languages"]) - set(LANGS):
        raise ValueError("choose at least one supported language")
    out["voice_calls"] = bool(out["voice_calls"])
    return out


async def get(brand: str) -> dict:
    r = await one(brand_config.select().where(brand_config.c.brand == brand))
    return {**DEFAULT, **(r["config"] if r else {})}


async def save(brand: str, cfg: dict, user: str) -> dict:
    cfg = validate(cfg)
    q = upsert(brand_config).values(brand=brand, config=cfg, updated=ts(), updated_by=user)
    await run(q.on_conflict_do_update(index_elements=["brand"], set_={"config": cfg, "updated": ts(), "updated_by": user}))
    return cfg


async def all_saved():
    return {r["brand"]: {**DEFAULT, **r["config"]} for r in await rows(brand_config.select())}
