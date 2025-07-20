import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
import argparse

from src.automation.scraper import TikTokScraper, ScreenState, UIElement, parse_arguments
from src.config import Settings


@pytest.fixture
def mock_settings():
    """Create mock settings for testing."""
    return Settings(
        API_URL="http://test.com/api",
        TARGET_PACKAGE="com.test.app",
        MIN_SCROLL_SPEED_MS=300,
        MAX_SCROLL_SPEED_MS=800,
        MIN_SCROLL_DISTANCE_RATIO=0.3,
        MAX_SCROLL_DISTANCE_RATIO=0.5,
        MIN_WAIT_TIME_SECONDS=1.0,
        MAX_WAIT_TIME_SECONDS=3.0,
        ELEMENT_TIMEOUT_SECONDS=10,
        UI_POLL_INTERVAL_SECONDS=0.5,
        MAX_INTERACTIONS=5,
        MAX_RECOVERY_ATTEMPTS=3,
        FORCE_STOP_TIMEOUT_SECONDS=5,
        APP_LAUNCH_WAIT_SECONDS=4.0,
        POPUP_INDICATORS=["rate", "update", "allow", "deny"],
        FEED_INDICATORS=["like", "comment", "share"],
        UPLOAD_INDICATORS=["upload", "post", "caption"],
        HUMAN_SCROLL_VARIATION=0.2,
        HUMAN_TAP_DELAY_MIN_MS=100,
        HUMAN_TAP_DELAY_MAX_MS=300
    )


@pytest.fixture
def mock_adb_client():
    """Create mock ADB client."""
    mock = AsyncMock()
    mock.get_screen_size.return_value = (1080, 1920)
    mock.dump_ui.return_value = "<hierarchy></hierarchy>"
    mock.tap.return_value = None
    mock.swipe.return_value = None
    mock._run_command.return_value = ""
    return mock


@pytest.fixture
def scraper(mock_settings, mock_adb_client):
    """Create TikTok scraper instance with mocked dependencies."""
    scraper = TikTokScraper(device_id="test_device", settings=mock_settings)
    scraper.adb = mock_adb_client
    return scraper


@pytest.fixture
def sample_xml_feed():
    """Sample XML representing TikTok feed screen."""
    return """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
    <hierarchy>
        <node bounds="[0,0][1080,1920]" text="" content-desc="Feed">
            <node bounds="[0,0][1080,1920]" resource-id="com.zhiliaoapp.musically:id/viewpager" class="androidx.viewpager.widget.ViewPager"/>
            <node bounds="[50,1700][200,1800]" text="" content-desc="12.5K" resource-id="com.zhiliaoapp.musically:id/fb4" class="android.widget.ImageView"/>
            <node bounds="[100,500][980,600]" text="@testuser" resource-id="com.zhiliaoapp.musically:id/title" class="android.widget.TextView"/>
            <node bounds="[100,650][980,750]" text="Test caption" resource-id="com.zhiliaoapp.musically:id/desc" class="android.widget.TextView"/>
        </node>
    </hierarchy>"""


@pytest.fixture
def sample_xml_popup():
    """Sample XML representing popup screen."""
    return """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
    <hierarchy>
        <node bounds="[100,500][980,1200]" text="Rate Us!" content-desc="Rate App Dialog" resource-id="rate_dialog" class="android.widget.Dialog">
            <node bounds="[150,1100][300,1150]" text="Dismiss" content-desc="Dismiss Button" resource-id="dismiss_btn" class="android.widget.Button"/>
            <node bounds="[780,1100][930,1150]" text="Rate" content-desc="Rate Button" resource-id="rate_btn" class="android.widget.Button"/>
        </node>
    </hierarchy>"""


@pytest.fixture
def sample_xml_posting():
    """Sample XML representing TikTok posting screen."""
    return """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
    <hierarchy>
        <node bounds="[0,0][1080,1920]" text="New Post" content-desc="Upload Screen">
            <node bounds="[100,300][980,600]" text="" content-desc="Gallery Item 1" resource-id="gallery_item_1" class="android.widget.ImageView"/>
            <node bounds="[100,650][980,700]" text="Add a caption..." content-desc="Caption Input" resource-id="caption_input" class="android.widget.EditText"/>
            <node bounds="[780,1500][980,1600]" text="Next" content-desc="Next Button" resource-id="com.zhiliaoapp.musically:id/myb" class="android.widget.Button"/>
        </node>
    </hierarchy>"""


