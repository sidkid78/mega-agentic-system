"""
File System Tools for AI Agents

Provides safe, sandboxed file operations, bash execution, git operations,
and search capabilities for AI agents building software.
"""

from pathlib import Path
from typing import Optional, List, Dict, Union, Any
import json
import shutil
import subprocess
import re
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import os


class FileSystemTools:
    """
    Comprehensive development tools for AI agents.
    
    All operations are sandboxed to a workspace directory for safety.
    """
    
    # Rate limiting constants to prevent excessive API usage
    MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB per file
    MAX_TOTAL_READ_SIZE = 50 * 1024 * 1024  # 50MB total in one operation
    MAX_FILES_TO_SCAN = 500  # Maximum files to scan in directory operations
    MAX_RESULTS_RETURNED = 100  # Maximum items to return in response (prevents huge JSON)
    MAX_BASH_OUTPUT_CHARS = 100_000  # Cap bash output to avoid token limits (approx 25k tokens)
    
    def __init__(self, workspace_root: str = "."):
        """Initialize with workspace root directory."""
        self.workspace_root = Path(workspace_root).resolve()
        self.workspace_root.mkdir(exist_ok=True, parents=True)
        self.operations_log = []
        
        if self.workspace_root:
            print(f"[OK] File System Tools initialized")
            print(f"  Workspace: {self.workspace_root}")
            print(f"  Rate Limits: {self.MAX_FILE_SIZE // 1024 // 1024}MB per file, {self.MAX_FILES_TO_SCAN} files scan, {self.MAX_RESULTS_RETURNED} results max")
    
    def _resolve_path(self, path: str) -> Path:
        """Resolve path within workspace (security check)."""
        full_path = (self.workspace_root / path).resolve()
        
        # Security: Ensure path is within workspace
        if not str(full_path).startswith(str(self.workspace_root)):
            raise ValueError(f"Path '{path}' escapes workspace")
        
        return full_path
    
    def _log_operation(self, operation: str, details: Dict):
        """Log an operation for tracking."""
        self.operations_log.append({
            "timestamp": datetime.now().isoformat(),
            "operation": operation,
            **details
        })
    
    # =========================================================================
    # File Operations
    # =========================================================================
    
    def create_file(self, path: str, content: str, overwrite: bool = False) -> Dict:
        """Create a new file with content."""
        try:
            full_path = self._resolve_path(path)
            
            if full_path.exists() and not overwrite:
                return {"success": False, "error": f"File exists: {path}"}
            
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content, encoding='utf-8')
            
            self._log_operation("create_file", {"path": path, "size": len(content)})
            
            return {
                "success": True,
                "path": str(full_path),
                "size": len(content)
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def read_file(
        self,
        path: str,
        start_line: Optional[int] = None,
        end_line: Optional[int] = None,
    ) -> Dict:
        """Read file contents with optional line range selection.

        Line numbers are 1-indexed and inclusive on both ends.
        Omitting both start_line and end_line returns the entire file.
        Omitting end_line reads from start_line to end of file.
        Omitting start_line reads from the beginning up to end_line.

        Args:
            path:       Path to the file (relative to workspace root).
            start_line: First line to return (1-indexed, inclusive).
            end_line:   Last line to return (1-indexed, inclusive).

        Returns:
            Dict with keys:
                success      - bool
                path         - resolved absolute path
                content      - text of the requested range (or full file)
                size         - character count of returned content
                total_lines  - total lines in the file
                start_line   - actual first line returned (1-indexed)
                end_line     - actual last line returned (1-indexed)
                lines_returned - number of lines in the returned content
        """
        try:
            full_path = self._resolve_path(path)

            if not full_path.exists():
                return {"success": False, "error": f"File not found: {path}"}

            file_size = full_path.stat().st_size
            if file_size > self.MAX_FILE_SIZE:
                return {
                    "success": False,
                    "error": (
                        f"File too large ({file_size // 1024 // 1024}MB). "
                        f"Maximum: {self.MAX_FILE_SIZE // 1024 // 1024}MB. "
                        f"Use start_line/end_line to read a specific section."
                    ),
                }

            full_content = full_path.read_text(encoding="utf-8")
            lines = full_content.splitlines(keepends=True)
            total_lines = len(lines)

            slice_start = max((start_line or 1) - 1, 0)
            slice_end = min(end_line, total_lines) if end_line is not None else total_lines

            if start_line is not None and start_line > total_lines:
                return {
                    "success": False,
                    "error": f"start_line {start_line} exceeds file length ({total_lines} lines).",
                }

            if end_line is not None and end_line < (start_line or 1):
                return {
                    "success": False,
                    "error": f"end_line ({end_line}) must be >= start_line ({start_line or 1}).",
                }

            selected = lines[slice_start:slice_end]
            content = "".join(selected)
            actual_start = slice_start + 1
            actual_end = slice_start + len(selected)

            return {
                "success": True,
                "path": str(full_path),
                "content": content,
                "size": len(content),
                "total_lines": total_lines,
                "start_line": actual_start,
                "end_line": actual_end,
                "lines_returned": len(selected),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def read_multiple_files(self, paths: List[str]) -> Dict:
        """Read multiple files in a single call, returning all contents.

        Reads files concurrently using a thread pool. Files that fail
        (not found, too large, permission denied) are included in the
        result with their error rather than aborting the whole batch.

        Args:
            paths: List of file paths relative to workspace root.

        Returns:
            Dict with keys:
                success     - True if at least one file was read successfully
                files       - dict mapping path -> read_file result dict
                total_size  - combined character count of successful reads
                read_count  - number of files successfully read
                error_count - number of files that failed
        """
        if not paths:
            return {"success": False, "error": "No paths provided."}

        results: Dict[str, Dict] = {}

        def _read_one(p: str) -> tuple:
            return p, self.read_file(p)

        with ThreadPoolExecutor(max_workers=min(len(paths), 8)) as pool:
            futures = {pool.submit(_read_one, p): p for p in paths}
            for future in as_completed(futures):
                path, result = future.result()
                results[path] = result

        read_count  = sum(1 for r in results.values() if r.get("success"))
        error_count = len(results) - read_count
        total_size  = sum(r.get("size", 0) for r in results.values() if r.get("success"))

        self._log_operation("read_multiple_files", {
            "paths": paths,
            "read_count": read_count,
            "error_count": error_count,
        })

        return {
            "success":    read_count > 0,
            "files":      results,
            "total_size": total_size,
            "read_count": read_count,
            "error_count": error_count,
        }

    def update_file(self, path: str, content: str, mode: str = "replace") -> Dict:
        """Update file (replace, append, prepend, or patch).
        
        Modes:
        - replace: Replace entire file content
        - append: Add content to end of file  
        - prepend: Add content to beginning of file
        - patch: Parse diff format and apply search-and-replace
        
        Patch format:
        <<<<
        original text to find
        ====
        replacement text
        >>>>
        
        Multiple patches can be specified in sequence.
        """
        try:
            full_path = self._resolve_path(path)
            
            if not full_path.exists():
                return {"success": False, "error": f"File not found: {path}"}
            
            existing = full_path.read_text(encoding='utf-8')
            
            if mode == "append":
                new_content = existing + content
            elif mode == "prepend":
                new_content = content + existing
            elif mode == "patch":
                new_content = existing
                patches_applied = 0
                errors = []
                
                patch_pattern = r'<<<<\s*\n(.*?)\n====\s*\n(.*?)\n>>>>'
                patches = re.findall(patch_pattern, content, re.DOTALL)
                
                if not patches:
                    return {
                        "success": False, 
                        "error": "No valid patches found. Use format: <<<<\\noriginal\\n====\\nreplacement\\n>>>>"
                    }
                
                for original, replacement in patches:
                    original_normalized = original.strip()
                    
                    if original_normalized in new_content:
                        new_content = new_content.replace(original_normalized, replacement.strip(), 1)
                        patches_applied += 1
                    else:
                        errors.append(f"Could not find: {original_normalized[:50]}...")
                
                if patches_applied == 0:
                    return {
                        "success": False,
                        "error": f"No patches applied. {'; '.join(errors)}"
                    }
                
                if errors:
                    full_path.write_text(new_content, encoding='utf-8')
                    self._log_operation("update_file", {"path": path, "mode": mode, "patches": patches_applied})
                    return {
                        "success": True, 
                        "path": str(full_path),
                        "patches_applied": patches_applied,
                        "warnings": errors
                    }
            else:
                new_content = content
            
            full_path.write_text(new_content, encoding='utf-8')
            self._log_operation("update_file", {"path": path, "mode": mode})
            
            return {"success": True, "path": str(full_path)}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def delete_file(self, path: str) -> Dict:
        """Delete a file."""
        try:
            full_path = self._resolve_path(path)
            
            if not full_path.exists():
                return {"success": False, "error": f"File not found: {path}"}
            
            full_path.unlink()
            self._log_operation("delete_file", {"path": path})
            
            return {"success": True, "path": str(full_path)}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    # =========================================================================
    # Directory Operations
    # =========================================================================
    
    def create_directory(self, path: str, parents: bool = True) -> Dict:
        """Create a directory."""
        try:
            full_path = self._resolve_path(path)
            full_path.mkdir(parents=parents, exist_ok=True)
            self._log_operation("create_directory", {"path": path})
            return {"success": True, "path": str(full_path)}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def list_directory(
        self,
        path: str = ".",
        recursive: bool = False,
        include_hidden: bool = False
    ) -> Dict:
        """List directory contents with file limit protection."""
        try:
            full_path = self._resolve_path(path)
            
            if not full_path.exists():
                return {"success": False, "error": f"Directory not found: {path}"}
            
            items = []
            pattern = "**/*" if recursive else "*"
            file_count = 0
            
            for item in full_path.glob(pattern):
                if not include_hidden and item.name.startswith('.'):
                    continue
                
                file_count += 1
                if file_count > self.MAX_FILES_TO_SCAN:
                    return {
                        "success": False,
                        "error": f"Too many files ({file_count}+). Maximum: {self.MAX_FILES_TO_SCAN}. Use more specific path or pattern."
                    }
                
                rel_path = item.relative_to(self.workspace_root)
                items.append({
                    "path": str(rel_path),
                    "name": item.name,
                    "type": "directory" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else None
                })
            
            total_found = len(items)
            truncated = total_found > self.MAX_RESULTS_RETURNED
            if truncated:
                items = items[:self.MAX_RESULTS_RETURNED]
            
            return {
                "success": True,
                "path": str(full_path),
                "items": items,
                "count": len(items),
                "total_found": total_found,
                "truncated": truncated,
                "message": f"Showing {len(items)} of {total_found} items. Use more specific path to see all." if truncated else None
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def create_project_structure(self, project_name: str, structure: Dict) -> Dict:
        """Create a complete project structure from a specification."""
        try:
            created_items = []
            
            for dir_path in structure.get("directories", []):
                full_dir = f"{project_name}/{dir_path}"
                result = self.create_directory(full_dir)
                if result["success"]:
                    created_items.append({"type": "directory", "path": full_dir})
            
            for file_path, content in structure.get("files", {}).items():
                full_file = f"{project_name}/{file_path}"
                result = self.create_file(full_file, content)
                if result["success"]:
                    created_items.append({"type": "file", "path": full_file})
            
            self._log_operation("create_project_structure", {
                "project_name": project_name,
                "items_created": len(created_items)
            })
            
            return {
                "success": True,
                "project_name": project_name,
                "created_items": created_items
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def get_project_tree(
        self,
        path: str = ".",
        max_depth: int = 5,
        exclude: Optional[List[str]] = None
    ) -> Dict:
        """Get a tree view of the project structure."""
        try:
            full_path = self._resolve_path(path)
            
            if exclude is None:
                exclude = ["node_modules", "__pycache__", ".git", ".next", ".venv", "venv", "dist", "build"]
            
            def build_tree(dir_path: Path, depth: int = 0) -> List[Dict]:
                if depth >= max_depth:
                    return []
                items = []
                try:
                    for item in sorted(dir_path.iterdir()):
                        if item.name in exclude or item.name.startswith('.'):
                            continue
                        rel_path = item.relative_to(self.workspace_root)
                        node = {
                            "name": item.name,
                            "path": str(rel_path),
                            "type": "directory" if item.is_dir() else "file"
                        }
                        if item.is_dir():
                            node["children"] = build_tree(item, depth + 1)
                        else:
                            node["size"] = item.stat().st_size
                        items.append(node)
                except PermissionError:
                    pass
                return items
            
            tree = build_tree(full_path)
            return {"success": True, "path": str(full_path), "tree": tree}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def get_file_info(self, path: str) -> Dict:
        """Get detailed information about a file."""
        try:
            full_path = self._resolve_path(path)
            
            if not full_path.exists():
                return {"success": False, "error": f"File not found: {path}"}
            
            stat = full_path.stat()
            info = {
                "success": True,
                "path": str(full_path),
                "name": full_path.name,
                "size": stat.st_size,
                "created": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "is_file": full_path.is_file(),
                "is_directory": full_path.is_dir()
            }
            
            if full_path.is_file():
                content = full_path.read_text(encoding='utf-8')
                info["lines"] = len(content.splitlines())
                info["extension"] = full_path.suffix
            
            return info
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    # =========================================================================
    # Bash & Git
    # =========================================================================
    
    def bash(self, command: str, path: str = ".", timeout: int = 30) -> Dict:
        """Execute bash command. CI=true is set to skip interactive prompts."""
        try:
            full_path = self._resolve_path(path)
            env = os.environ.copy()
            env['CI'] = 'true'
            
            result = subprocess.run(
                command,
                shell=True,
                cwd=str(full_path),
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout,
                env=env
            )
            
            self._log_operation("bash", {"command": command, "path": path})
            
            stdout = result.stdout
            stderr = result.stderr
            truncated = False
            message = None

            if len(stdout) > self.MAX_BASH_OUTPUT_CHARS:
                stdout = stdout[:self.MAX_BASH_OUTPUT_CHARS] + "\n... [Output truncated] ..."
                truncated = True
            if len(stderr) > self.MAX_BASH_OUTPUT_CHARS:
                stderr = stderr[:self.MAX_BASH_OUTPUT_CHARS] + "\n... [Error output truncated] ..."
                truncated = True
            if truncated:
                message = f"Output truncated to {self.MAX_BASH_OUTPUT_CHARS} characters."

            return {
                "success": result.returncode == 0,
                "stdout": stdout,
                "stderr": stderr,
                "returncode": result.returncode,
                "truncated": truncated,
                "message": message
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"Command timed out after {timeout}s"}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def git_operations(self, operation: str, path: str = ".", **kwargs) -> Dict:
        """Perform git operations."""
        git_commands = {
            "init": "git init",
            "status": "git status",
            "add": f"git add {kwargs.get('files', '.')}",
            "commit": f"git commit -m \"{kwargs.get('message', 'Update')}\"",
            "branch": f"git checkout -b {kwargs.get('name', 'feature')}",
            "checkout": f"git checkout {kwargs.get('branch', 'main')}",
            "push": "git push",
            "pull": "git pull"
        }
        if operation not in git_commands:
            return {"success": False, "error": f"Unknown git operation: {operation}"}
        return self.bash(git_commands[operation], path)
    
    # =========================================================================
    # Search Operations
    # =========================================================================
    
    def grep_files(
        self,
        pattern: str,
        path: str = ".",
        file_pattern: str = "*",
        case_sensitive: bool = False
    ) -> Dict:
        """Search for pattern in files with size and count limits."""
        try:
            full_path = self._resolve_path(path)
            matches = []
            flags = 0 if case_sensitive else re.IGNORECASE
            regex = re.compile(pattern, flags)
            file_count = 0
            total_bytes_read = 0
            
            for file_path in full_path.rglob(file_pattern):
                if file_path.is_file():
                    file_count += 1
                    if file_count > self.MAX_FILES_TO_SCAN:
                        return {"success": False, "error": f"Too many files to scan ({file_count}+). Maximum: {self.MAX_FILES_TO_SCAN}."}
                    try:
                        file_size = file_path.stat().st_size
                        if file_size > self.MAX_FILE_SIZE:
                            continue
                        total_bytes_read += file_size
                        if total_bytes_read > self.MAX_TOTAL_READ_SIZE:
                            return {"success": False, "error": "Total read size exceeded. Use more specific path."}
                        content = file_path.read_text(encoding='utf-8')
                        file_matches = [
                            {"line_number": i, "line": line.strip()}
                            for i, line in enumerate(content.split('\n'), 1)
                            if regex.search(line)
                        ]
                        if file_matches:
                            matches.append({"file": str(file_path.relative_to(self.workspace_root)), "matches": file_matches})
                    except:
                        continue
            
            total_matches = len(matches)
            truncated = total_matches > self.MAX_RESULTS_RETURNED
            if truncated:
                matches = matches[:self.MAX_RESULTS_RETURNED]
            
            return {
                "success": True,
                "pattern": pattern,
                "matches": matches,
                "total_files": len(matches),
                "total_matches_found": total_matches,
                "files_scanned": file_count,
                "bytes_read": total_bytes_read,
                "truncated": truncated,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def glob_search(self, pattern: str, path: str = ".") -> Dict:
        """Search for files matching glob pattern."""
        try:
            full_path = self._resolve_path(path)
            matches = [
                {
                    "path": str(file_path.relative_to(self.workspace_root)),
                    "name": file_path.name,
                    "type": "directory" if file_path.is_dir() else "file"
                }
                for file_path in full_path.glob(pattern)
            ]
            return {"success": True, "pattern": pattern, "matches": matches, "count": len(matches)}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def execute_batch(
        self,
        tasks: str,
        allowed_tools: Optional[List[str]] = None,
        full_search_path: str = ".",
        max_workers: int = 4
    ) -> Dict:
        """Execute multiple tasks in parallel. tasks is a JSON string list of {operation, args} dicts."""
        try:
            task_list = json.loads(tasks)
            if not isinstance(task_list, list):
                return {"success": False, "error": "Tasks must be a JSON list."}
            
            operation_map = {
                "create_file": self.create_file,
                "read_file": self.read_file,
                "read_multiple_files": self.read_multiple_files,
                "update_file": self.update_file,
                "delete_file": self.delete_file,
                "create_directory": self.create_directory,
                "list_directory": self.list_directory,
                "bash": self.bash,
                "git_operations": self.git_operations,
                "grep_files": self.grep_files,
                "glob_search": self.glob_search,
                "get_file_info": self.get_file_info,
                "create_project_structure": self.create_project_structure,
                "get_project_tree": self.get_project_tree,
            }
            
            if allowed_tools:
                operation_map = {k: v for k, v in operation_map.items() if k in allowed_tools}
            
            results = []
            
            def execute_task(task_dict):
                operation = task_dict.get("operation")
                args = task_dict.get("args", {})
                if "path" not in args and operation in ["bash", "git_operations", "glob_search"]:
                    args["path"] = full_search_path
                if operation not in operation_map:
                    return {"task": task_dict, "success": False, "error": f"Unknown operation: {operation}"}
                try:
                    return {"task": task_dict, **operation_map[operation](**args)}
                except Exception as e:
                    return {"task": task_dict, "success": False, "error": str(e)}
            
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = [executor.submit(execute_task, task) for task in task_list]
                for future in as_completed(futures):
                    results.append(future.result())
            
            successes = sum(1 for r in results if r.get("success"))
            failures = len(results) - successes
            
            self._log_operation("execute_batch", {"total_tasks": len(task_list), "successes": successes, "failures": failures})
            
            return {
                "success": failures == 0,
                "results": results,
                "total_tasks": len(task_list),
                "successes": successes,
                "failures": failures,
            }
        except json.JSONDecodeError:
            return {"success": False, "error": "Invalid JSON in tasks parameter"}
        except Exception as e:
            return {"success": False, "error": str(e)}
        
    