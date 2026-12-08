"""Relay MCP stdio across a permissioned Unix socket on the same host."""
import asyncio
import os
from pathlib import Path
import socket
import stat
import sys
from threading import Thread


def connect(path: str) -> None:
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(path)

        def send():
            try:
                while chunk := os.read(0, 65536):
                    connection.sendall(chunk)
                connection.shutdown(socket.SHUT_WR)
            except OSError:
                pass

        Thread(target=send, daemon=True).start()
        while chunk := connection.recv(65536):
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()


def clear_stale_socket(path: Path) -> None:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return
    if metadata.st_uid != os.getuid() or not stat.S_ISSOCK(metadata.st_mode):
        raise ValueError("The MCP socket path is occupied.")
    with socket.socket(socket.AF_UNIX) as probe:
        try:
            probe.connect(str(path))
        except ConnectionRefusedError:
            path.unlink()
        else:
            raise ValueError("The MCP relay is already listening.")


async def serve(path: Path) -> None:
    listeners = set()
    clear_stale_socket(path)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o660)
        listener.listen(8)
        listener.setblocking(False)
        try:
            while True:
                connection, _ = await asyncio.get_running_loop().sock_accept(listener)
                with connection:
                    if len(listeners) >= 8:
                        continue
                    connection.setblocking(True)
                    process = await asyncio.create_subprocess_exec(
                        sys.executable, "-m", "ops.mcp_server", stdin=connection, stdout=connection,
                        stderr=asyncio.subprocess.DEVNULL,
                    )
                    task = asyncio.create_task(process.wait())
                    listeners.add(task)
                    task.add_done_callback(listeners.discard)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"serve", "connect"}:
        sys.exit("Usage: python -m ops.mcp_bridge {serve|connect} SOCKET")
    if sys.argv[1] == "connect":
        connect(sys.argv[2])
    else:
        asyncio.run(serve(Path(sys.argv[2])))
