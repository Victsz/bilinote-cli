#!/usr/bin/env python3
"""
Output formatting utilities for BiliNote CLI.

This module provides various output formatting capabilities including
markdown, JSON, table, and plain text formats for different CLI outputs.
"""

import json
import sys
import subprocess
import platform
import shutil
import os
from pathlib import Path
from typing import List, Dict, Any, Optional, Union
from datetime import datetime

from rich.console import Console
from rich.table import Table
from rich.syntax import Syntax
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text

from .models import (
    TaskResult, Provider, Model, TaskStatusResponse, 
    HealthStatus, ConnectionTestResult,
    TaskStatus, SUCCESS_STATUSES, ERROR_STATUSES,
    is_success_status, is_error_status
)
from .exceptions import BiliNoteCLIError
from .platform_utils import CrossPlatformUtils


class OutputFormatter:
    """
    Handles various output formatting for CLI results.
    
    Supports multiple output formats including markdown, JSON, tables,
    and plain text for different types of data and use cases.
    """
    
    def __init__(self, console: Optional[Console] = None):
        """
        Initialize the output formatter.
        
        Args:
            console: Rich console instance for output. If None, creates a new one.
        """
        self.console = console or Console()
    
    def format_markdown(self, content: str, title: Optional[str] = None) -> str:
        """
        Format content as markdown with syntax highlighting.
        
        Args:
            content: Markdown content to format
            title: Optional title for the content
            
        Returns:
            Formatted markdown string
        """
        if not content:
            return ""
        
        # Add title if provided
        if title:
            formatted_content = f"# {title}\n\n{content}"
        else:
            formatted_content = content
        
        return formatted_content
    
    def format_json(self, data: Union[Dict[str, Any], List[Any]], pretty: bool = True) -> str:
        """
        Format data as JSON with optional pretty printing.
        
        Args:
            data: Data to format as JSON
            pretty: Whether to use pretty printing with indentation
            
        Returns:
            JSON formatted string
        """
        if pretty:
            return json.dumps(data, indent=2, ensure_ascii=False, default=str)
        else:
            return json.dumps(data, ensure_ascii=False, default=str)
    
    def format_table(self, data: List[Dict[str, Any]], title: Optional[str] = None) -> Table:
        """
        Format data as a rich table for display.
        
        Args:
            data: List of dictionaries to display as table rows
            title: Optional title for the table
            
        Returns:
            Rich Table object ready for display
        """
        if not data:
            table = Table(title=title or "No Data")
            table.add_column("Message", style="dim")
            table.add_row("No data available")
            return table
        
        # Create table with title
        table = Table(title=title, show_header=True, header_style="bold magenta")
        
        # Add columns based on first row keys
        first_row = data[0]
        for key in first_row.keys():
            # Format column names nicely
            column_name = key.replace('_', ' ').title()
            table.add_column(column_name, style="cyan", no_wrap=False)
        
        # Add rows
        for row in data:
            row_values = []
            for key in first_row.keys():
                value = row.get(key, "")
                # Handle different data types
                if isinstance(value, bool):
                    row_values.append("✓" if value else "✗")
                elif isinstance(value, list):
                    row_values.append(", ".join(str(v) for v in value))
                elif isinstance(value, dict):
                    row_values.append(json.dumps(value, ensure_ascii=False))
                elif value is None:
                    row_values.append("-")
                else:
                    row_values.append(str(value))
            table.add_row(*row_values)
        
        return table
    
    def format_plain_text(self, data: Any, separator: str = "\t") -> str:
        """
        Format data as plain text for scripting compatibility.
        
        Args:
            data: Data to format as plain text
            separator: Field separator for structured data
            
        Returns:
            Plain text formatted string
        """
        if isinstance(data, str):
            return data
        elif isinstance(data, dict):
            lines = []
            for key, value in data.items():
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False)
                lines.append(f"{key}{separator}{value}")
            return "\n".join(lines)
        elif isinstance(data, list):
            if not data:
                return ""
            
            # If list of dictionaries, format as TSV
            if isinstance(data[0], dict):
                lines = []
                # Header
                headers = list(data[0].keys())
                lines.append(separator.join(headers))
                # Rows
                for item in data:
                    row_values = []
                    for header in headers:
                        value = item.get(header, "")
                        if isinstance(value, (list, dict)):
                            value = json.dumps(value, ensure_ascii=False)
                        row_values.append(str(value))
                    lines.append(separator.join(row_values))
                return "\n".join(lines)
            else:
                return "\n".join(str(item) for item in data)
        else:
            return str(data)
    
    def display_markdown(self, content: str, title: Optional[str] = None) -> None:
        """
        Display markdown content with rich formatting.
        
        Args:
            content: Markdown content to display
            title: Optional title for the content
        """
        if not content:
            self.console.print("[dim]No content to display[/dim]")
            return
        
        # Create markdown object
        markdown = Markdown(content)
        
        if title:
            # Display with panel and title
            panel = Panel(markdown, title=title, border_style="blue")
            self.console.print(panel)
        else:
            self.console.print(markdown)
    
    def display_json(self, data: Union[Dict[str, Any], List[Any]], title: Optional[str] = None) -> None:
        """
        Display JSON data with syntax highlighting.
        
        Args:
            data: Data to display as JSON
            title: Optional title for the data
        """
        json_str = self.format_json(data, pretty=True)
        syntax = Syntax(json_str, "json", theme="monokai", line_numbers=False)
        
        if title:
            panel = Panel(syntax, title=title, border_style="green")
            self.console.print(panel)
        else:
            self.console.print(syntax)
    
    def display_table(self, data: List[Dict[str, Any]], title: Optional[str] = None) -> None:
        """
        Display data as a formatted table.
        
        Args:
            data: List of dictionaries to display as table
            title: Optional title for the table
        """
        table = self.format_table(data, title)
        self.console.print(table)
    
    def display_error(self, message: str, details: Optional[str] = None) -> None:
        """
        Display error message with formatting.
        
        Args:
            message: Error message to display
            details: Optional detailed error information
        """
        error_text = Text(f"Error: {message}", style="bold red")
        self.console.print(error_text)
        
        if details:
            self.console.print(f"[dim]Details: {details}[/dim]")
    
    def display_success(self, message: str) -> None:
        """
        Display success message with formatting.
        
        Args:
            message: Success message to display
        """
        success_text = Text(f"✓ {message}", style="bold green")
        self.console.print(success_text)
    
    def display_warning(self, message: str) -> None:
        """
        Display warning message with formatting.
        
        Args:
            message: Warning message to display
        """
        warning_text = Text(f"⚠ {message}", style="bold yellow")
        self.console.print(warning_text)
    
    def display_info(self, message: str) -> None:
        """
        Display info message with formatting.
        
        Args:
            message: Info message to display
        """
        info_text = Text(f"ℹ {message}", style="bold blue")
        self.console.print(info_text)
    
    def format_task_result(self, result: TaskResult, format_type: str = "markdown") -> str:
        """
        Format task result based on specified format type.
        
        Args:
            result: Task result to format
            format_type: Output format ("markdown", "json", "plain")
            
        Returns:
            Formatted result string
        """
        if format_type == "json":
            return self.format_json({
                "task_id": result.task_id,
                "status": result.status,
                "markdown": result.markdown,
                "json_data": result.json_data,
                "error_message": result.error_message,
                "created_at": result.created_at,
                "completed_at": result.completed_at
            })
        elif format_type == "plain":
            if is_success_status(result.status) and result.markdown:
                return result.markdown
            elif result.error_message:
                return f"Error: {result.error_message}"
            else:
                return f"Task {result.task_id} status: {result.status}"
        else:  # markdown (default)
            if is_success_status(result.status) and result.markdown:
                return self.format_markdown(result.markdown, f"Note for Task {result.task_id}")
            elif result.error_message:
                return f"# Task Failed\n\n**Task ID:** {result.task_id}\n\n**Error:** {result.error_message}"
            else:
                return f"# Task Status\n\n**Task ID:** {result.task_id}\n\n**Status:** {result.status}"
    
    def format_providers_list(self, providers: List[Provider]) -> List[Dict[str, Any]]:
        """
        Format providers list for table display.
        
        Args:
            providers: List of provider objects
            
        Returns:
            List of dictionaries suitable for table formatting
        """
        return [
            {
                "id": provider.id,
                "name": provider.name,
                "type": provider.type,
                "active": provider.is_active,
                "base_url": provider.base_url or "-",
                "created_at": provider.created_at or "-"
            }
            for provider in providers
        ]
    
    def format_models_list(self, models: List[Model]) -> List[Dict[str, Any]]:
        """
        Format models list for table display.
        
        Args:
            models: List of model objects
            
        Returns:
            List of dictionaries suitable for table formatting
        """
        return [
            {
                "id": model.id,
                "name": model.name,
                "provider": model.provider_name,
                "available": model.is_available,
                "capabilities": ", ".join(model.capabilities) if model.capabilities else "-",
                "created_at": model.created_at or "-"
            }
            for model in models
        ]
    
    def format_task_status(self, status: TaskStatusResponse) -> Dict[str, Any]:
        """
        Format task status for display.
        
        Args:
            status: Task status response object
            
        Returns:
            Dictionary suitable for display formatting
        """
        return {
            "task_id": status.task_id,
            "status": status.status,
            "progress": f"{status.progress}%" if status.progress is not None else "-",
            "message": status.message or "-",
            "created_at": status.created_at or "-",
            "updated_at": status.updated_at or "-"
        }
    
    def display_in_pager(self, content: str) -> None:
        """
        Display content in system pager if available, otherwise print to console.
        
        Args:
            content: Content to display in pager
        """
        if not content:
            self.console.print("[dim]No content to display[/dim]")
            return
        
        # Try to use system pager
        try:
            if platform.system() == "Windows":
                # On Windows, try to use 'more' command
                process = subprocess.Popen(
                    ["more"], 
                    stdin=subprocess.PIPE, 
                    text=True,
                    shell=True
                )
                process.communicate(input=content)
            else:
                # On Unix-like systems, try 'less' first, then 'more'
                pager = None
                for cmd in ["less", "more"]:
                    try:
                        subprocess.run([cmd, "--version"], 
                                     capture_output=True, check=True)
                        pager = cmd
                        break
                    except (subprocess.CalledProcessError, FileNotFoundError):
                        continue
                
                if pager:
                    process = subprocess.Popen(
                        [pager], 
                        stdin=subprocess.PIPE, 
                        text=True
                    )
                    process.communicate(input=content)
                else:
                    # Fallback to console output
                    self.console.print(content)
        except Exception:
            # Fallback to console output if pager fails
            self.console.print(content)
    
    # File Operations and Result Management
    
    def save_to_file(self, content: str, filepath: Union[str, Path], 
                     create_backup: bool = True, overwrite_protection: bool = True) -> Path:
        """
        Save content to file with automatic directory creation and backup.
        
        Args:
            content: Content to save to file
            filepath: Target file path
            create_backup: Whether to create backup of existing file
            overwrite_protection: Whether to protect against overwriting existing files
            
        Returns:
            Path object of the saved file
            
        Raises:
            BiliNoteCLIError: If file operations fail
        """
        filepath = Path(filepath)
        
        try:
            # Create parent directories if they don't exist
            filepath.parent.mkdir(parents=True, exist_ok=True)
            
            # Handle existing file
            if filepath.exists():
                if overwrite_protection:
                    # Ask for confirmation or generate unique name
                    backup_path = self._create_backup_path(filepath)
                    if create_backup:
                        shutil.copy2(filepath, backup_path)
                        self.console.print(f"[yellow]Backup created: {backup_path}[/yellow]")
                
                # For now, we'll overwrite. In a real CLI, you'd prompt the user
                # or use a --force flag to control this behavior
            
            # Write content to file
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content)
            
            return filepath
            
        except Exception as e:
            raise BiliNoteCLIError(f"Failed to save file {filepath}: {str(e)}")
    
    def _create_backup_path(self, filepath: Path) -> Path:
        """
        Create a backup file path with timestamp.
        
        Args:
            filepath: Original file path
            
        Returns:
            Backup file path with timestamp
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"{filepath.stem}.backup_{timestamp}{filepath.suffix}"
        return filepath.parent / backup_name
    
    def generate_result_filename(self, task_id: str, format_type: str = "markdown", 
                                base_name: Optional[str] = None) -> str:
        """
        Generate standardized filename for result files.
        
        Args:
            task_id: Task ID for the result
            format_type: Output format type
            base_name: Optional base name for the file
            
        Returns:
            Generated filename
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Determine file extension based on format
        extensions = {
            "markdown": ".md",
            "json": ".json",
            "plain": ".txt",
            "text": ".txt"
        }
        ext = extensions.get(format_type, ".txt")
        
        if base_name:
            # Use provided base name
            filename = f"{base_name}_{timestamp}{ext}"
        else:
            # Use task ID as base
            short_task_id = task_id[:8] if len(task_id) > 8 else task_id
            filename = f"bilinote_{short_task_id}_{timestamp}{ext}"
        
        return filename
    
    def organize_result_file(self, filepath: Path, task_result: TaskResult) -> Path:
        """
        Organize result file into appropriate directory structure.
        
        Args:
            filepath: Current file path
            task_result: Task result containing metadata
            
        Returns:
            New organized file path
        """
        # Create organized directory structure
        base_dir = filepath.parent
        
        # Create subdirectories based on date and backend status
        date_str = datetime.now().strftime("%Y-%m")
        # Use backend status directly for folder organization
        if is_success_status(task_result.status):
            status_dir = "success"
        elif is_error_status(task_result.status):
            status_dir = "failed"
        else:
            status_dir = "other"
        
        organized_dir = base_dir / date_str / status_dir
        organized_dir.mkdir(parents=True, exist_ok=True)
        
        # Move file to organized location
        new_path = organized_dir / filepath.name
        
        # Handle name conflicts
        counter = 1
        while new_path.exists():
            stem = filepath.stem
            suffix = filepath.suffix
            new_name = f"{stem}_{counter}{suffix}"
            new_path = organized_dir / new_name
            counter += 1
        
        try:
            shutil.move(str(filepath), str(new_path))
            return new_path
        except Exception as e:
            # If move fails, return original path
            self.console.print(f"[yellow]Warning: Could not organize file: {e}[/yellow]")
            return filepath
    
    def open_file_with_system_default(self, filepath: Union[str, Path]) -> bool:
        """
        Open file with system default application.
        
        Args:
            filepath: Path to file to open
            
        Returns:
            True if file was opened successfully, False otherwise
        """
        filepath = Path(filepath)
        
        if not filepath.exists():
            self.display_error(f"File not found: {filepath}")
            return False
        
        try:
            system = platform.system()
            
            if system == "Windows":
                os.startfile(str(filepath))
            elif system == "Darwin":  # macOS
                subprocess.run(["open", str(filepath)], check=True)
            else:  # Linux and other Unix-like systems
                subprocess.run(["xdg-open", str(filepath)], check=True)
            
            return True
            
        except Exception as e:
            self.display_error(f"Failed to open file: {e}")
            return False
    
    def create_output_directory(self, base_path: Union[str, Path]) -> Path:
        """
        Create output directory with proper structure.
        
        Args:
            base_path: Base path for output directory
            
        Returns:
            Created directory path
        """
        base_path = Path(base_path)
        
        # Create main output directory
        base_path.mkdir(parents=True, exist_ok=True)
        
        # Create subdirectories for organization - backend status based
        subdirs = ["success", "failed", "other", "temp"]
        for subdir in subdirs:
            (base_path / subdir).mkdir(exist_ok=True)
        
        return base_path
    
    def cleanup_temp_files(self, temp_dir: Union[str, Path], max_age_hours: int = 24) -> int:
        """
        Clean up temporary files older than specified age.
        
        Args:
            temp_dir: Directory containing temporary files
            max_age_hours: Maximum age in hours for temp files
            
        Returns:
            Number of files cleaned up
        """
        temp_dir = Path(temp_dir)
        
        if not temp_dir.exists():
            return 0
        
        cleaned_count = 0
        max_age_seconds = max_age_hours * 3600
        current_time = datetime.now().timestamp()
        
        try:
            for file_path in temp_dir.iterdir():
                if file_path.is_file():
                    file_age = current_time - file_path.stat().st_mtime
                    if file_age > max_age_seconds:
                        file_path.unlink()
                        cleaned_count += 1
        except Exception as e:
            self.display_warning(f"Error during cleanup: {e}")
        
        return cleaned_count
    
    def save_task_result(self, task_result: TaskResult, output_dir: Union[str, Path], 
                        format_type: str = "markdown", filename: Optional[str] = None,
                        organize: bool = True, open_file: bool = False) -> Optional[Path]:
        """
        Save task result to file with all formatting and organization options.
        
        Args:
            task_result: Task result to save
            output_dir: Output directory path
            format_type: Format for the output file
            filename: Optional custom filename
            organize: Whether to organize file into subdirectories
            open_file: Whether to open file with system default application
            
        Returns:
            Path to saved file, or None if save failed
        """
        try:
            # Ensure output directory exists
            output_dir = Path(output_dir)
            self.create_output_directory(output_dir)
            
            # Generate filename if not provided
            if not filename:
                filename = self.generate_result_filename(
                    task_result.task_id, format_type
                )
            
            # Format content based on type
            content = self.format_task_result(task_result, format_type)
            
            # Save to file
            filepath = output_dir / filename
            saved_path = self.save_to_file(content, filepath)
            
            # Organize file if requested
            if organize:
                saved_path = self.organize_result_file(saved_path, task_result)
            
            self.display_success(f"Result saved to: {saved_path}")
            
            # Open file if requested
            if open_file:
                self.open_file_with_system_default(saved_path)
            
            return saved_path
            
        except Exception as e:
            self.display_error(f"Failed to save task result: {e}")
            return None