class TestUIElement:
    """Test UIElement dataclass."""
    
    def test_center_calculation(self):
        """Test center point calculation."""
        element = UIElement(bounds=(100, 200, 300, 400))
        assert element.center == (200, 300)
    
    def test_bounds_parsing(self, scraper):
        """Test bounds string parsing."""
        result = scraper._parse_bounds("[100,200][300,400]")
        assert result == (100, 200, 300, 400)
        
        with pytest.raises(ValueError):
            scraper._parse_bounds("invalid")


class TestDynamicBoundsCalculation:
    """Test dynamic bounds calculation with human-like variation."""
    
    def test_calculate_dynamic_center(self, scraper):
        """Test dynamic center calculation with variation."""
        element = UIElement(bounds=(100, 200, 300, 400))
        center = scraper._calculate_dynamic_center(element)
        
        original_center = (200, 300)
        assert abs(center[0] - original_center[0]) <= 5
        assert abs(center[1] - original_center[1]) <= 5


class TestScreenStateDetection:
    """Test TikTok screen state detection logic."""
    
    def test_detect_feed_state(self, scraper, sample_xml_feed):
        """Test detection of TikTok feed screen using viewpager resource ID."""
        state = scraper._detect_screen_state(sample_xml_feed)
        assert state == ScreenState.FEED
    
    def test_detect_popup_state(self, scraper, sample_xml_popup):
        """Test detection of popup screen."""
        state = scraper._detect_screen_state(sample_xml_popup)
        assert state == ScreenState.POPUP
    
    def test_detect_posting_state(self, scraper, sample_xml_posting):
        """Test detection of TikTok posting screen using myb resource ID."""
        state = scraper._detect_screen_state(sample_xml_posting)
        assert state == ScreenState.POSTING
    
    def test_detect_unknown_state(self, scraper):
        """Test detection of unknown screen."""
        xml_empty = "<hierarchy><node text=''></node></hierarchy>"
        state = scraper._detect_screen_state(xml_empty)
        assert state == ScreenState.UNKNOWN


class TestUIElementParsing:
    """Test UI element parsing from XML."""
    
    def test_parse_ui_elements(self, scraper, sample_xml_feed):
        """Test parsing UI elements from TikTok XML."""
        elements = scraper._parse_ui_elements(sample_xml_feed)
        
        assert len(elements) >= 3
        
        like_btn = next((e for e in elements if e.resource_id == "com.zhiliaoapp.musically:id/fb4"), None)
        assert like_btn is not None
        assert like_btn.bounds == (50, 1700, 200, 1800)
        assert like_btn.center == (125, 1750)
    
    def test_parse_xml_error_handling(self, scraper):
        """Test handling of malformed XML."""
        malformed_xml = "<invalid><node>"
        elements = scraper._parse_ui_elements(malformed_xml)
        assert elements == []


class TestAdaptiveWaits:
    """Test adaptive wait functionality."""
    
    @pytest.mark.asyncio
    async def test_wait_for_element_success(self, scraper, sample_xml_feed):
        """Test successful element wait with TikTok resource ID."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        with patch('asyncio.sleep', AsyncMock()):
            element = await scraper.wait_for_element(resource_id="com.zhiliaoapp.musically:id/fb4", timeout_seconds=1)
        
        assert element is not None
        assert element.resource_id == "com.zhiliaoapp.musically:id/fb4"
    
    @pytest.mark.asyncio
    async def test_wait_for_element_timeout(self, scraper):
        """Test element wait timeout."""
        scraper.adb.dump_ui.return_value = "<hierarchy><node text='Other'></node></hierarchy>"
        
        element = await scraper.wait_for_element("Like", timeout_seconds=1)
        
        assert element is None
    
    @pytest.mark.asyncio
    async def test_wait_for_element_description(self, scraper, sample_xml_feed):
        """Test waiting for element by text pattern."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        with patch('asyncio.sleep', AsyncMock()):
            element = await scraper.wait_for_element(text_or_desc_pattern="testuser", timeout_seconds=1)
        
        assert element is not None
        assert "testuser" in element.text


