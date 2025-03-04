import asyncio
import uvloop
import time
import orjson
import msgpack
from pathlib import Path
from platformdirs import user_data_dir
from aiofile import async_open
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
from argparse import ArgumentParser
from datetime import datetime, timezone
from asyncio import Lock
from sdk import ReflectorManager
from sdk.validator import Operation
from rich.console import Console
from rich.table import Table
from rich.pretty import Pretty
from rich.panel import Panel
from rich import box


APP_NAME = "railroad"
DEFAULT_DATA_DIR = Path(user_data_dir(APP_NAME))
DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
SESSION_ID = int(time.time())
FILE_FORMAT = "json"
SESSION_CACHE: Optional["Session"] = None
cache_lock = Lock()
console = Console()


@dataclass
class Op:
    kind: str
    params: List[str]
    created_at: str

    @classmethod
    def from_dict(cls, data: dict):
        return cls(
            kind=data["kind"], params=data["params"], created_at=data["created_at"]
        )

    def to_dict(self) -> dict:
        return {"kind": self.kind, "params": self.params, "created_at": self.created_at}


@dataclass
class Player:
    id: str
    operations: List[Op] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict):
        ops = [Op.from_dict(o) for o in data.get("operations", [])]
        return cls(id=data["id"], operations=ops)

    def to_dict(self) -> dict:
        return {"id": self.id, "operations": [o.to_dict() for o in self.operations]}


@dataclass
class Session:
    session: int
    players: List[Player] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict):
        pls = [Player.from_dict(p) for p in data.get("players", [])]
        return cls(session=data["session"], players=pls)

    def to_dict(self) -> dict:
        return {"session": self.session, "players": [p.to_dict() for p in self.players]}


def parse_args():
    parser = ArgumentParser()
    parser.add_argument("--path", default=str(DEFAULT_DATA_DIR))
    parser.add_argument(
        "--file-format", choices=["json", "msgpack"], default=FILE_FORMAT
    )
    parser.add_argument("--session", default=str(SESSION_ID))
    return parser.parse_args()


def get_file_path() -> Path:
    return Path(DEFAULT_DATA_DIR) / f"session_{SESSION_ID}.{FILE_FORMAT}"


def _serialize_data(session: Session):
    s = session.to_dict()
    if FILE_FORMAT == "json":
        return orjson.dumps(s)
    return msgpack.packb(s, use_bin_type=True)


def _deserialize_data(data: bytes) -> Session:
    if not data:
        return Session(session=SESSION_ID)
    if FILE_FORMAT == "json":
        return Session.from_dict(orjson.loads(data))
    return Session.from_dict(msgpack.unpackb(data, raw=False))


async def init_session():
    global SESSION_CACHE
    path = get_file_path()
    if path.exists():
        async with async_open(path, "rb") as r:
            SESSION_CACHE = _deserialize_data(await r.read())
    else:
        SESSION_CACHE = Session(session=SESSION_ID)


async def flush_session():
    global SESSION_CACHE
    assert SESSION_CACHE is not None
    path = get_file_path()
    async with async_open(path, "wb") as w:
        await w.write(_serialize_data(SESSION_CACHE))


async def write_file(item: Tuple[str, Optional[Operation]]):
    global SESSION_CACHE
    msg, op = item
    if not msg or op is None:
        return
    if SESSION_CACHE is None:
        await init_session()
    async with cache_lock:
        assert SESSION_CACHE is not None
        player = next((x for x in SESSION_CACHE.players if x.id == op.id), None)
        if not player:
            player = Player(id=op.id)
            SESSION_CACHE.players.append(player)
        player.operations.append(
            Op(
                kind=op.kind,
                params=op.params,
                created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        )
        await flush_session()


async def run(manager: ReflectorManager):
    try:
        await manager.run()
    except KeyboardInterrupt:
        pass
    finally:
        assert SESSION_CACHE is not None
        console.print(
            Panel.fit(
                Pretty(SESSION_CACHE.to_dict()),
                title="[bold magenta]Session[/bold magenta]", 
                box=box.ASCII2
            )
        )


def main():
    global FILE_FORMAT, DEFAULT_DATA_DIR, SESSION_ID
    args = parse_args()
    FILE_FORMAT = args.file_format
    DEFAULT_DATA_DIR = Path(args.path)
    DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    SESSION_ID = int(args.session)

    table = Table(
        title="[bold yellow]Startup Configuration[/bold yellow]",
        box=box.ASCII2,
        safe_box=True,
        show_lines=True,
    )
    table.add_column("Property", style="bold cyan", justify="left")
    table.add_column("Value")

    table.add_row("Session #", str(SESSION_ID))
    table.add_row("Path", str(get_file_path()))
    table.add_row("Format", FILE_FORMAT)

    console.print(table)

    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
    asyncio.run(init_session())
    m = ReflectorManager(should_validate_messages=True, callback=write_file)
    asyncio.run(run(m))


if __name__ == "__main__":
    main()
