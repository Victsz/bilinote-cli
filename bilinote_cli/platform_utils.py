#!/usr/bin/env python3
"""
Cross-platform utilities for BiliNote CLI.

This module provides platform-specific functionality for Windows and Linux
systems, including path handling, terminal capabilities, and configuration
directory management.
"""

import sys
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass
from enum import Enum

from .exceptions import PlatformError, FileOperationError


class PlatformType(Enum):
    """Supported platform types."""
    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    UNKNOWN = "unknown"


@dataclass
class PlatformInfo:
    """Platform information container."""
    platform_type: PlatformType
    system: str
    release: str
    version: str
    machine: str
    processor: str
    python_version: str
    is_admin: bool = False
    terminal_encoding: str = "utf-8"
    supports_color: bool = True
    supports_unicode: bool = True


class PlatformDetector:
    """Platform detection and capability checking."""
    
    @staticmethod
    def get_platform_type() -> PlatformType:
        """
        Detect the current platform type.
        
        Returns:
            PlatformType enum value
        """
        system = platform.system().lower()
        if system == "windows":
            return PlatformType.WINDOWS
        elif system == "linux":
            return PlatformType.LINUX
        elif system == "darwin":
            return PlatformType.MACOS
        else:
            return PlatformType.UNKNOWN
    
    @staticmethod
    def get_platform_info() -> PlatformInfo:
        """
        Get comprehensive platform information.
        
        Returns:
            PlatformInfo object with system details
        """
        platform_type = PlatformDetector.get_platform_type()
        
        info = PlatformInfo(
            platform_type=platform_type,
            system=platform.system(),
            release=platform.release(),
            version=platform.version(),
            machine=platform.machine(),
            processor=platform.processor(),
            python_version=platform.python_version()
        )
        
        # Platform-specific enhancements
        if platform_type == PlatformType.WINDOWS:
            info = WindowsUtils.enhance_platform_info(info)
        elif platform_type == PlatformType.LINUX:
            info = LinuxUtils.enhance_platform_info(info)
        
        return info
    
    @staticmethod
    def is_windows() -> bool:
        """Check if running on Windows."""
        return PlatformDetector.get_platform_type() == PlatformType.WINDOWS
    
    @staticmethod
    def is_linux() -> bool:
        """Check if running on Linux."""
        return PlatformDetector.get_platform_type() == PlatformType.LINUX
    
    @staticmethod
    def is_macos() -> bool:
        """Check if running on macOS."""
        return PlatformDetector.get_platform_type() == PlatformType.MACOS