class TestPopupHandling:
    """Test popup handling functionality."""
    
    @pytest.mark.asyncio
    async def test_pre_action_hook_detects_popup(self, scraper, sample_xml_popup):
        """Test pre-action hook detects popup."""
        scraper.adb.dump_ui.return_value = sample_xml_popup
        
        with patch.object(scraper, 'dismiss_popup', new=AsyncMock(return_value=True)):
            result = await scraper._pre_action_hook()
        
        assert result is True
        assert scraper.current_state == ScreenState.POPUP
    
    @pytest.mark.asyncio
    async def test_dismiss_popup_success(self, scraper, sample_xml_popup):
        """Test successful popup dismissal."""
        scraper.adb.dump_ui.return_value = sample_xml_popup
        
        result = await scraper.dismiss_popup()
        
        assert result is True
        scraper.adb.tap.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_dismiss_popup_not_found(self, scraper, sample_xml_feed):
        """Test popup dismissal when no popup present."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        result = await scraper.dismiss_popup()
        
        assert result is False
        scraper.adb.tap.assert_not_called()


class TestErrorRecovery:
    """Test error recovery mechanisms."""
    
    @pytest.mark.asyncio
    async def test_successful_recovery(self, scraper, sample_xml_feed):
        """Test successful error recovery."""
        scraper.recovery_attempts = 1
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        with patch('asyncio.sleep', AsyncMock()):
            result = await scraper.recover_from_error()
        
        assert result is True
        assert scraper.recovery_attempts == 0
        scraper.adb._run_command.assert_called()
    
    @pytest.mark.asyncio
    async def test_max_recovery_attempts(self, scraper):
        """Test recovery limit."""
        scraper.recovery_attempts = 3
        
        result = await scraper.recover_from_error()
        
        assert result is False
    
    @pytest.mark.asyncio
    async def test_recovery_failure(self, scraper):
        """Test recovery failure with exception."""
        scraper.recovery_attempts = 1
        scraper.adb._run_command.side_effect = Exception("ADB Error")
        
        result = await scraper.recover_from_error()
        
        assert result is False


class TestScrollAndLike:
    """Test scroll and like functionality."""
    
    @pytest.mark.asyncio
    async def test_human_like_scroll(self, scraper):
        """Test human-like scrolling behavior."""
        with patch('random.randint', side_effect=[500, 40, 400]), \
             patch('random.uniform', return_value=2.0), \
             patch('asyncio.sleep', AsyncMock()):
            
            await scraper.scroll_feed_human_like()
        
        scraper.adb.swipe.assert_called_once()
        scraper.adb.get_screen_size.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_like_post_success(self, scraper, sample_xml_feed):
        """Test successful TikTok post liking with content-desc verification."""
        scraper.adb.dump_ui.side_effect = [
            sample_xml_feed,
            sample_xml_feed,
            sample_xml_feed.replace('content-desc="12.5K"', 'content-desc="12.6K"')
        ]
        
        with patch('asyncio.sleep', AsyncMock()):
            result = await scraper.like_post()
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_like_post_no_button(self, scraper):
        """Test like post when no like button found."""
        xml_no_like = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy><node text='Other'></node></hierarchy>"""
        scraper.adb.dump_ui.side_effect = [xml_no_like, xml_no_like]
        
        with patch('asyncio.sleep', AsyncMock()):
            result = await scraper.like_post()
        
        assert result is False


