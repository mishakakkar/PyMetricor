# My stuff
from utils.logger import logger

# Python stuff
import toml
import threading
from typing import Any, Dict, Optional, Type, TypeVar

# Generic type for the Singleton instance
T = TypeVar("T", bound="Config")

class Config:
    '''
    Thread safe Singleton configuration manager.
    Loads 'pymetricor.toml' and merges with internal defaults.
    '''
    _instance: Optional["Config"] = None
    _lock: threading.Lock         = threading.Lock()

    def __new__(cls: Type[T], path: str = "pymetricor.toml") -> T:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls) # type: ignore
                    # Initialize only once
                    cls._instance._InitConfig(path)

        return cls._instance # type: ignore

    # vvv Internal Functions vvv
    def _InitConfig(self, path: str) -> None:
        self._user_path: str = path
        
        # vvv Internal Defaults vvv
        self._data: Dict[str, Any] = {
            "Lexing": {
                "preferred_line_length": 120,
                "max_blank_lines": 2,
                "ideal_comment_ratio": 0.10,
                "comment_ratio_tolerance": 0.035,
            },
            "Weights": {
                "readability": 0.40,
                "efficiency": 0.30,
                "maintainability": 0.30
            },
            "Thresholds": {
                "max_acceptable_indent_level": 4,
                "max_file_errors": 10
            }
        }

        self._Load()

    def _Load(self) -> None:
        user_cfg: Dict[str, Any] = self._LoadToml(self._user_path)
        if user_cfg:
            self._DeepMergeInto(self._data, user_cfg)

    def _LoadToml(self, path: str) -> Dict[str, Any]:
        try:
            return toml.load(path)
        except FileNotFoundError:
            logger.Info(f"[Config]: '{path}' not found, using default configuration")
            return {}
        except toml.TomlDecodeError as e:
            logger.Fatal(f"[Config]: Failed to parse TOML '{path}': {e}")
            return {} # Unreachable due to Fatal

    def _DeepMergeInto(self, target: Dict[str, Any], override: Dict[str, Any]) -> None:
        for key, value in override.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                self._DeepMergeInto(target[key], value) # type: ignore
            else:
                target[key] = value

    # vvv Main Functions vvv
    def Get(self, section: str, key: Optional[str] = None, default: Any = None) -> Any:
        '''Retrieve a section or a specific key within a section.'''
        section_data: Dict[str, Any] = self._data.get(section, {})
        if key is None:
            return section_data
        return section_data.get(key, default)

    def AsDict(self) -> Dict[str, Any]:
        '''Returns a copy of the configuration data.'''
        return self._data.copy()