class WindowsUtils:
    """Windows-specific utilities and adaptations."""
    
    @staticmethod
    def enhance_platform_info(info: PlatformInfo) -> PlatformInfo:
        """
        Enhance platform info with Windows-specific details.
        
        Args:
            info: Base platform info
            
        Returns:
            Enhanced platform info
        """
        # Check if running as administrator
        try:
            import ctypes
            info.is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            info.is_admin = False
        
        # Detect terminal encoding
        info.terminal_encoding = WindowsUtils.get_terminal_encoding()
        
        # Check terminal capabilities
        info.supports_color = WindowsUtils.supports_color()
        info.supports_unicode = WindowsUtils.supports_unicode()
        
        return info
    
    @staticmethod
    def get_terminal_encoding() -> str:
        """
        Get the appropriate terminal encoding for Windows.
        
        Returns:
            Encoding string (e.g., 'utf-8', 'cp1252')
        """
        # Try to get console code page
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            cp = kernel32.GetConsoleOutputCP()
            if cp == 65001:  # UTF-8
                return 'utf-8'
            elif cp == 1252:  # Windows-1252
                return 'cp1252'
            else:
                return f'cp{cp}'
        except Exception:
            # Fallback to system default
            return sys.stdout.encoding or 'utf-8'
    
    @staticmethod
    def supports_color() -> bool:
        """
        Check if Windows terminal supports color output.
        
        Returns:
            True if color is supported
        """
        # Check for Windows Terminal, PowerShell, or modern command prompt
        term = os.environ.get('TERM', '').lower()
        wt_session = os.environ.get('WT_SESSION')
        
        # Windows Terminal
        if wt_session:
            return True
        
        # PowerShell with color support
        if 'powershell' in os.environ.get('PSModulePath', '').lower():
            return True
        
        # Check for ANSI support in Windows 10+
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            
            # Get console mode
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                # Check for ENABLE_VIRTUAL_TERMINAL_PROCESSING
                return bool(mode.value & 0x0004)
        except Exception:
            pass
        
        # Conservative fallback
        return False
    
    @staticmethod
    def supports_unicode() -> bool:
        """
        Check if Windows terminal supports Unicode output.
        
        Returns:
            True if Unicode is supported
        """
        encoding = WindowsUtils.get_terminal_encoding()
        return encoding.lower() in ['utf-8', 'utf-16']
    
    @staticmethod
    def get_config_directory() -> Path:
        """
        Get Windows-specific configuration directory.
        
        Returns:
            Path to configuration directory
        """
        # Use AppData/Local for application data
        appdata_local = os.environ.get('LOCALAPPDATA')
        if appdata_local:
            return Path(appdata_local) / "BiliNote"
        
        # Fallback to user profile
        return Path.home() / "AppData" / "Local" / "BiliNote"
    
    @staticmethod
    def get_output_directory() -> Path:
        """
        Get Windows-specific default output directory.
        
        Returns:
            Path to default output directory
        """
        # Use Documents folder
        documents = Path.home() / "Documents"
        if documents.exists():
            return documents / "BiliNote"
        
        # Fallback to user profile
        return Path.home() / "BiliNote"
    
    @staticmethod
    def get_temp_directory() -> Path:
        """
        Get Windows-specific temporary directory.
        
        Returns:
            Path to temporary directory
        """
        temp_dir = os.environ.get('TEMP') or os.environ.get('TMP')
        if temp_dir:
            return Path(temp_dir) / "bilinote-cli"
        
        return Path.home() / "AppData" / "Local" / "Temp" / "bilinote-cli"
    
    @staticmethod
    def setup_console() -> None:
        """
        Set up Windows console for optimal CLI experience.
        
        This enables UTF-8 encoding and ANSI color support where possible.
        """
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            
            # Enable UTF-8 output
            kernel32.SetConsoleOutputCP(65001)
            
            # Enable ANSI escape sequences
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                mode.value |= 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
                kernel32.SetConsoleMode(handle, mode)
                
        except Exception:
            # Silently fail if console setup is not possible
            pass
    
    @staticmethod
    def open_file_with_default_app(file_path: Path) -> bool:
        """
        Open file with default Windows application.
        
        Args:
            file_path: Path to file to open
            
        Returns:
            True if successful, False otherwise
        """
        try:
            os.startfile(str(file_path))
            return True
        except Exception:
            return False
    
    @staticmethod
    def get_executable_paths() -> List[Path]:
        """
        Get list of directories where executables can be installed on Windows.
        
        Returns:
            List of potential executable installation paths
        """
        paths = []
        
        # User-specific paths
        user_local = Path.home() / "AppData" / "Local" / "Programs"
        if user_local.exists():
            paths.append(user_local)
        
        # System-wide paths (require admin)
        program_files = Path(os.environ.get('PROGRAMFILES', 'C:\\Program Files'))
        if program_files.exists():
            paths.append(program_files)
        
        program_files_x86 = Path(os.environ.get('PROGRAMFILES(X86)', 'C:\\Program Files (x86)'))
        if program_files_x86.exists() and program_files_x86 != program_files:
            paths.append(program_files_x86)
        
        return paths
    
    @staticmethod
    def create_windows_shortcut(target_path: Path, shortcut_path: Path, 
                               description: str = "") -> bool:
        """
        Create a Windows shortcut (.lnk file).
        
        Args:
            target_path: Path to target executable
            shortcut_path: Path where shortcut should be created
            description: Shortcut description
            
        Returns:
            True if successful, False otherwise
        """
        try:
            import pythoncom
            from win32com.shell import shell, shellcon
            
            shortcut = pythoncom.CoCreateInstance(
                shell.CLSID_ShellLink, None,
                pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
            )
            
            shortcut.SetPath(str(target_path))
            shortcut.SetDescription(description)
            shortcut.SetWorkingDirectory(str(target_path.parent))
            
            persist_file = shortcut.QueryInterface(pythoncom.IID_IPersistFile)
            persist_file.Save(str(shortcut_path), 0)
            
            return True
        except ImportError:
            # pywin32 not available
            return False
        except Exception:
            return False


