"""Mostra o que cada app publica no Windows (SMTC). Rode com a música tocando."""
import asyncio

from winsdk.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as Manager,
)

FIELDS = (
    "title",
    "artist",
    "album_title",
    "album_artist",
    "subtitle",
    "track_number",
    "album_track_count",
)


async def main() -> None:
    mgr = await Manager.request_async()
    sessions = list(mgr.get_sessions())
    if not sessions:
        print("Nenhuma sessão de mídia encontrada. Dê play na música e rode de novo.")
    for s in sessions:
        props = await s.try_get_media_properties_async()
        print(s.source_app_user_model_id)
        for name in FIELDS:
            print(f"   {name} = {getattr(props, name, None)!r}")


asyncio.run(main())