class TestPostSequence:
    """Test post upload sequence."""
    
    @pytest.mark.asyncio
    async def test_navigate_to_upload_success(self, scraper, sample_xml_posting):
        """Test successful navigation to TikTok upload."""
        scraper.adb.dump_ui.return_value = sample_xml_posting
        
        with patch.object(scraper, 'wait_for_element', new=AsyncMock()) as mock_wait:
            mock_element = UIElement(bounds=(780, 1500, 980, 1600), resource_id="com.zhiliaoapp.musically:id/myb")
            mock_wait.return_value = mock_element
            
            with patch('asyncio.sleep', AsyncMock()):
                result = await scraper.navigate_to_upload()
        
        assert result is True
    
    @pytest.mark.asyncio
    async def test_select_media_success(self, scraper, sample_xml_posting):
        """Test successful media selection."""
        scraper.adb.dump_ui.return_value = sample_xml_posting
        
        with patch('asyncio.sleep', AsyncMock()):
            result = await scraper.select_media_from_gallery()
        
        assert result is True
        scraper.adb.tap.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_input_caption_success(self, scraper, sample_xml_posting):
        """Test successful caption input."""
        scraper.adb.dump_ui.return_value = sample_xml_posting
        
        with patch.object(scraper, 'wait_for_element', new=AsyncMock()) as mock_wait:
            mock_element = UIElement(bounds=(100, 650, 980, 700), text="Add a caption...")
            mock_wait.return_value = mock_element
            
            with patch('asyncio.sleep', AsyncMock()):
                result = await scraper.input_caption("Test caption")
        
        assert result is True
        scraper.adb.tap.assert_called_once()
        scraper.adb._run_command.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_submit_post_success(self, scraper, sample_xml_feed):
        """Test successful post submission."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        with patch.object(scraper, 'wait_for_element', new=AsyncMock()) as mock_wait:
            mock_element = UIElement(bounds=(780, 1500, 980, 1600), text="Next")
            mock_wait.return_value = mock_element
            
            with patch('asyncio.sleep', AsyncMock()):
                result = await scraper.submit_post()
        
        assert result is True
        scraper.adb.tap.assert_called_once()


class TestScrollAndLikeSequence:
    """Test complete scroll and like sequence."""
    
    @pytest.mark.asyncio
    async def test_scroll_like_sequence_success(self, scraper, sample_xml_feed):
        """Test successful TikTok scroll and like sequence."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        scraper.current_state = ScreenState.FEED
        
        async def mock_pre_action():
            scraper.current_state = ScreenState.FEED
            return True
        
        with patch.object(scraper, '_pre_action_hook', new=AsyncMock(side_effect=mock_pre_action)), \
             patch.object(scraper, 'extract_post_data', new=AsyncMock(return_value={"likes": 12500})), \
             patch.object(scraper, 'scroll_feed_human_like', new=AsyncMock()), \
             patch.object(scraper, 'like_post', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'send_metrics_to_api', new=AsyncMock(return_value=True)):
            
            results = await scraper.run_scroll_and_like_sequence(3)
        
        assert results["interactions"] == 3
        assert results["likes"] == 3
        assert results["errors"] == 0
    
    @pytest.mark.asyncio
    async def test_scroll_like_sequence_with_popup(self, scraper, sample_xml_popup, sample_xml_feed):
        """Test TikTok scroll and like sequence with popup handling."""
        scraper.current_state = ScreenState.FEED
        
        async def mock_pre_action():
            scraper.current_state = ScreenState.FEED
            return True
        
        with patch.object(scraper, '_pre_action_hook', new=AsyncMock(side_effect=mock_pre_action)), \
             patch.object(scraper, 'extract_post_data', new=AsyncMock(return_value={"likes": 12500})), \
             patch.object(scraper, 'scroll_feed_human_like', new=AsyncMock()), \
             patch.object(scraper, 'like_post', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'send_metrics_to_api', new=AsyncMock(return_value=True)):
            
            results = await scraper.run_scroll_and_like_sequence(3)
        
        assert results["interactions"] == 3
        assert results["likes"] == 3


class TestPostUploadSequence:
    """Test complete post upload sequence."""
    
    @pytest.mark.asyncio
    async def test_post_sequence_success(self, scraper):
        """Test successful post upload sequence."""
        with patch.object(scraper, 'navigate_to_upload', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'select_media_from_gallery', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'input_caption', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'submit_post', new=AsyncMock(return_value=True)), \
             patch.object(scraper, 'send_metrics_to_api', new=AsyncMock(return_value=True)):
            
            results = await scraper.run_post_sequence("Test caption")
        
        assert results["success"] is True
        assert len(results["steps_completed"]) == 4
        assert len(results["errors"]) == 0
    
    @pytest.mark.asyncio
    async def test_post_sequence_failure(self, scraper):
        """Test post upload sequence failure."""
        with patch.object(scraper, 'navigate_to_upload', new=AsyncMock(return_value=False)):
            results = await scraper.run_post_sequence("Test caption")
        
        assert results["success"] is False
        assert len(results["steps_completed"]) == 0
        assert len(results["errors"]) == 1


