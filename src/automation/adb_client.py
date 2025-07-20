import asyncio
import logging
from typing import Optional, Tuple

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ADBClient:
    def __init__(self, device_id: Optional[str] = None):
        self.device_id = device_id
        self.base_cmd = ["adb"]
        if self.device_id:
            self.base_cmd.extend(["-s", self.device_id])

    async def _run_command(self, *args: str) -> str:
        cmd = self.base_cmd + list(args)
        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            error_msg = stderr.decode().strip()
            raise RuntimeError(f"ADB command failed: {error_msg}")
        return stdout.decode().strip()

    async def tap(self, x: int, y: int) -> None:
        await self._run_command("shell", "input", "tap", str(x), str(y))

    async def swipe(
        self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 500
    ) -> None:
        await self._run_command(
            "shell",
            "input",
            "swipe",
            str(x1),
            str(y1),
            str(x2),
            str(y2),
            str(duration_ms),
        )

    async def get_screen_size(self) -> Tuple[int, int]:
        output = await self._run_command("shell", "wm", "size")
        try:
            size_str = output.split("Physical size: ")[1].strip()
            width, height = map(int, size_str.split("x"))
            return width, height
        except Exception as e:
            raise ValueError("Could not determine screen size") from e

    async def dump_ui(self) -> str:
        await self._run_command(
            "shell", "uiautomator", "dump", "/data/local/tmp/window_dump.xml"
        )
        return await self._run_command(
            "shell", "cat", "/data/local/tmp/window_dump.xml"
        )