class LinuxUtils:
    """Linux-specific utilities and adaptations."""
    
    @staticmethod
    def enhance_platform_info(info: PlatformInfo) -> PlatformInfo:
        """
        Enhance platform info with Linux-specific details.
        
        Args:
            info: Base platform info
            
        Returns:
            Enhanced platform info
        """
        # Check if running as root
        info.is_admin = os.geteuid() == 0
        
        # Terminal capabilities
        info.terminal_encoding = LinuxUtils.get_terminal_encoding()
        info.supports_color = LinuxUtils.supports_color()
        info.supports_unicode = LinuxUtils.supports_unicode()
        
        return info
    
    @staticmethod
    def get_terminal_encoding() -> str:
        """
        Get terminal encoding for Linux.
        
        Returns:
            Encoding string
        """
        # Check locale settings
        encoding = os.environ.get('LC_CTYPE', '').split('.')[-1]
        if not encoding:
            encoding = os.environ.get('LANG', '').split('.')[-1]
        
        if encoding.lower() in ['utf8', 'utf-8']:
            return 'utf-8'
        elif encoding:
            return encoding.lower()
        
        # Fallback
        return sys.stdout.encoding or 'utf-8'
    
    @staticmethod
    def supports_color() -> bool:
        """
        Check if Linux terminal supports color output.
        
        Returns:
            True if color is supported
        """
        # Check TERM environment variable
        term = os.environ.get('TERM', '').lower()
        if any(color_term in term for color_term in ['color', 'xterm', 'screen', 'tmux']):
            return True
        
        # Check COLORTERM
        if os.environ.get('COLORTERM'):
            return True
        
        # Check if stdout is a TTY
        return sys.stdout.isatty()
    
    @staticmethod
    def supports_unicode() -> bool:
        """
        Check if Linux terminal supports Unicode.
        
        Returns:
            True if Unicode is supported
        """
        encoding = LinuxUtils.get_terminal_encoding()
        return encoding.lower() in ['utf-8', 'utf8']
    
    @staticmethod
    def get_config_directory() -> Path:
        """
        Get Linux configuration directory following XDG Base Directory Specification.
        
        Returns:
            Path to configuration directory
        """
        # XDG_CONFIG_HOME or ~/.config
        xdg_config_home = os.environ.get('XDG_CONFIG_HOME')
        if xdg_config_home:
            return Path(xdg_config_home) / "bilinote"
        
        return Path.home() / ".config" / "bilinote"
    
    @staticmethod
    def get_data_directory() -> Path:
        """
        Get Linux data directory following XDG Base Directory Specification.
        
        Returns:
            Path to data directory
        """
        # XDG_DATA_HOME or ~/.local/share
        xdg_data_home = os.environ.get('XDG_DATA_HOME')
        if xdg_data_home:
            return Path(xdg_data_home) / "bilinote"
        
        return Path.home() / ".local" / "share" / "bilinote"
    
    @staticmethod
    def get_cache_directory() -> Path:
        """
        Get Linux cache directory following XDG Base Directory Specification.
        
        Returns:
            Path to cache directory
        """
        # XDG_CACHE_HOME or ~/.cache
        xdg_cache_home = os.environ.get('XDG_CACHE_HOME')
        if xdg_cache_home:
            return Path(xdg_cache_home) / "bilinote"
        
        return Path.home() / ".cache" / "bilinote"
    
    @staticmethod
    def get_output_directory() -> Path:
        """
        Get Linux default output directory.
        
        Returns:
            Path to default output directory
        """
        # Try to use XDG user directories
        try:
            result = subprocess.run(
                ['xdg-user-dir', 'DOCUMENTS'],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                documents = Path(result.stdout.strip())
                if documents.exists():
                    return documents / "BiliNote"
        except Exception:
            pass
        
        # Fallback to home directory
        return Path.home() / "bilinote_output"
    
    @staticmethod
    def get_temp_directory() -> Path:
        """
        Get Linux temporary directory.
        
        Returns:
            Path to temporary directory
        """
        # Use XDG_RUNTIME_DIR if available
        xdg_runtime_dir = os.environ.get('XDG_RUNTIME_DIR')
        if xdg_runtime_dir:
            return Path(xdg_runtime_dir) / "bilinote-cli"
        
        # Fallback to /tmp
        return Path("/tmp") / f"bilinote-cli-{os.getuid()}"
    
    @staticmethod
    def open_file_with_default_app(file_path: Path) -> bool:
        """
        Open file with default Linux application.
        
        Args:
            file_path: Path to file to open
            
        Returns:
            True if successful, False otherwise
        """
        try:
            subprocess.run(['xdg-open', str(file_path)], 
                          check=True, capture_output=True)
            return True
        except Exception:
            return False
    
    @staticmethod
    def get_executable_paths() -> List[Path]:
        """
        Get list of directories where executables can be installed on Linux.
        
        Returns:
            List of potential executable installation paths
        """
        paths = []
        
        # User-specific paths
        user_local_bin = Path.home() / ".local" / "bin"
        paths.append(user_local_bin)
        
        # System-wide paths (require root)
        system_paths = [
            Path("/usr/local/bin"),
            Path("/usr/bin"),
            Path("/opt/bilinote/bin")
        ]
        
        for path in system_paths:
            if path.exists():
                paths.append(path)
        
        return paths
    
    @staticmethod
    def create_desktop_entry(executable_path: Path, desktop_file_path: Path,
                           name: str = "BiliNote CLI", description: str = "") -> bool:
        """
        Create a Linux desktop entry file.
        
        Args:
            executable_path: Path to executable
            desktop_file_path: Path where desktop file should be created
            name: Application name
            description: Application description
            
        Returns:
            True if successful, False otherwise
        """
        try:
            desktop_content = f"""[Desktop Entry]
Version=1.0
Type=Application
Name={name}
Comment={description}
Exec={executable_path}
Icon=terminal
Terminal=true
Categories=Development;Utility;
"""
            
            desktop_file_path.parent.mkdir(parents=True, exist_ok=True)
            desktop_file_path.write_text(desktop_content)
            desktop_file_path.chmod(0o755)
            
            return True
        except Exception:
            return False
    
    @staticmethod
    def get_distribution_info() -> Dict[str, str]:
        """
        Get Linux distribution information.
        
        Returns:
            Dictionary with distribution details
        """
        info = {}
        
        # Try /etc/os-release first
        try:
            with open('/etc/os-release', 'r') as f:
                for line in f:
                    if '=' in line:
                        key, value = line.strip().split('=', 1)
                        info[key.lower()] = value.strip('"')
        except Exception:
            pass
        
        # Try lsb_release command
        if not info:
            try:
                result = subprocess.run(
                    ['lsb_release', '-a'],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    for line in result.stdout.split('\n'):
                        if ':' in line:
                            key, value = line.split(':', 1)
                            info[key.strip().lower().replace(' ', '_')] = value.strip()
            except Exception:
                pass
        
        return info


class CrossPlatformUtils:
    """Cross-platform utilities that work on all supported platforms."""
    
    @staticmethod
    def get_config_directory() -> Path:
        """
        Get platform-appropriate configuration directory.
        
        Returns:
            Path to configuration directory
        """
        if PlatformDetector.is_windows():
            return WindowsUtils.get_config_directory()
        elif PlatformDetector.is_linux():
            return LinuxUtils.get_config_directory()
        else:
            # Fallback for other platforms
            return Path.home() / ".config" / "bilinote"
    
    @staticmethod
    def get_output_directory() -> Path:
        """
        Get platform-appropriate default output directory.
        
        Returns:
            Path to output directory
        """
        if PlatformDetector.is_windows():
            return WindowsUtils.get_output_directory()
        elif PlatformDetector.is_linux():
            return LinuxUtils.get_output_directory()
        else:
            # Fallback for other platforms
            return Path.home() / "bilinote_output"
    
    @staticmethod
    def get_temp_directory() -> Path:
        """
        Get platform-appropriate temporary directory.
        
        Returns:
            Path to temporary directory
        """
        if PlatformDetector.is_windows():
            return WindowsUtils.get_temp_directory()
        elif PlatformDetector.is_linux():
            return LinuxUtils.get_temp_directory()
        else:
            # Fallback for other platforms
            return Path("/tmp") / "bilinote-cli"
    
    @staticmethod
    def open_file_with_default_app(file_path: Path) -> bool:
        """
        Open file with default application on any platform.
        
        Args:
            file_path: Path to file to open
            
        Returns:
            True if successful, False otherwise
        """
        if PlatformDetector.is_windows():
            return WindowsUtils.open_file_with_default_app(file_path)
        elif PlatformDetector.is_linux():
            return LinuxUtils.open_file_with_default_app(file_path)
        elif PlatformDetector.is_macos():
            try:
                subprocess.run(['open', str(file_path)], check=True)
                return True
            except Exception:
                return False
        else:
            return False
    
    @staticmethod
    def setup_terminal() -> None:
        """
        Set up terminal for optimal cross-platform experience.
        """
        if PlatformDetector.is_windows():
            WindowsUtils.setup_console()
        # Linux and macOS typically don't need special setup
    
    @staticmethod
    def get_executable_paths() -> List[Path]:
        """
        Get platform-appropriate executable installation paths.
        
        Returns:
            List of potential executable paths
        """
        if PlatformDetector.is_windows():
            return WindowsUtils.get_executable_paths()
        elif PlatformDetector.is_linux():
            return LinuxUtils.get_executable_paths()
        else:
            # Fallback for other platforms
            return [Path.home() / ".local" / "bin"]