class TestMainExecution:
    """Test main execution methods."""
    
    @pytest.mark.asyncio
    async def test_run_scroll_like_mode(self, scraper):
        """Test main run method in scroll_like mode."""
        mock_results = {
            "interactions": 5,
            "likes": 3,
            "errors": 0,
            "start_time": datetime.now(timezone.utc).isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat()
        }
        
        with patch.object(scraper, 'run_scroll_and_like_sequence', new=AsyncMock(return_value=mock_results)), \
             patch.object(scraper, 'send_metrics_to_api', new=AsyncMock(return_value=True)):
            
            results = await scraper.run(mode="scroll_like", max_interactions=5)
        
        assert results["mode"] == "scroll_like"
        assert results["success"] is True
        assert results["interactions"] == 5
    
    @pytest.mark.asyncio
    async def test_run_post_upload_mode(self, scraper):
        """Test main run method in post_upload mode."""
        mock_results = {
            "success": True,
            "steps_completed": ["navigate_to_upload", "select_media", "input_caption", "submit_post"],
            "errors": [],
            "start_time": datetime.now(timezone.utc).isoformat(),
            "end_time": datetime.now(timezone.utc).isoformat()
        }
        
        with patch.object(scraper, 'run_post_sequence', new=AsyncMock(return_value=mock_results)), \
             patch.object(scraper, 'send_metrics_to_api', new=AsyncMock(return_value=True)):
            
            results = await scraper.run(mode="post_upload")
        
        assert results["mode"] == "post_upload"
        assert results["success"] is True
    
    @pytest.mark.asyncio
    async def test_run_with_exception(self, scraper):
        """Test main run method with exception."""
        with patch.object(scraper, 'run_scroll_and_like_sequence', new=AsyncMock(side_effect=Exception("Test error"))):
            results = await scraper.run(mode="scroll_like")
        
        assert results["success"] is False
        assert "error" in results


class TestCLIArgumentParsing:
    """Test CLI argument parsing functionality."""
    
    def test_parse_arguments_required_device_id(self):
        """Test parsing arguments with required device-id."""
        with patch('sys.argv', ['scraper.py', '--device-id', 'test_device']):
            args = parse_arguments()
            assert args.device_id == 'test_device'
            assert args.mode == 'scroll_like'
            assert args.log_level == 'INFO'
    
    def test_parse_arguments_all_options(self):
        """Test parsing arguments with all options."""
        with patch('sys.argv', [
            'scraper.py', 
            '--device-id', 'test_device',
            '--mode', 'post_upload',
            '--max-interactions', '10',
            '--log-level', 'DEBUG'
        ]):
            args = parse_arguments()
            assert args.device_id == 'test_device'
            assert args.mode == 'post_upload'
            assert args.max_interactions == 10
            assert args.log_level == 'DEBUG'
    
    def test_parse_arguments_missing_device_id(self):
        """Test parsing arguments without required device-id."""
        with patch('sys.argv', ['scraper.py', '--mode', 'scroll_like']):
            with pytest.raises(SystemExit):
                parse_arguments()


class TestAPIMetrics:
    """Test API metrics sending."""
    
    @pytest.mark.asyncio
    async def test_send_metrics_success(self, scraper):
        """Test successful metrics sending."""
        with patch('httpx.AsyncClient') as mock_client_class:
            mock_client = AsyncMock()
            mock_response = AsyncMock()
            mock_response.raise_for_status.return_value = None
            mock_client.post.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            metrics = {"interactions": 5, "likes": 3}
            result = await scraper.send_metrics_to_api(metrics)
        
        assert result is True
        mock_client.post.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_send_metrics_failure(self, scraper):
        """Test metrics sending failure."""
        with patch('httpx.AsyncClient') as mock_client_class:
            mock_client = AsyncMock()
            mock_client.post.side_effect = Exception("API Error")
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            metrics = {"interactions": 5, "likes": 3}
            result = await scraper.send_metrics_to_api(metrics)
        
        assert result is False
    
    @pytest.mark.asyncio
    async def test_send_metrics_correct_payload(self, scraper):
        """Test metrics payload structure is correct."""
        with patch('httpx.AsyncClient') as mock_client_class:
            mock_client = AsyncMock()
            mock_response = AsyncMock()
            mock_response.raise_for_status.return_value = None
            mock_client.post.return_value = mock_response
            mock_client_class.return_value.__aenter__.return_value = mock_client
            
            metrics = {"interactions": 5, "likes": 3, "errors": 0}
            result = await scraper.send_metrics_to_api(metrics)
            
            assert result is True
            call_args = mock_client.post.call_args
            payload = call_args.kwargs['json']
            assert 'platform' in payload
            assert 'account_id' in payload
            assert 'post_id' in payload
            assert 'metrics' in payload
            assert 'scraped_at' in payload
            assert payload['metrics'] == metrics


