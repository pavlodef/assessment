import asyncio
import argparse
import logging
import xml.etree.ElementTree as ET
import httpx
import random
import re
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Tuple, List, Dict, Any
from dataclasses import dataclass

from src.automation.adb_client import ADBClient
from src.config import Settings

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("Scraper")


class ScreenState(Enum):
    """Enum representing different screen states for TikTok state machine."""

    FEED = "feed"
    PAUSED = "paused"
    POPUP = "popup"
    POSTING = "posting"
    UNKNOWN = "unknown"


@dataclass
class UIElement:
    """Represents a UI element with bounds and attributes."""

    bounds: Tuple[int, int, int, int]
    text: str = ""
    description: str = ""
    resource_id: str = ""
    class_name: str = ""

    @property
    def center(self) -> Tuple[int, int]:
        """Calculate center point of the element."""
        x1, y1, x2, y2 = self.bounds
        return ((x1 + x2) // 2, (y1 + y2) // 2)


class TikTokScraper:
    """Production-grade TikTok automation scraper for Redmi 9 with state machine and adaptive waits."""

    TIKTOK_LOCATORS = {
        "feed_viewpager": "com.zhiliaoapp.musically:id/viewpager",
        "like_button": "com.zhiliaoapp.musically:id/fb4",
        "caption": "com.zhiliaoapp.musically:id/desc",
        "user": "com.zhiliaoapp.musically:id/title",
        "post_create": "com.zhiliaoapp.musically:id/myb",
    }

    def __init__(self, device_id: str, settings: Settings):
        self.device_id = device_id
        self.settings = settings
        self.adb = ADBClient(device_id)
        self.recovery_attempts = 0
        self.current_state = ScreenState.UNKNOWN
        self.session_start_time = datetime.now(timezone.utc)
        logger.info(
            f"[{self.device_id}] TikTok scraper initialized at {self.session_start_time.isoformat()}"
        )

    def _parse_bounds(self, bounds_str: str) -> Tuple[int, int, int, int]:
        """Parse bounds string '[x1,y1][x2,y2]' to tuple."""
        match = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str)
        if match:
            return tuple(map(int, match.groups()))
        raise ValueError(f"Invalid bounds format: {bounds_str}")

    def _calculate_dynamic_center(self, element: UIElement) -> Tuple[int, int]:
        """Helper method to calculate dynamic center coordinates with human-like variation."""
        x, y = element.center

        variation_x = random.randint(-5, 5)
        variation_y = random.randint(-5, 5)

        return (x + variation_x, y + variation_y)

    def _convert_metric_string(self, metric_str: str) -> int:
        """Convert TikTok metric strings (e.g., '10.5K', '1.2M') to integers."""
        if not metric_str:
            return 0

        metric_str = metric_str.strip().upper()

        try:
            if "K" in metric_str:
                return int(float(metric_str.replace("K", "")) * 1000)
            elif "M" in metric_str:
                return int(float(metric_str.replace("M", "")) * 1000000)
            elif "B" in metric_str:
                return int(float(metric_str.replace("B", "")) * 1000000000)
            else:
                return int(float(metric_str))
        except (ValueError, AttributeError):
            logger.warning(
                f"[{self.device_id}] Failed to convert metric: '{metric_str}'"
            )
            return 0

    async def extract_post_data(self) -> Dict[str, Any]:
        """Extract TikTok post data from current screen using resource IDs."""
        await self._pause_trick()
        xml_data = await self.adb.dump_ui()
        elements = self._parse_ui_elements(xml_data)

        post_data = {"caption": "", "user": "", "likes": 0, "platform_id": None}

        for element in elements:
            if element.resource_id == self.TIKTOK_LOCATORS["caption"]:
                post_data["caption"] = element.text
            elif element.resource_id == self.TIKTOK_LOCATORS["user"]:
                post_data["user"] = element.text
            elif element.resource_id == self.TIKTOK_LOCATORS["like_button"]:
                like_count_text = element.description or element.text
                if like_count_text:
                    post_data["likes"] = self._convert_metric_string(like_count_text)

        logger.debug(f"[{self.device_id}] Extracted post data: {post_data}")
        return post_data

    def _parse_ui_elements(self, xml_data: str) -> List[UIElement]:
        """Parse XML dump to extract UI elements with bounds."""
        elements = []
        try:
            root = ET.fromstring(xml_data)
            for node in root.iter("node"):
                bounds_str = node.attrib.get("bounds", "")
                if bounds_str:
                    try:
                        bounds = self._parse_bounds(bounds_str)
                        element = UIElement(
                            bounds=bounds,
                            text=node.attrib.get("text", ""),
                            description=node.attrib.get("content-desc", ""),
                            resource_id=node.attrib.get("resource-id", ""),
                            class_name=node.attrib.get("class", ""),
                        )
                        elements.append(element)
                    except ValueError:
                        continue
        except ET.ParseError as e:
            logger.error(f"XML parsing error: {e}")
        return elements

    async def _pause_trick(self) -> None:
        """PAUSE TRICK: Tap center screen before uiautomator dump to handle 'could not get idle state' errors."""
        width, height = await self.adb.get_screen_size()
        center_x, center_y = width // 2, height // 2
        await self.adb.tap(center_x, center_y)
        await asyncio.sleep(0.1)
        logger.debug(f"[{self.device_id}] Pause trick executed")

    def _detect_screen_state(self, xml_data: str) -> ScreenState:
        """State machine: detect TikTok screen state based on resource IDs."""
        elements = self._parse_ui_elements(xml_data)

        for element in elements:
            if element.resource_id == self.TIKTOK_LOCATORS["feed_viewpager"]:
                return ScreenState.FEED

        for element in elements:
            text_lower = element.text.lower() + " " + element.description.lower()
            if any(
                indicator in text_lower for indicator in self.settings.POPUP_INDICATORS
            ):
                return ScreenState.POPUP

        for element in elements:
            if element.resource_id == self.TIKTOK_LOCATORS["post_create"]:
                return ScreenState.POSTING

        return ScreenState.UNKNOWN

    async def wait_for_element(
        self,
        resource_id: Optional[str] = None,
        text_or_desc_pattern: Optional[str] = None,
        timeout_seconds: Optional[int] = None,
        check_description: bool = True,
    ) -> Optional[UIElement]:
        """Adaptive wait: continuously poll UI until element appears or timeout."""
        timeout = timeout_seconds or self.settings.ELEMENT_TIMEOUT_SECONDS
        start_time = asyncio.get_event_loop().time()

        search_criteria = resource_id or text_or_desc_pattern
        logger.debug(
            f"[{self.device_id}] Waiting for element: '{search_criteria}' (timeout: {timeout}s)"
        )

        while (asyncio.get_event_loop().time() - start_time) < timeout:
            await self._pause_trick()
            xml_data = await self.adb.dump_ui()
            elements = self._parse_ui_elements(xml_data)

            for element in elements:
                if resource_id and element.resource_id == resource_id:
                    logger.debug(
                        f"[{self.device_id}] Found element by resource_id: '{resource_id}'"
                    )
                    return element
                if text_or_desc_pattern:
                    if text_or_desc_pattern.lower() in element.text.lower():
                        logger.debug(
                            f"[{self.device_id}] Found element by text: '{element.text}'"
                        )
                        return element
                    if (
                        check_description
                        and text_or_desc_pattern.lower() in element.description.lower()
                    ):
                        logger.debug(
                            f"[{self.device_id}] Found element by description: '{element.description}'"
                        )
                        return element

            await asyncio.sleep(self.settings.UI_POLL_INTERVAL_SECONDS)

        logger.warning(
            f"[{self.device_id}] Element '{search_criteria}' not found after {timeout} seconds"
        )
        return None

    async def find_element_by_text(
        self, xml_data: str, text: str
    ) -> Optional[UIElement]:
        """Find element by text in current UI dump."""
        elements = self._parse_ui_elements(xml_data)
        for element in elements:
            if (
                text.lower() in element.text.lower()
                or text.lower() in element.description.lower()
            ):
                return element
        return None

    async def _pre_action_hook(self) -> bool:
        """Pre-action hook to detect and dismiss unexpected dialogs."""
        await self._pause_trick()
        xml_data = await self.adb.dump_ui()
        self.current_state = self._detect_screen_state(xml_data)

        if self.current_state == ScreenState.POPUP:
            logger.info(
                f"[{self.device_id}] {datetime.now(timezone.utc).isoformat()} - Detected popup, attempting to dismiss..."
            )
            return await self.dismiss_popup()

        return True

    async def dismiss_popup(self) -> bool:
        """Attempt to dismiss any popup dialogs."""
        xml_data = await self.adb.dump_ui()

        dismiss_texts = [
            "dismiss",
            "cancel",
            "close",
            "x",
            "no thanks",
            "later",
            "not now",
        ]
        for dismiss_text in dismiss_texts:
            element = await self.find_element_by_text(xml_data, dismiss_text)
            if element:
                x, y = self._calculate_dynamic_center(element)
                await self.adb.tap(x, y)
                logger.info(f"Dismissed popup with '{dismiss_text}' button")

                start_time = asyncio.get_event_loop().time()
                timeout = 3.0
                while (asyncio.get_event_loop().time() - start_time) < timeout:
                    xml_check = await self.adb.dump_ui()
                    if self._detect_screen_state(xml_check) != ScreenState.POPUP:
                        logger.debug("Popup dismissed successfully")
                        return True
                    await asyncio.sleep(0.3)

                return True

        return False

    async def recover_from_error(self) -> bool:
        """Fallback recovery: force-stop and relaunch app."""
        if self.recovery_attempts >= self.settings.MAX_RECOVERY_ATTEMPTS:
            logger.error("Max recovery attempts reached")
            return False

        self.recovery_attempts += 1
        logger.info(
            f"Recovery attempt {self.recovery_attempts}/{self.settings.MAX_RECOVERY_ATTEMPTS}"
        )

        try:
            await self.adb._run_command(
                "shell", "am", "force-stop", self.settings.TARGET_PACKAGE
            )
            await asyncio.sleep(self.settings.FORCE_STOP_TIMEOUT_SECONDS)

            await self.adb._run_command(
                "shell",
                "monkey",
                "-p",
                self.settings.TARGET_PACKAGE,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            )
            await asyncio.sleep(self.settings.APP_LAUNCH_WAIT_SECONDS)

            xml_data = await self.adb.dump_ui()
            self.current_state = self._detect_screen_state(xml_data)

            if self.current_state != ScreenState.UNKNOWN:
                self.recovery_attempts = 0
                logger.info("Recovery successful")
                return True

        except Exception as e:
            logger.error(f"Recovery failed: {e}")

        return False

    async def scroll_feed_human_like(self) -> None:
        """Scroll feed with variable, human-like speeds."""
        width, height = await self.adb.get_screen_size()
        center_x = width // 2

        min_distance = int(height * self.settings.MIN_SCROLL_DISTANCE_RATIO)
        max_distance = int(height * self.settings.MAX_SCROLL_DISTANCE_RATIO)
        scroll_distance = random.randint(min_distance, max_distance)

        base_speed = random.randint(
            self.settings.MIN_SCROLL_SPEED_MS, self.settings.MAX_SCROLL_SPEED_MS
        )
        variation = int(base_speed * self.settings.HUMAN_SCROLL_VARIATION)
        scroll_speed = base_speed + random.randint(-variation, variation)

        start_y = height - 200
        end_y = start_y - scroll_distance

        await self.adb.swipe(center_x, start_y, center_x, end_y, scroll_speed)
        logger.debug(f"Scrolled {scroll_distance}px at {scroll_speed}ms")

        wait_time = random.uniform(
            self.settings.MIN_WAIT_TIME_SECONDS, self.settings.MAX_WAIT_TIME_SECONDS
        )
        await asyncio.sleep(wait_time)

    async def like_post(self) -> bool:
        """Detect and like a TikTok post with verification using resource ID."""
        await self._pause_trick()
        xml_data = await self.adb.dump_ui()
        elements = self._parse_ui_elements(xml_data)

        like_element = None
        for element in elements:
            if element.resource_id == self.TIKTOK_LOCATORS["like_button"]:
                like_element = element
                break

        if not like_element:
            logger.warning(f"[{self.device_id}] Like button not found")
            return False

        original_desc = like_element.description

        tap_delay = (
            random.randint(
                self.settings.HUMAN_TAP_DELAY_MIN_MS,
                self.settings.HUMAN_TAP_DELAY_MAX_MS,
            )
            / 1000
        )
        await asyncio.sleep(tap_delay)

        x, y = self._calculate_dynamic_center(like_element)
        await self.adb.tap(x, y)
        logger.info(
            f"[{self.device_id}] {datetime.now(timezone.utc).isoformat()} - Tapped like button at ({x}, {y})"
        )

        start_time = asyncio.get_event_loop().time()
        timeout = 2.0
        while (asyncio.get_event_loop().time() - start_time) < timeout:
            await self._pause_trick()
            xml_data_after = await self.adb.dump_ui()
            elements_after = self._parse_ui_elements(xml_data_after)

            for element in elements_after:
                if element.resource_id == self.TIKTOK_LOCATORS["like_button"]:
                    if element.description != original_desc:
                        logger.info(
                            f"[{self.device_id}] Like verified - content-desc changed from '{original_desc}' to '{element.description}'"
                        )
                        return True

            await asyncio.sleep(0.2)

        logger.warning(f"[{self.device_id}] Like verification timed out")
        return False

    async def navigate_to_upload(self) -> bool:
        """Navigate to TikTok upload flow using resource ID."""
        create_element = await self.wait_for_element(
            resource_id=self.TIKTOK_LOCATORS["post_create"], timeout_seconds=5
        )

        if create_element:
            x, y = self._calculate_dynamic_center(create_element)
            await self.adb.tap(x, y)
            logger.info(
                f"[{self.device_id}] {datetime.now(timezone.utc).isoformat()} - Navigated to upload flow"
            )

            start_time = asyncio.get_event_loop().time()
            timeout = 5.0
            while (asyncio.get_event_loop().time() - start_time) < timeout:
                await self._pause_trick()
                xml_check = await self.adb.dump_ui()
                if self._detect_screen_state(xml_check) == ScreenState.POSTING:
                    logger.debug(f"[{self.device_id}] Upload screen loaded")
                    return True
                await asyncio.sleep(0.3)

            logger.warning(f"[{self.device_id}] Upload screen did not load in time")
            return False

        return False

    async def select_media_from_gallery(self) -> bool:
        """Select the first media item from gallery."""
        xml_data = await self.adb.dump_ui()
        elements = self._parse_ui_elements(xml_data)

        gallery_elements = [e for e in elements if "image" in e.class_name.lower()]
        if gallery_elements:
            x, y = self._calculate_dynamic_center(gallery_elements[0])
            await self.adb.tap(x, y)
            logger.info("Selected media from gallery")

            await asyncio.sleep(random.uniform(0.5, 1.0))
            return True

        return False

    async def input_caption(self, caption_text: str) -> bool:
        """Input caption text."""
        caption_element = await self.wait_for_element("caption", timeout_seconds=5)
        if not caption_element:
            caption_element = await self.wait_for_element(
                "add a caption", timeout_seconds=5
            )

        if caption_element:
            x, y = self._calculate_dynamic_center(caption_element)
            await self.adb.tap(x, y)
            await asyncio.sleep(random.uniform(0.3, 0.6))

            caption_safe = caption_text.replace(" ", "%s")
            await self.adb._run_command("shell", "input", "text", caption_safe)
            logger.info(f"Input caption: '{caption_text}'")
            await asyncio.sleep(random.uniform(0.5, 1.0))
            return True

        return False

    async def submit_post(self) -> bool:
        """Submit the post."""
        submit_texts = ["submit", "post", "share", "next", "done"]

        for submit_text in submit_texts:
            submit_element = await self.wait_for_element(submit_text, timeout_seconds=3)
            if submit_element:
                x, y = self._calculate_dynamic_center(submit_element)
                await self.adb.tap(x, y)
                logger.info(f"Clicked {submit_text} button")

                start_time = asyncio.get_event_loop().time()
                timeout = 5.0
                while (asyncio.get_event_loop().time() - start_time) < timeout:
                    xml_check = await self.adb.dump_ui()
                    current_state = self._detect_screen_state(xml_check)
                    if current_state == ScreenState.FEED:
                        logger.info("Post submitted, returned to feed")
                        return True
                    await asyncio.sleep(0.4)

                logger.warning("Post submission verification timed out")
                return True

        return False

    async def run_scroll_and_like_sequence(
        self, max_interactions: int
    ) -> Dict[str, Any]:
        """Execute TikTok scroll and like sequence with metrics extraction."""
        results = {
            "interactions": 0,
            "likes": 0,
            "errors": 0,
            "total_likes_seen": 0,
            "start_time": datetime.now(timezone.utc).isoformat(),
        }

        logger.info(
            f"[{self.device_id}] Starting scroll & like sequence with {max_interactions} interactions"
        )

        for i in range(max_interactions):
            try:
                logger.info(
                    f"[{self.device_id}] Scroll & Like iteration {i + 1}/{max_interactions}"
                )

                if not await self._pre_action_hook():
                    continue

                if self.current_state != ScreenState.FEED:
                    logger.warning(
                        f"[{self.device_id}] Not on feed screen, current state: {self.current_state}"
                    )
                    if not await self.recover_from_error():
                        break
                    continue

                post_data = await self.extract_post_data()
                results["total_likes_seen"] += post_data.get("likes", 0)

                await self.scroll_feed_human_like()
                results["interactions"] += 1

                if await self.like_post():
                    results["likes"] += 1

            except Exception as e:
                logger.error(f"[{self.device_id}] Error in scroll & like sequence: {e}")
                results["errors"] += 1

                if not await self.recover_from_error():
                    break

        results["end_time"] = datetime.now(timezone.utc).isoformat()
        logger.info(f"[{self.device_id}] Scroll & like sequence completed: {results}")
        return results

    async def run_post_sequence(
        self, caption_text: str = "Automated post caption"
    ) -> Dict[str, Any]:
        """Execute complete post upload sequence."""
        results = {
            "success": False,
            "steps_completed": [],
            "errors": [],
            "start_time": datetime.now(timezone.utc).isoformat(),
        }

        try:
            if await self.navigate_to_upload():
                results["steps_completed"].append("navigate_to_upload")
            else:
                results["errors"].append("Failed to navigate to upload")
                return results

            if await self.select_media_from_gallery():
                results["steps_completed"].append("select_media")
            else:
                results["errors"].append("Failed to select media")
                return results

            if await self.input_caption(caption_text):
                results["steps_completed"].append("input_caption")
            else:
                results["errors"].append("Failed to input caption")
                return results

            if await self.submit_post():
                results["steps_completed"].append("submit_post")
                results["success"] = True
            else:
                results["errors"].append("Failed to submit post")

        except Exception as e:
            logger.error(f"[{self.device_id}] API Error: {e}")
            results["errors"].append(f"Exception: {e}")

        results["end_time"] = datetime.now(timezone.utc).isoformat()
        return results

    async def send_metrics_to_api(
        self, metrics: Dict[str, Any], post_data: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Send metrics to the FastAPI endpoint with TikTok-specific data."""
        try:
            payload = {
                "platform": "tiktok",
                "account_id": post_data.get("user", f"device_{self.device_id}")
                if post_data
                else f"device_{self.device_id}",
                "post_id": post_data.get(
                    "platform_id", f"post_{random.randint(1000, 9999)}"
                )
                if post_data
                else f"post_{random.randint(1000, 9999)}",
                "metrics": metrics,
                "scraped_at": datetime.now(timezone.utc).isoformat(),
            }

            async with httpx.AsyncClient() as client:
                response = await client.post(self.settings.API_URL, json=payload)
                response.raise_for_status()
                logger.info(
                    f"[{self.device_id}] {datetime.now(timezone.utc).isoformat()} - Metrics successfully sent to API"
                )
                return True

        except Exception as e:
            logger.error(f"[{self.device_id}] API Error: {e}")
            return False

    async def run(
        self, mode: str = "scroll_like", max_interactions: Optional[int] = None
    ) -> Dict[str, Any]:
        """Main execution method for TikTok automation with different operation modes."""
        logger.info(
            f"[{self.device_id}] Starting TikTok Automation on device: {self.device_id} at {datetime.now(timezone.utc).isoformat()}"
        )

        max_interactions = max_interactions or self.settings.MAX_INTERACTIONS
        session_results = {
            "mode": mode,
            "device_id": self.device_id,
            "start_time": datetime.now(timezone.utc).isoformat(),
            "success": False,
        }

        try:
            if mode == "scroll_like":
                results = await self.run_scroll_and_like_sequence(max_interactions)
                session_results.update(results)

                post_data = await self.extract_post_data()
                await self.send_metrics_to_api(
                    {
                        "interactions": results["interactions"],
                        "likes": results["likes"],
                        "errors": results["errors"],
                        "total_likes_seen": results.get("total_likes_seen", 0),
                    },
                    post_data,
                )

            elif mode == "post_upload":
                results = await self.run_post_sequence()
                session_results.update(results)

                if results["success"]:
                    await self.send_metrics_to_api(
                        {
                            "posts_uploaded": 1,
                            "steps_completed": len(results["steps_completed"]),
                        }
                    )

            session_results["success"] = True
            logger.info(
                f"[{self.device_id}] Automation session completed successfully at {datetime.now(timezone.utc).isoformat()}"
            )

        except Exception as e:
            logger.error(f"[{self.device_id}] Session failed: {e}")
            session_results["error"] = str(e)

        finally:
            session_results["end_time"] = datetime.now(timezone.utc).isoformat()

        return session_results


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Production-grade ADB Automation Scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scraper.py --device-id IZZPGUCQJVSCLB5P --mode scroll_like --max-interactions 5
  python scraper.py --device-id emulator-5554 --mode post_upload
        """,
    )

    parser.add_argument(
        "--device-id",
        type=str,
        required=True,
        help="Android device ID (use 'adb devices' to list available devices)",
    )

    parser.add_argument(
        "--mode",
        type=str,
        choices=["scroll_like", "post_upload"],
        default="scroll_like",
        help="Automation mode (default: scroll_like)",
    )

    parser.add_argument(
        "--max-interactions",
        type=int,
        help=f"Maximum number of interactions (default: {Settings().MAX_INTERACTIONS})",
    )

    parser.add_argument(
        "--log-level",
        type=str,
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="INFO",
        help="Logging level (default: INFO)",
    )

    return parser.parse_args()


