#!/usr/bin/env python3
"""
HTTP API client for BiliNote backend communication.

This module provides the BiliNoteAPIClient class for communicating with
the BiliNote backend service via HTTP API calls.
"""

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Iterator
from urllib.parse import urljoin, urlparse
import requests
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry

from .exceptions import (
    APIConnectionError, 
    TaskExecutionError, 
    ValidationError,
    ProviderError,
    ModelError
)
from .validators import (
    URLValidator,
    ParameterValidator,
    ConfigValidator,
    validate_model_name,
    validate_provider_name
)
from .models import TaskStatus, validate_status


@dataclass
class GenerateNoteRequest:
    """Request model for note generation with validation."""
    video_url: str
    platform: str
    model_name: str
    provider_id: str
    quality: str = "fast"
    screenshot: bool = False
    link: bool = False
    format: List[str] = field(default_factory=lambda: ["markdown"])
    style: Optional[str] = None
    extras: Optional[str] = None
    video_understanding: bool = False
    video_interval: int = 5
    grid_size: List[int] = field(default_factory=lambda: [3, 3])
    enable_subtitles: bool = True
    language: str = "zh-CN"

    def __post_init__(self):
        """Validate all fields after initialization."""
        # Validate URL and platform
        URLValidator.validate_url(self.video_url, self.platform)
        
        # Validate parameters
        self.platform = ParameterValidator.validate_platform(self.platform)
        self.quality = ParameterValidator.validate_quality(self.quality)
        self.format = ParameterValidator.validate_formats(self.format)
        self.style = ParameterValidator.validate_style(self.style)
        self.grid_size = ParameterValidator.validate_grid_size(self.grid_size)
        self.video_interval = ParameterValidator.validate_video_interval(self.video_interval)
        
        # Validate model and provider names
        self.model_name = validate_model_name(self.model_name)
        self.provider_id = validate_provider_name(self.provider_id)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API request."""
        req = {
            'video_url': self.video_url,
            'platform': self.platform,
            'quality': self.quality,
            'model_name': self.model_name,
            'provider_id': self.provider_id,
            'screenshot': self.screenshot,
            'link': self.link,
            'format': self.format,
            # 'style': self.style,
            # 'extras': self.extras,
            'video_understanding': self.video_understanding,
            'video_interval': self.video_interval,
            'grid_size': self.grid_size
        }
        if self.style:
            req['style'] = self.style
        if self.extras:
            req['extras'] = self.extras
        return req


@dataclass
class TaskResponse:
    """Response model for task operations."""
    task_id: str
    status: str
    message: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TaskResponse':
        """Create from API response dictionary."""
        return cls(
            task_id=data['task_id'],
            status=data['status'],
            message=data.get('message')
        )


@dataclass
class TaskStatusResponse:
    """Response model for task status queries."""
    task_id: str
    status: str
    progress: Optional[float] = None
    message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TaskStatusResponse':
        """Create from API response dictionary with strict status validation."""
        # Handle nested data structure - fail fast on unexpected format
        if 'data' not in data or not isinstance(data['data'], dict):
            raise APIConnectionError(
                f"Invalid API response format. Expected nested 'data' dict, got: {data}"
            )
        
        task_data = data['data']
        
        # Validate required fields - fail fast on missing data
        if 'status' not in task_data:
            raise APIConnectionError(
                f"Missing required 'status' field in task data: {task_data}"
            )
        
        # Validate status value - fail fast on invalid backend status
        status = task_data['status']
        validate_status(status)  # This will raise ValueError on invalid status
        
        # Use task_id from root if available, otherwise from data
        task_id = data.get('task_id') or task_data.get('task_id')
        if not task_id:
            raise APIConnectionError(
                f"Missing required 'task_id' field in response: {data}"
            )
        
        return cls(
            task_id=task_id,
            status=status,  # Already validated above
            progress=task_data.get('progress'),
            message=task_data.get('message'),
            result=task_data.get('result'),
            error=task_data.get('error'),
            created_at=task_data.get('created_at'),
            updated_at=task_data.get('updated_at')
        )
        


@dataclass
class Provider:
    """Model for AI provider information."""
    id: str
    name: str
    type: str
    config: Dict[str, Any]
    is_active: bool = True
    created_at: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Provider':
        """Create from API response dictionary."""
        # Handle backend format with different field names
        config = {}
        if 'base_url' in data:
            config['base_url'] = data['base_url']
        if 'api_key' in data:
            config['api_key'] = data['api_key']
        if 'logo' in data:
            config['logo'] = data['logo']
        
        # Handle enabled field (1/0) vs is_active (bool)
        is_active = data.get('enabled', 1) == 1 if 'enabled' in data else data.get('is_active', True)
        
        return cls(
            id=data['id'],
            name=data['name'],
            type=data['type'],
            config=config,
            is_active=is_active,
            created_at=data.get('created_at')
        )


@dataclass
class Model:
    """Model for AI model information."""
    name: str
    provider_id: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    is_available: bool = True

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Model':
        """Create from API response dictionary."""
        # Handle backend format with different field names
        model_name = data.get('model_name') or data.get('name')
        if not model_name:
            raise ValueError("Model data must contain 'model_name' or 'name' field")
            
        return cls(
            name=model_name,
            provider_id=data['provider_id'],
            display_name=data.get('display_name'),
            description=data.get('description'),
            is_available=data.get('is_available', True)
        )


@dataclass
class RecordRequest:
    """Request model for record operations."""
    video_id: str
    platform: str

    def __post_init__(self):
        """Validate fields."""
        if not self.video_id:
            raise ValidationError("video_id is required")
        if not self.platform:
            raise ValidationError("platform is required")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API request."""
        return {
            'video_id': self.video_id,
            'platform': self.platform
        }

