"""Запуск настоящего Uvicorn для одного прогона на выделенном сокете."""

import argparse
import asyncio
import os
from pathlib import Path
import socket
import sys
from threading import Thread

import uvicorn


async def serve(port: int, ready_file: Path, database_name: str):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", port))
        server = uvicorn.Server(uvicorn.Config("main:app", timeout_graceful_shutdown=4))

        def stop_on_parent_exit():
            os.read(sys.stdin.fileno(), 1)
            server.should_exit = True

        Thread(target=stop_on_parent_exit, daemon=True).start()
        task = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started and not task.done():
            await asyncio.sleep(0.05)

        if server.started:
            from database import connection

            active_name = connection.client.get_default_database().name
            if active_name != database_name:
                server.should_exit = True
                await task
                raise RuntimeError("В Uvicorn настроена другая база MongoDB")
            address = f"http://127.0.0.1:{listener.getsockname()[1]}"
            marker = ready_file.with_suffix(".tmp")
            marker.write_text(address, encoding="utf-8")
            marker.replace(ready_file)

        await task
        return 0 if server.started else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("port", type=int)
    parser.add_argument("ready_file", type=Path)
    parser.add_argument("database_name")
    args = parser.parse_args()
    sys.exit(asyncio.run(serve(args.port, args.ready_file, args.database_name)))
