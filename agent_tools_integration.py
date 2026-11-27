# backend/tools/agent_tools_integration.py (FINAL CORRECTED VERSION)

"""
Integration of enhanced file system tools with the dynamic agent orchestrator.
Provides all tools as Gemini API Tool objects.
"""
from google import genai
from google.genai import types
from file_system_tools import FileSystemTools
from typing import Dict, List, Any, Optional
from datetime import datetime

class AgentToolsManager:
    """Manages all tools available to AI agents."""
    
    def __init__(
        self, 
        workspace_root: str = "./agent_workspace",
        client: Optional[genai.Client] = None 
        ):
        self.client = client or genai.Client()
        self.fs_tools = FileSystemTools(
            workspace_root=workspace_root,
            client=self.client,
            use_sdk_files=True,
            use_sdk_cache=True
        )
        self.tool_execution_log = []
        
        print("✓ Agent Tools Manager initialized")
    
    def get_tool_declarations(self, include_search: bool = False) -> List[types.Tool]:
        """
        Get tool declarations for the Gemini API.
        
        By default, returns only function declarations. Set include_search=True
        to also include the Google Search grounding tool. Note: Some models do
        not support mixing function calling with search grounding in the same
        request.
        """
        
        # Create all function declarations
        function_declarations = [
            # =========================================================
            # File Operations
            # =========================================================
            types.FunctionDeclaration(
                name="create_file",
                description="Create a new file with content. Use this to write code files, configuration files, documentation, etc.",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace (e.g., 'src/main.py')"
                        ),
                        "content": types.Schema(
                            type="STRING",
                            description="Complete file content to write"
                        ),
                        "overwrite": types.Schema(
                            type="BOOLEAN",
                            description="Whether to overwrite if file exists"
                        )
                    },
                    required=["path", "content"]
                )
            ),
            
            types.FunctionDeclaration(
                name="read_file",
                description="Read the contents of an existing file",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        )
                    },
                    required=["path"]
                )
            ),
            
            types.FunctionDeclaration(
                name="update_file",
                description="Update an existing file (replace, append, or prepend content)",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        ),
                        "content": types.Schema(
                            type="STRING",
                            description="Content to add/replace"
                        ),
                        "mode": types.Schema(
                            type="STRING",
                            enum=["replace", "append", "prepend"],
                            description="How to update the file"
                        )
                    },
                    required=["path", "content"]
                )
            ),
            
            types.FunctionDeclaration(
                name="delete_file",
                description="Delete a file",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        )
                    },
                    required=["path"]
                )
            ),
            
            # =========================================================
            # Directory Operations
            # =========================================================
            types.FunctionDeclaration(
                name="create_directory",
                description="Create a new directory",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="Directory path relative to workspace"
                        ),
                        "parents": types.Schema(
                            type="BOOLEAN",
                            description="Create parent directories if needed"
                        )
                    },
                    required=["path"]
                )
            ),
            
            types.FunctionDeclaration(
                name="list_directory",
                description="List contents of a directory",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="Directory path relative to workspace"
                        ),
                        "recursive": types.Schema(
                            type="BOOLEAN",
                            description="List recursively"
                        ),
                        "include_hidden": types.Schema(
                            type="BOOLEAN",
                            description="Include hidden files"
                        )
                    }
                )
            ),
            
            # =========================================================
            # Project Structure
            # =========================================================
            types.FunctionDeclaration(
                name="create_project_structure",
                description="Create a complete project structure with multiple directories and files at once",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "project_name": types.Schema(
                            type="STRING",
                            description="Name of the project"
                        ),
                        "structure": types.Schema(
                            type="OBJECT",
                            description="Project structure with 'directories' and 'files'"
                        )
                    },
                    required=["project_name", "structure"]
                )
            ),
            
            types.FunctionDeclaration(
                name="get_project_tree",
                description="Get a tree view of the project structure",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="Root path for tree view"
                        ),
                        "max_depth": types.Schema(
                            type="INTEGER",
                            description="Maximum depth to traverse"
                        )
                    }
                )
            ),
            
            types.FunctionDeclaration(
                name="get_file_info",
                description="Get detailed information about a file",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        )
                    },
                    required=["path"]
                )
            ),

            # =========================================================
            # SDK File Upload Integration
            # =========================================================
            types.FunctionDeclaration(
                name="upload_to_sdk",
                description="Upload a large file to SDK for efficient reuse across requests. Useful for images, PDFs, videos, audio files, or large documents.",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        ),
                        "display_name": types.Schema(
                            type="STRING",
                            description="Optional display name for the file"
                        )
                    },
                    required=["path"]
                )
            ),
            
            types.FunctionDeclaration(
                name="file_to_part",
                description="Convert a file to SDK Part format for use in AI requests. Automatically handles small files (inline) and large files (SDK upload).",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "path": types.Schema(
                            type="STRING",
                            description="File path relative to workspace"
                        ),
                        "auto_upload": types.Schema(
                            type="BOOLEAN",
                            description="Automatically upload large files to SDK"
                        )
                    },
                    required=["path"]
                )
            ),
            
            types.FunctionDeclaration(
                name="list_uploaded_files",
                description="List all files currently uploaded to SDK",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={}
                )
            ),
            
            # =========================================================
            # SDK Caching Integration
            # =========================================================
            types.FunctionDeclaration(
                name="create_cache",
                description="Cache content using SDK's caching API for repeated use. Reduces costs and improves performance for frequently accessed content.",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "cache_key": types.Schema(
                            type="STRING",
                            description="Unique key to identify this cache"
                        ),
                        "contents": types.Schema(
                            type="STRING",
                            description="Content to cache (large documents, context, etc.)"
                        ),
                        "ttl": types.Schema(
                            type="STRING",
                            description="Time to live (e.g., '3600s' for 1 hour)"
                        ),
                        "system_instruction": types.Schema(
                            type="STRING",
                            description="Optional system instruction to cache with content"
                        )
                    },
                    required=["cache_key", "contents"]
                )
            ),
            
            types.FunctionDeclaration(
                name="get_cache",
                description="Get details about a cached content",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "cache_key": types.Schema(
                            type="STRING",
                            description="Cache key used when creating the cache"
                        )
                    },
                    required=["cache_key"]
                )
            ),
            
            types.FunctionDeclaration(
                name="list_caches",
                description="List all active caches",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={}
                )
            ),
            
            # =========================================================
            # Bash Command Execution
            # =========================================================
            types.FunctionDeclaration(
                name="bash",
                description="Execute a bash command",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "command": types.Schema(
                            type="STRING",
                            description="Shell command to execute"
                        ),
                        "path": types.Schema(
                            type="STRING",
                            description="Working directory for the command"
                        ),
                        "timeout": types.Schema(
                            type="INTEGER",
                            description="Command timeout in seconds"
                        )
                    },
                    required=["command"]
                )
            ),
            
            # =========================================================
            # Git Operations
            # =========================================================
            types.FunctionDeclaration(
                name="git_operations",
                description="Perform git operations",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "operation": types.Schema(
                            type="STRING",
                            description="Git operation (init, status, add, commit, push, pull, etc.)"
                        ),
                        "args": types.Schema(
                            type="STRING",
                            description="Space-separated arguments for the git command"
                        ),
                        "path": types.Schema(
                            type="STRING",
                            description="Repository path"
                        )
                    },
                    required=["operation"]
                )
            ),
            
            # =========================================================
            # Grep File Search
            # =========================================================
            types.FunctionDeclaration(
                name="grep_files",
                description="Search for a pattern in files",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "pattern": types.Schema(
                            type="STRING",
                            description="Search pattern (regex)"
                        ),
                        "full_search_path": types.Schema(
                            type="STRING",
                            description="Path to search in"
                        ),
                        "recursive": types.Schema(
                            type="BOOLEAN",
                            description="Whether to search recursively"
                        ),
                        "ignore_case": types.Schema(
                            type="BOOLEAN",
                            description="Case-insensitive search"
                        ),
                        "max_results": types.Schema(
                            type="INTEGER",
                            description="Maximum number of results"
                        )
                    },
                    required=["pattern"]
                )
            ),
            
            # =========================================================
            # Glob Search
            # =========================================================
            types.FunctionDeclaration(
                name="glob_search",
                description="Find files matching a glob pattern",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "pattern": types.Schema(
                            type="STRING",
                            description="Glob pattern (e.g., '*.py', '**/*.json')"
                        ),
                        "path": types.Schema(
                            type="STRING",
                            description="Path to search in"
                        ),
                        "recursive": types.Schema(
                            type="BOOLEAN",
                            description="Search recursively"
                        )
                    },
                    required=["pattern"]
                )
            ),
            
            # =========================================================
            # Batch Operations
            # =========================================================
            types.FunctionDeclaration(
                name="execute_batch",
                description="Execute multiple tasks in parallel",
                parameters=types.Schema(
                    type="OBJECT",
                    properties={
                        "tasks": types.Schema(
                            type="STRING",
                            description="JSON string with list of task objects"
                        ),
                        "allowed_tools": types.Schema(
                            type="ARRAY",
                            items=types.Schema(type="STRING"),
                            description="List of allowed tools"
                        ),
                        "full_search_path": types.Schema(
                            type="STRING",
                            description="Default path for operations"
                        ),
                        "max_workers": types.Schema(
                            type="INTEGER",
                            description="Maximum parallel workers"
                        )
                    },
                    required=["tasks"]
                )
            ),

            
        ]
        
        # Wrap all function declarations in a Tool object
        tools: List[types.Tool] = [types.Tool(function_declarations=function_declarations)]

        if include_search:
            tools.append(types.Tool(google_search={}))

        return tools
    
    def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict:
        """Execute a tool with given arguments."""
        tool_map = {
            # Core file operations
            "create_file": self.fs_tools.create_file,
            "read_file": self.fs_tools.read_file,
            "update_file": self.fs_tools.update_file,
            "delete_file": self.fs_tools.delete_file,

            # Directory operations
            "create_directory": self.fs_tools.create_directory,
            "list_directory": self.fs_tools.list_directory,

            # Project Structure
            "create_project_structure": self.fs_tools.create_project_structure,
            "get_project_tree": self.fs_tools.get_project_tree,
            "get_file_info": self.fs_tools.get_file_info,

            # SDK file integration
            "upload_to_sdk": self.fs_tools.upload_to_sdk,
            "file_to_part": self.fs_tools.file_to_part,
            "list_uploaded_files": self.fs_tools.list_uploaded_files,

            # SDK caching
            "create_cache": self.fs_tools.create_cache,
            "get_cache": self.fs_tools.get_cache,
            "list_caches": self.fs_tools.list_caches,

            # Command execution
            "bash": self.fs_tools.bash,
            "git_operations": self.fs_tools.git_operations,

            # Search
            "grep_files": self.fs_tools.grep_files,
            "glob_search": self.fs_tools.glob_search,

            # Batch operations
            "execute_batch": self.fs_tools.execute_batch
        }
        
        if tool_name not in tool_map:
            return {"success": False, "error": f"Unknown tool: {tool_name}"}
        
        try:
            result = tool_map[tool_name](**arguments)

            self.tool_execution_log.append({
                "tool": tool_name,
                "arguments": arguments,
                "result": result,
                "timestamp": datetime.now().isoformat()
            })
            return result
        except Exception as e:
            return {"success": False, "error": f"Tool execution failed: {str(e)}"}
    
    def get_workspace_path(self) -> str:
        """Get the absolute workspace path."""
        return str(self.fs_tools.workspace_root)

    def get_execution_log(self, limit: Optional[int] = None) -> List[Dict]:
        """Get tool execution log."""
        if limit:
            return self.tool_execution_log[-limit:]
        return self.tool_execution_log

