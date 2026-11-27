from google import genai 
from google.genai import types 
from google.genai.errors import APIError
from typing import Dict, Optional, Any
import os 
import logging
from pathlib import Path


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('file_cache_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class FileCacheManager:
    """
    Manages cached file contents to avoid repeated reads of large files.
    Uses Gemini SDK's caching feature for efficient context management.
    """
    
    def __init__(self, client: genai.Client, ttl: str = "3600s"):
        """
        Initialize the file cache manager.
        
        Args:
            client: Gemini client instance
            ttl: Time-to-live for cached content (default: 1 hour)
        """
        self.client = client
        self.ttl = ttl
        self.cache_registry: Dict[str, str] = {}  # file_path -> cache_name
        self.cache_size_threshold = 5000  # Cache files larger than 5KB
        logger.info("FileCacheManager initialized")
    
    def should_cache(self, content: str) -> bool:
        """
        Determine if content should be cached based on size.
        
        Args:
            content: File content to evaluate
            
        Returns:
            bool: True if content should be cached
        """
        return len(content) >= self.cache_size_threshold
    
    def get_or_create_cache(
        self,
        file_path: str,
        content: str,
        system_instruction: Optional[str] = None
    ) -> Optional[str]:
        """
        Get existing cache or create new one for file content.
        
        Args:
            file_path: Path to the file being cached
            content: File content to cache
            system_instruction: Optional instruction for using this content
            
        Returns:
            Cache name if cached, None if not cached
        """
        # Check if already cached
        if file_path in self.cache_registry:
            logger.debug(f"Using existing cache for: {file_path}")
            return self.cache_registry[file_path]
        
        # Check if should cache
        if not self.should_cache(content):
            logger.debug(f"Content too small to cache: {file_path}")
            return None
        
        try:
            logger.info(f"Creating cache for: {file_path}")
            
            cached_content = self.client.caches.create(
                model='gemini-3.5-flash',
                config=types.CreateCachedContentConfig(
                    contents=[
                        types.Content(
                            role='user',
                            parts=[types.Part.from_text(content)]
                        )
                    ],
                    system_instruction=system_instruction or f"You are working with file: {file_path}",
                    display_name=f"file_cache_{Path(file_path).name}",
                    ttl=self.ttl,
                )
            )
            
            self.cache_registry[file_path] = cached_content.name
            logger.info(f"Cache created: {cached_content.name} for {file_path}")
            return cached_content.name
        
        except APIError as e:
            logger.error(f"Failed to create cache for {file_path}: {e.message}")
            return None
    
    def invalidate_cache(self, file_path: str):
        """
        Remove file from cache registry.
        
        Args:
            file_path: Path to file to invalidate
        """
        if file_path in self.cache_registry:
            logger.info(f"Invalidating cache for: {file_path}")
            del self.cache_registry[file_path]
    
    def clear_all_caches(self):
        """Clear all cached content."""
        logger.info("Clearing all caches")
        self.cache_registry.clear()
    
    def get_cache_stats(self) -> Dict[str, Any]:
        """Get statistics about cached files."""
        return {
            "total_cached_files": len(self.cache_registry),
            "cached_files": list(self.cache_registry.keys())
        }