@dataclass
class TestRequest:
    """Request model for connection tests."""
    id: str

    def __post_init__(self):
        """Validate fields."""
        if not self.id:
            raise ValidationError("id is required")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API request."""
        return {
            'id': self.id
        }

@dataclass
class CookieUpdateRequest:
    """Request model for cookie updates."""
    platform: str
    cookie: str

    def __post_init__(self):
        """Validate fields."""
        if not self.platform:
            raise ValidationError("platform is required")
        if not self.cookie:
            raise ValidationError("cookie is required")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API request."""
        return {
            'platform': self.platform,
            'cookie': self.cookie
        }

@dataclass
class HealthStatus:
    """Model for backend health status."""
    status: str
    version: Optional[str] = None
    uptime: Optional[float] = None
    message: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'HealthStatus':
        """Create from API response dictionary."""
        # Handle different response formats
        if 'code' in data and 'msg' in data:
            # Backend format: {"code": 0, "msg": "success", "data": null}
            status = "healthy" if data['code'] == 0 else "unhealthy"
            message = data.get('msg', 'Unknown')
            return cls(
                status=status,
                message=message,
                version=None,
                uptime=None
            )
        else:
            # Standard format
            return cls(
                status=data['status'],
                version=data.get('version'),
                uptime=data.get('uptime'),
                message=data.get('message')
            )