async def main():
    """Main entry point with CLI argument parsing for TikTok automation."""
    args = parse_arguments()

    logging.getLogger("Scraper").setLevel(getattr(logging, args.log_level))

    settings = Settings()

    scraper = TikTokScraper(device_id=args.device_id, settings=settings)

    results = await scraper.run(mode=args.mode, max_interactions=args.max_interactions)

    logger.info("\n" + "=" * 60)
    logger.info("AUTOMATION SESSION RESULTS")
    logger.info("=" * 60)
    logger.info(f"Device ID: {results['device_id']}")
    logger.info(f"Mode: {results['mode']}")
    logger.info(f"Success: {results['success']}")
    logger.info(f"Start Time: {results['start_time']}")
    logger.info(f"End Time: {results.get('end_time', 'N/A')}")

    if args.mode == "scroll_like":
        logger.info(f"Interactions: {results.get('interactions', 0)}")
        logger.info(f"Likes: {results.get('likes', 0)}")
        logger.info(f"Errors: {results.get('errors', 0)}")
    elif args.mode == "post_upload":
        logger.info(f"Steps Completed: {results.get('steps_completed', [])}")
        logger.info(f"Errors: {results.get('errors', [])}")

    if "error" in results:
        logger.error(f"Error: {results['error']}")

    logger.info("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