class TestBoundsCalculationMath:
    """Test bounds calculation mathematical accuracy."""
    
    def test_bounds_parsing_edge_cases(self, scraper):
        """Test bounds parsing with edge cases."""
        assert scraper._parse_bounds("[0,0][1080,1920]") == (0, 0, 1080, 1920)
        assert scraper._parse_bounds("[1,2][3,4]") == (1, 2, 3, 4)
        assert scraper._parse_bounds("[1000,2000][3000,4000]") == (1000, 2000, 3000, 4000)
    
    def test_center_calculation_edge_cases(self, scraper):
        """Test center calculation with edge cases."""
        element1 = UIElement(bounds=(0, 0, 100, 100))
        assert element1.center == (50, 50)
        
        element2 = UIElement(bounds=(0, 0, 101, 101))
        assert element2.center == (50, 50)
        
        element3 = UIElement(bounds=(1000, 2000, 3000, 4000))
        assert element3.center == (2000, 3000)
    
    def test_dynamic_center_variation_range(self, scraper):
        """Test dynamic center stays within expected variation range."""
        element = UIElement(bounds=(100, 200, 300, 400))
        original_center = element.center
        
        for _ in range(100):
            dynamic_center = scraper._calculate_dynamic_center(element)
            assert abs(dynamic_center[0] - original_center[0]) <= 5
            assert abs(dynamic_center[1] - original_center[1]) <= 5


class TestResolutionIndependence:
    """Test resolution independence across different screen sizes."""
    
    def test_bounds_parsing_720p(self, scraper):
        """Test bounds parsing works for 720p resolution."""
        xml_720p = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[0,0][720,1280]" text="Screen">
                <node bounds="[100,200][300,350]" text="Like" class="android.widget.Button"/>
            </node>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_720p)
        assert len(elements) > 0
        like_btn = next((e for e in elements if "Like" in e.text), None)
        assert like_btn is not None
        assert like_btn.center == (200, 275)
    
    def test_bounds_parsing_1080p(self, scraper):
        """Test bounds parsing works for 1080p resolution."""
        xml_1080p = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[0,0][1080,1920]" text="Screen">
                <node bounds="[150,300][450,525]" text="Like" class="android.widget.Button"/>
            </node>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_1080p)
        assert len(elements) > 0
        like_btn = next((e for e in elements if "Like" in e.text), None)
        assert like_btn is not None
        assert like_btn.center == (300, 412)
    
    def test_bounds_parsing_1440p(self, scraper):
        """Test bounds parsing works for 1440p resolution."""
        xml_1440p = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[0,0][1440,2560]" text="Screen">
                <node bounds="[200,400][600,700]" text="Like" class="android.widget.Button"/>
            </node>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_1440p)
        assert len(elements) > 0
        like_btn = next((e for e in elements if "Like" in e.text), None)
        assert like_btn is not None
        assert like_btn.center == (400, 550)