class BiliNoteAPIClient:
    """
    HTTP API client for BiliNote backend communication.
    
    Provides methods for note generation, provider management, model management,
    and task monitoring with proper error handling and retry logic.
    """

    def __init__(self, base_url: str, timeout: int = 30, max_retries: int = 3):
        """
        Initialize API client.
        
        Args:
            base_url: Backend service base URL
            timeout: Request timeout in seconds
            max_retries: Maximum number of retries for failed requests
        """
        # Validate and set configuration
        self.base_url = ConfigValidator.validate_backend_url(base_url)
        self.timeout = ConfigValidator.validate_timeout(timeout)
        self.max_retries = max_retries
        
        # Setup session with connection pooling and retry strategy
        self.session = requests.Session()
        self._setup_session()
        
        # Setup logging
        self.logger = logging.getLogger(__name__)
    
    def _validate_url(self, url: str) -> bool:
        """Validate URL format."""
        try:
            parsed = urlparse(url)
            return bool(parsed.scheme and parsed.netloc)
        except Exception:
            return False
    
    def _setup_session(self) -> None:
        """Configure session with retry strategy and connection pooling."""
        # Setup retry strategy for API calls only
        retry_strategy = Retry(
            total=self.max_retries,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE", "POST"],
            backoff_factor=1,
            raise_on_status=False
        )
        
        # Setup HTTP adapter with connection pooling
        adapter = HTTPAdapter(
            max_retries=retry_strategy,
            pool_connections=10,
            pool_maxsize=20
        )
        
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        
        # Set default headers
        self.session.headers.update({
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'BiliNote-CLI/1.0'
        })
    
    def _make_request(
        self, 
        method: str, 
        endpoint: str, 
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        timeout_override: Optional[int] = None
    ) -> requests.Response:
        """
        Make HTTP request with error handling and logging.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters
            timeout_override: Override default timeout
            
        Returns:
            Response object
            
        Raises:
            APIConnectionError: If request fails
        """
        url = urljoin(self.base_url, endpoint.lstrip('/'))
        timeout = timeout_override or self.timeout
        
        # Log request details (excluding sensitive data)
        self.logger.debug(f"Making {method} request to {url}")
        if params:
            self.logger.debug(f"Query params: {params}")
        if data and self.logger.isEnabledFor(logging.DEBUG):
            # Log data but mask sensitive fields
            safe_data = self._mask_sensitive_data(data)
            self.logger.debug(f"Request data: {safe_data}")
        
        try:
            response = self.session.request(
                method=method,
                url=url,
                json=data,
                params=params,
                timeout=timeout
            )
            
            # Log response details
            self.logger.debug(f"Response status: {response.status_code}")
            
            # Handle immediate timeout failure
            if response.status_code == 408:
                raise APIConnectionError(
                    f"Request timeout after {timeout} seconds",
                    url=url,
                    status_code=response.status_code
                )
            
            # Handle other HTTP errors
            if not response.ok:
                error_msg = self._extract_error_message(response)
                raise APIConnectionError(
                    f"API request failed: {error_msg}",
                    url=url,
                    status_code=response.status_code
                )
            
            return response
            
        except requests.exceptions.Timeout:
            raise APIConnectionError(
                f"Request timeout after {timeout} seconds",
                url=url
            )
        except requests.exceptions.ConnectionError as e:
            raise APIConnectionError(
                f"Connection failed: {str(e)}",
                url=url
            )
        except requests.exceptions.RequestException as e:
            raise APIConnectionError(
                f"Request failed: {str(e)}",
                url=url
            )
    
    def _mask_sensitive_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Mask sensitive information in log data."""
        sensitive_fields = {'api_key', 'password', 'token', 'secret'}
        masked_data = data.copy()
        
        for key, value in masked_data.items():
            if any(sensitive in key.lower() for sensitive in sensitive_fields):
                if isinstance(value, str) and len(value) > 8:
                    masked_data[key] = value[:4] + '***' + value[-4:]
                else:
                    masked_data[key] = '***'
        
        return masked_data
    
    def _extract_error_message(self, response: requests.Response) -> str:
        """Extract error message from response."""
        try:
            error_data = response.json()
            if isinstance(error_data, dict):
                return error_data.get('message', error_data.get('error', f'HTTP {response.status_code}'))
            return str(error_data)
        except (ValueError, json.JSONDecodeError):
            return f"HTTP {response.status_code}: {response.reason}"
    
    def health_check(self) -> HealthStatus:
        """
        Check backend service health status.
        
        Returns:
            HealthStatus object
            
        Raises:
            APIConnectionError: If health check fails
        """
        response = self._make_request('GET', '/api/sys_health')
        return HealthStatus.from_dict(response.json())
    
    def delete_task(self, video_id: str, platform: str) -> Dict[str, Any]:
        """
        Delete a task by video_id and platform.
        
        Args:
            video_id: The video ID to delete
            platform: The platform name (e.g. 'bilibili')
            
        Returns:
            Response dictionary from API
            
        Raises:
            APIConnectionError: If API request fails
            ValidationError: If request parameters are invalid
        """
        request = RecordRequest(video_id=video_id, platform=platform)
        response = self._make_request('POST', '/api/delete_task', data=request.to_dict())
        return response.json()

    def upload(self, file_path: str, file_type: str = "image") -> Dict[str, Any]:
        """
        Upload a file to the backend.
        
        Args:
            file_path: Path to the file to upload
            file_type: Type of file ('image', 'video', 'document')
            
        Returns:
            Response dictionary from API
            
        Raises:
            APIConnectionError: If API request fails
            FileNotFoundError: If file doesn't exist
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        with open(file_path, 'rb') as f:
            files = {'file': (os.path.basename(file_path), f, file_type)}
            response = self.session.post(
                urljoin(self.base_url, '/api/upload'),
                files=files,
                timeout=self.timeout
            )
        
        if not response.ok:
            error_msg = self._extract_error_message(response)
            raise APIConnectionError(
                f"Upload failed: {error_msg}",
                url=response.url,
                status_code=response.status_code
            )
            
        return response.json()

    def image_proxy(self, image_url: str, width: Optional[int] = None, height: Optional[int] = None) -> bytes:
        """
        Proxy an image through the backend with optional resizing.
        
        Args:
            image_url: URL of the image to proxy
            width: Optional target width in pixels
            height: Optional target height in pixels
            
        Returns:
            Raw image bytes
            
        Raises:
            APIConnectionError: If API request fails
        """
        params = {}
        if width:
            params['width'] = width
        if height:
            params['height'] = height
            
        response = self._make_request(
            'GET',
            '/api/image_proxy',
            params={'url': image_url, **params}
        )
        
        return response.content

    def connect_test(self, provider_id: str) -> Dict[str, Any]:
        """
        Test connection to a provider.
        
        Args:
            provider_id: ID of the provider to test
            
        Returns:
            Response dictionary with test results
            
        Raises:
            APIConnectionError: If API request fails
        """
        request = TestRequest(id=provider_id)
        response = self._make_request('POST', '/api/connect_test', data=request.to_dict())
        return response.json()

    def get_provider_by_id(self, provider_id: str) -> Provider:
        """
        Get provider details by ID.
        
        Args:
            provider_id: ID of the provider to retrieve
            
        Returns:
            Provider object with details
            
        Raises:
            APIConnectionError: If API request fails
            ProviderError: If provider not found
        """
        response = self._make_request('GET', f'/api/get_provider_by_id/{provider_id}')
        data = response.json()
        
        if 'code' in data and data['code'] != 0:
            raise ProviderError(data.get('msg', 'Provider not found'))
            
        return Provider.from_dict(data)

    def get_downloader_cookie(self, platform: str) -> Dict[str, Any]:
        """
        Get downloader cookie for specified platform.
        
        Args:
            platform: Platform name (e.g. 'bilibili')
            
        Returns:
            Cookie information dictionary
            
        Raises:
            APIConnectionError: If API request fails
        """
        response = self._make_request('GET', f'/api/get_downloader_cookie/{platform}')
        return response.json()

    def update_downloader_cookie(self, platform: str, cookie: str) -> Dict[str, Any]:
        """
        Update downloader cookie for specified platform.
        
        Args:
            platform: Platform name (e.g. 'bilibili')
            cookie: New cookie value
            
        Returns:
            Response dictionary from API
            
        Raises:
            APIConnectionError: If API request fails
            ValidationError: If parameters are invalid
        """
        request = CookieUpdateRequest(platform=platform, cookie=cookie)
        response = self._make_request('POST', '/api/update_downloader_cookie', data=request.to_dict())
        return response.json()

    def close(self) -> None:
        """Close the HTTP session and clean up resources."""
        if hasattr(self, 'session'):
            self.session.close()
    
    def __enter__(self):
        """Context manager entry."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close() 
   # Note Generation Methods
    
    def generate_note(self, request: GenerateNoteRequest) -> TaskResponse:
        """
        Start note generation task.
        
        Args:
            request: Note generation request parameters
            
        Returns:
            TaskResponse with task ID and initial status
            
        Raises:
            APIConnectionError: If API request fails
            ValidationError: If request parameters are invalid
        """
        # Validate request parameters
        self._validate_generate_request(request)
        print("\n=== DEBUG REQUEST DETAILS ===")
        
        # Print full request details for debugging
        request_data = request.to_dict()
        safe_data = self._mask_sensitive_data(request_data)
        print("Headers:", self.session.headers)
        print("Body:", json.dumps(safe_data, indent=2))
        print("=============================\n")
        
        response = self._make_request('POST', '/api/generate_note', data=request_data)
        print("\n=== DEBUG RESPONSE ===")
        print("Status:", response.status_code)
        print("Headers:", response.headers)
        try:
            response_data = response.json()
            print("Body:", response_data)
        except:
            print("Body:", response.text)
            raise
        print("======================\n")
        
        # Convert response to TaskResponse
        # from .models import TaskResponse
        # return TaskResponse(
        #     task_id=response_data['data']['task_id'],
        #     status='pending',
        #     message='Task created successfully'
        # )
        response_data = response.json()
        
        # Handle backend response format: {"code": 0, "msg": "success", "data": {"task_id": "..."}}
        if 'data' in response_data and 'task_id' in response_data['data']:
            task_data = response_data['data']
            return TaskResponse(
                task_id=task_data['task_id'],
                status='pending',
                message=response_data.get('msg', 'Task created')
            )
        else:
            # Standard format
            return TaskResponse.from_dict(response_data)
    
    def get_task_status(self, task_id: str) -> TaskStatusResponse:
        """
        Get current status of a task with strict validation.
        
        Args:
            task_id: Task identifier
            
        Returns:
            TaskStatusResponse with current status and progress
            
        Raises:
            APIConnectionError: If API request fails
            TaskNotFoundError: If task is not found
            ValidationError: If task_id is invalid or status is invalid
        """
        if not task_id or not isinstance(task_id, str):
            raise ValidationError("task_id must be a non-empty string")
        
        try:
            response = self._make_request('GET', f'/api/task_status/{task_id}')
            response_data = response.json()
            
            # Ensure task_id is present for TaskStatusResponse.from_dict
            if 'task_id' not in response_data:
                response_data['task_id'] = task_id
            
            # TaskStatusResponse.from_dict will validate status - fail fast on invalid
            return TaskStatusResponse.from_dict(response_data)
            
        except APIConnectionError as e:
            if e.status_code == 404:
                from .exceptions import TaskNotFoundError
                raise TaskNotFoundError(f"Task not found: {task_id}", task_id=task_id)
            raise
        except ValueError as e:
            # This includes status validation errors from validate_status()
            raise APIConnectionError(
                f"Invalid response from backend: {str(e)}. "
                f"Response data: {response_data}"
            )
        except (KeyError, TypeError) as e:
            raise APIConnectionError(
                f"Malformed response from backend: {str(e)}. "
                f"Response data: {response_data}"
            )
    
    def _validate_generate_request(self, request: GenerateNoteRequest) -> None:
        """Validate generate note request parameters."""
        errors = []
        QUALITY_MAP = {
            "fast": "32",
            "medium": "64",
            "slow": "128"
        }       
        # Validate required fields
        if not request.video_url:
            errors.append("video_url is required")
        elif not self._validate_url(request.video_url):
            errors.append("video_url must be a valid URL")
        
        if not request.platform:
            errors.append("platform is required")
        
        if not request.quality:
            errors.append("quality is required")

        elif request.quality not in QUALITY_MAP:
 
            errors.append(f"quality must be one of: {list(QUALITY_MAP.keys())} but {request.quality}")
        
        if not request.model_name:
            errors.append("model_name is required")
        
        if not request.provider_id:
            errors.append("provider_id is required")
        
        # Validate format list
        if request.format:
            valid_formats = {'markdown', 'json', 'text', 'html'}
            invalid_formats = set(request.format) - valid_formats
            if invalid_formats:
                errors.append(f"Invalid formats: {', '.join(invalid_formats)}")
        
        # Validate grid_size
        if request.grid_size:
            if len(request.grid_size) != 2:
                errors.append("grid_size must contain exactly 2 integers")
            elif not all(isinstance(x, int) and 1 <= x <= 10 for x in request.grid_size):
                errors.append("grid_size values must be integers between 1 and 10")
        
        # Validate video_interval
        if not isinstance(request.video_interval, int) or request.video_interval < 0:
            errors.append("video_interval must be a non-negative integer")
        
        if errors:
            raise ValidationError(f"Invalid request parameters: {'; '.join(errors)}")
    
    # Provider Management Methods
    
    def list_providers(self) -> List[Provider]:
        """
        Get list of all configured providers.
        
        Returns:
            List of Provider objects
            
        Raises:
            APIConnectionError: If API request fails
        """
        response = self._make_request('GET', '/api/get_all_providers')
        response_data = response.json()
        
        # Handle backend response format: {"code": 0, "msg": "success", "data": [...]}
        if 'data' in response_data:
            providers_data = response_data['data']
        else:
            providers_data = response_data
        
        if not isinstance(providers_data, list):
            raise APIConnectionError("Invalid response format: expected list of providers")
        
        return [Provider.from_dict(provider) for provider in providers_data]
    
    def add_provider(self, provider_data: Dict[str, Any]) -> Provider:
        """
        Add a new AI provider.
        
        Args:
            provider_data: Provider configuration data
            
        Returns:
            Created Provider object
            
        Raises:
            APIConnectionError: If API request fails
            ProviderError: If provider configuration is invalid
        """
        # Validate provider data
        self._validate_provider_data(provider_data)
        
        # Check if provider name already exists
        try:
            existing_providers = self.list_providers()
            if any(p.name == provider_data['name'] for p in existing_providers):
                raise ProviderError(f"Provider with name '{provider_data['name']}' already exists")
                
            response = self._make_request('POST', '/api/add_provider', data=provider_data)
            response_data = response.json()
            
            # Handle backend response format: {"code": 0, "msg": "success", "data": "provider_id"}
            if 'data' in response_data and isinstance(response_data['data'], str):
                # Backend returns just the provider ID, create a Provider object
                provider_id = response_data['data']
                return Provider(
                    id=provider_id,
                    name=provider_data['name'],
                    type=provider_data['type'],
                    config={
                        'api_key': provider_data.get('api_key', ''),
                        'base_url': provider_data.get('base_url', ''),
                        'logo': provider_data.get('logo', '')
                    },
                    is_active=True,
                    created_at=None
                )
            else:
                # Standard format
                return Provider.from_dict(response_data)
        except APIConnectionError as e:
            if e.status_code == 400:
                raise ProviderError(f"Invalid provider configuration: {e.message}")
            elif e.status_code == 409:
                raise ProviderError(f"Provider already exists: {e.message}")
            raise
    
    def update_provider(self, provider_id: str, provider_data: Dict[str, Any]) -> Provider:
        """
        Update an existing provider.
        
        Args:
            provider_id: Provider identifier
            provider_data: Updated provider configuration
            
        Returns:
            Updated Provider object
            
        Raises:
            APIConnectionError: If API request fails
            ProviderError: If provider not found or configuration invalid
        """
        if not provider_id:
            raise ValidationError("provider_id is required")
        
        # Validate provider data
        self._validate_provider_data(provider_data, is_update=True)
        
        try:
            # Include provider_id in the request data
            request_data = provider_data.copy()
            request_data['id'] = provider_id
            response = self._make_request('POST', '/api/update_provider', data=request_data)
            return Provider.from_dict(response.json())
        except APIConnectionError as e:
            if e.status_code == 404:
                raise ProviderError(f"Provider not found: {provider_id}")
            elif e.status_code == 400:
                raise ProviderError(f"Invalid provider configuration: {e.message}")
            raise
    
    def delete_provider(self, provider_id: str) -> bool:
        """
        Delete a provider.
        
        Args:
            provider_id: Provider identifier
            
        Returns:
            True if deletion was successful
            
        Raises:
            APIConnectionError: If API request fails
            ProviderError: If provider not found
        """
        if not provider_id:
            raise ValidationError("provider_id is required")
        
        try:
            self._make_request('DELETE', f'/api/delete_provider/{provider_id}')
            return True
        except APIConnectionError as e:
            if e.status_code == 404:
                raise ProviderError(f"Provider not found: {provider_id}")
            raise
    
    def test_provider_connection(self, provider_id: str) -> bool:
        """
        Test connection to a provider.
        
        Args:
            provider_id: Provider identifier
            
        Returns:
            True if connection test passed
            
        Raises:
            APIConnectionError: If API request fails
            ProviderError: If provider not found or connection failed
        """
        if not provider_id:
            raise ValidationError("provider_id is required")
        
        try:
            response = self._make_request('POST', '/api/connect_test', data={'id': provider_id})
            result = response.json()
            return result.get('success', False)
        except APIConnectionError as e:
            if e.status_code == 404:
                raise ProviderError(f"Provider not found: {provider_id}")
            elif e.status_code == 400:
                raise ProviderError(f"Provider connection test failed: {e.message}")
            raise
    
    def _validate_provider_data(self, data: Dict[str, Any], is_update: bool = False) -> None:
        """Validate provider configuration data."""
        errors = []
        
        # Required fields for new providers
        if not is_update:
            required_fields = ['name', 'type']
            for field in required_fields:
                if field not in data or not data[field]:
                    errors.append(f"{field} is required")
        
        # Validate provider type
        if 'type' in data:
            valid_types = {'openai', 'anthropic', 'google', 'azure', 'custom'}
            if data['type'] not in valid_types:
                errors.append(f"Invalid provider type. Valid types: {', '.join(valid_types)}")
        
        # Validate name
        if 'name' in data:
            if not isinstance(data['name'], str) or not data['name'].strip():
                errors.append("name must be a non-empty string")
        
        # Validate config if present
        if 'config' in data and not isinstance(data['config'], dict):
            errors.append("config must be a dictionary")
        
        if errors:
            raise ValidationError(f"Invalid provider data: {'; '.join(errors)}")
    
    # Model Management Methods
    
    def list_models(self, provider_id: Optional[str] = None) -> List[Model]:
        """
        Get list of available models.
        
        Args:
            provider_id: Optional provider filter
            
        Returns:
            List of Model objects
            
        Raises:
            APIConnectionError: If API request fails
        """
        params = {}
        if provider_id:
            params['provider_id'] = provider_id
        
        if provider_id:
            response = self._make_request('GET', f'/api/model_list/{provider_id}')
        else:
            response = self._make_request('GET', '/api/model_list')
        
        response_data = response.json()
        
        # Handle backend response format: {"code": 0, "msg": "success", "data": [...]}
        if 'data' in response_data:
            models_data = response_data['data']
        else:
            models_data = response_data
        
        if not isinstance(models_data, list):
            raise APIConnectionError("Invalid response format: expected list of models")
        
        return [Model.from_dict(model) for model in models_data]
    
    def add_model(self, provider_id: str, model_name: str, display_name: Optional[str] = None) -> Model:
        """
        Add a new model to a provider.
        
        Args:
            provider_id: Provider identifier
            model_name: Model name/identifier
            display_name: Optional display name
            
        Returns:
            Created Model object
            
        Raises:
            APIConnectionError: If API request fails
            ModelError: If model configuration is invalid
        """
        if not provider_id:
            raise ValidationError("provider_id is required")
        if not model_name:
            raise ValidationError("model_name is required")
        
        # Check if model already exists for this provider
        existing_models = self.list_models(provider_id)
        if any(m.name == model_name for m in existing_models):
            raise ModelError(f"Model '{model_name}' already exists for provider {provider_id}")

        model_data = {
            'model_name': model_name,
            'provider_id': provider_id
        }
        if display_name:
            model_data['display_name'] = display_name
        
        try:
            response = self._make_request('POST', '/api/models', data=model_data)
            response_data = response.json()
            
            # Handle backend response format: {"code": 0, "msg": "success", "data": null}
            if 'code' in response_data and response_data['code'] == 0:
                # Backend doesn't return model data, create a Model object
                return Model(
                    name=model_name,
                    provider_id=provider_id,
                    display_name=display_name,
                    description=None,
                    is_available=True
                )
            else:
                # Standard format
                return Model.from_dict(response_data)
        except APIConnectionError as e:
            if e.status_code == 400:
                raise ModelError(f"Invalid model configuration: {e.message}")
            elif e.status_code == 404:
                raise ProviderError(f"Provider not found: {provider_id}")
            elif e.status_code == 409:
                raise ModelError(f"Model already exists: {model_name}")
            raise
    
    def delete_model(self, provider_id: str, model_name: str) -> bool:
        """
        Delete a model from a provider.
        
        Args:
            provider_id: Provider identifier
            model_name: Model name to delete
            
        Returns:
            True if deletion was successful
            
        Raises:
            APIConnectionError: If API request fails
            ModelError: If model not found
        """
        if not provider_id:
            raise ValidationError("provider_id is required")
        if not model_name:
            raise ValidationError("model_name is required")
        
        try:
            self._make_request('POST', '/api/delete_model', data={
                'provider_id': provider_id,
                'model_name': model_name
            })
            return True
        except APIConnectionError as e:
            if e.status_code == 404:
                raise ModelError(f"Model not found: {model_name}")
            raise