class TestStateTransitions:
    """Test state machine transitions."""
    
    def test_transition_feed_to_popup(self, scraper, sample_xml_feed, sample_xml_popup):
        """Test state transition from FEED to POPUP."""
        state_feed = scraper._detect_screen_state(sample_xml_feed)
        state_popup = scraper._detect_screen_state(sample_xml_popup)
        
        assert state_feed == ScreenState.FEED
        assert state_popup == ScreenState.POPUP
        assert state_feed != state_popup
    
    def test_transition_popup_to_feed(self, scraper, sample_xml_popup, sample_xml_feed):
        """Test state transition from POPUP back to FEED after dismiss."""
        state_popup = scraper._detect_screen_state(sample_xml_popup)
        state_feed = scraper._detect_screen_state(sample_xml_feed)
        
        assert state_popup == ScreenState.POPUP
        assert state_feed == ScreenState.FEED
    
    def test_transition_feed_to_posting(self, scraper, sample_xml_feed, sample_xml_posting):
        """Test state transition from FEED to POSTING."""
        state_feed = scraper._detect_screen_state(sample_xml_feed)
        state_posting = scraper._detect_screen_state(sample_xml_posting)
        
        assert state_feed == ScreenState.FEED
        assert state_posting == ScreenState.POSTING
        assert state_feed != state_posting
    
    def test_unknown_state_detection(self, scraper):
        """Test UNKNOWN state when no indicators match."""
        xml_unknown = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[0,0][1080,1920]" text="Random Screen" content-desc="Unknown">
                <node bounds="[100,200][300,350]" text="Random Text" class="android.widget.TextView"/>
            </node>
        </hierarchy>"""
        state = scraper._detect_screen_state(xml_unknown)
        assert state == ScreenState.UNKNOWN


class TestXMLParsingRobustness:
    """Test XML parsing handles malformed or edge case XML."""
    
    def test_parse_empty_xml(self, scraper):
        """Test parsing empty XML."""
        elements = scraper._parse_ui_elements("")
        assert elements == []
    
    def test_parse_xml_no_bounds(self, scraper):
        """Test parsing XML with nodes missing bounds."""
        xml_no_bounds = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node text="No Bounds Node" class="android.widget.TextView"/>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_no_bounds)
        assert elements == []
    
    def test_parse_xml_malformed_bounds(self, scraper):
        """Test parsing XML with malformed bounds format."""
        xml_malformed = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="invalid" text="Malformed" class="android.widget.TextView"/>
            <node bounds="[100,200][300,400]" text="Valid" class="android.widget.TextView"/>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_malformed)
        assert len(elements) == 1
        assert elements[0].text == "Valid"
    
    def test_parse_xml_with_special_characters(self, scraper):
        """Test parsing XML with special characters in text."""
        xml_special = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[100,200][300,400]" text="Text with &amp; special &lt;chars&gt;" class="android.widget.TextView"/>
        </hierarchy>"""
        elements = scraper._parse_ui_elements(xml_special)
        assert len(elements) > 0


class TestTikTokMetricConversion:
    """Test TikTok metric string conversion (K, M, B suffixes)."""
    
    def test_convert_k_suffix(self, scraper):
        """Test conversion of K suffix (thousands)."""
        assert scraper._convert_metric_string("10K") == 10000
        assert scraper._convert_metric_string("10.5K") == 10500
        assert scraper._convert_metric_string("1.2K") == 1200
    
    def test_convert_m_suffix(self, scraper):
        """Test conversion of M suffix (millions)."""
        assert scraper._convert_metric_string("1M") == 1000000
        assert scraper._convert_metric_string("2.5M") == 2500000
        assert scraper._convert_metric_string("0.5M") == 500000
    
    def test_convert_b_suffix(self, scraper):
        """Test conversion of B suffix (billions)."""
        assert scraper._convert_metric_string("1B") == 1000000000
        assert scraper._convert_metric_string("1.5B") == 1500000000
    
    def test_convert_plain_number(self, scraper):
        """Test conversion of plain numbers without suffix."""
        assert scraper._convert_metric_string("100") == 100
        assert scraper._convert_metric_string("5000") == 5000
    
    def test_convert_empty_string(self, scraper):
        """Test conversion of empty string."""
        assert scraper._convert_metric_string("") == 0
        assert scraper._convert_metric_string(None) == 0
    
    def test_convert_invalid_string(self, scraper):
        """Test conversion of invalid metric string."""
        assert scraper._convert_metric_string("invalid") == 0
        assert scraper._convert_metric_string("abc") == 0


class TestTikTokExtractPostData:
    """Test TikTok post data extraction."""
    
    @pytest.mark.asyncio
    async def test_extract_post_data_complete(self, scraper, sample_xml_feed):
        """Test extracting complete post data from TikTok feed."""
        scraper.adb.dump_ui.return_value = sample_xml_feed
        
        with patch('asyncio.sleep', AsyncMock()):
            post_data = await scraper.extract_post_data()
        
        assert post_data["user"] == "@testuser"
        assert post_data["caption"] == "Test caption"
        assert post_data["likes"] == 12500
    
    @pytest.mark.asyncio
    async def test_extract_post_data_missing_elements(self, scraper):
        """Test extracting post data when elements are missing."""
        xml_minimal = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
        <hierarchy>
            <node bounds="[0,0][1080,1920]" text="" content-desc="Feed"/>
        </hierarchy>"""
        scraper.adb.dump_ui.return_value = xml_minimal
        
        with patch('asyncio.sleep', AsyncMock()):
            post_data = await scraper.extract_post_data()
        
        assert post_data["user"] == ""
        assert post_data["caption"] == ""
        assert post_data["likes"] == 0
