from utils.logger import logger
import yaml
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Type, TypeVar, Union

T = TypeVar("T", bound="Config")

# -----------------------------------------
# Single default config
# -----------------------------------------
_DEFAULT_CONFIG: Dict[str, Any] = {
    "weights": {
        "sections": {"readability": 0.25, "efficiency": 0.25, "maintainability": 0.25, "security": 0.25},
        "file_composite": {"loc": 0.2, "tokens": 0.4, "ast_nodes": 0.4},
        "readability": {
            "line_length_distribution": 0.12, "indentation_stability": 0.12,
            "identifier_style": 0.10, "comment_density": 0.15, "nesting_depth": 0.10,
            "blank_line_rhythm": 0.10, "annotation_consistency": 0.15,
            "string_formatting_consistency": 0.16,
        },
        "efficiency": {
            "cyclomatic_complexity": 0.4, "redundant_code": 0.3, "dead_code": 0.2,
            "temporary_object_count": 0.05, "allocation_density": 0.05,
        },
        "maintainability": {
            "coupling": 0.15, "cohesion": 0.15, "construction_chain_depth": 0.10,
            "api_surface_size": 0.10, "parameter_bloat": 0.15, "exception_hygiene": 0.10,
            "resource_management": 0.10, "mutable_defaults": 0.15,
        },
        "security": {"broken_cryptography": 0.5, "arbitrary_code_execution": 0.5},
    },
    "tuning": {
        "readability": {
            "thresholds": {
                "preferred_line_length": 120, "max_blank_lines": 2, "ideal_comment_ratio": 0.10,
                "comment_ratio_tolerance": 0.035, "max_feasible_nesting": 6, "min_function_size": 5,
            },
            "sensitivity": {
                "line_length": 0.01, "indent_stability": 1.0, "comment_density": 4.5,
                "blank_rhythm": 0.15, "nesting_depth": 1.2, "identifier_style": 2.5,
                "docstring_quality": 2.0, "annotation_consistency": 1.4, "string_format_consistency": 1.8,
            },
        },
        "efficiency": {
            "thresholds": {"avg_complexity_base": 10.0, "min_mass_for_duplication": 3},
            "sensitivity": {"cyclomatic_complexity": 0.2, "redundant_code": 0.4, "dead_code": 0.1},
            "flags": {"dead_code": {"flag_globals": False, "flag_class_public": False}},
        },
        "maintainability": {"thresholds": {"max_parameter_bloat": 6}, "sensitivity": {"parameter_bloat": 0.6}},
        "security": {"sensitivity": {"broken_cryptography": 0.7, "arbitrary_code_execution": 0.6}},
    },
}

# -----------------------------------------
# Dot-access wrapper
# -----------------------------------------
class ConfigNamespace:
    __slots__ = ("_data",)

    def __init__(self, data: Dict[str, Any]):
        self._data: Dict[str, Any] = data

    def __getattr__(self, key: str) -> Any:
        val: Union[Dict[str, Any], Any] = self._data.get(key)
        if isinstance(val, dict):
            # Wrap dict lazily, no extra memory upfront
            ns: ConfigNamespace = ConfigNamespace(val) # type: ignore
            self._data[key] = ns  # Replace dict with namespace in-place
            return ns

        if val is not None:
            return val

        raise AttributeError(f"No attribute '{key}' in config")

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

# -----------------------------------------
# Main Config Singleton
# -----------------------------------------
class Config:
    """
    Thread-safe singleton configuration manager.
    Loads 'pymetricor.yml' and merges in-place with _DEFAULT_CONFIG.
    Access metrics via dot notation:
        config.metrics.tuning.maintainability.thresholds.max_parameter_bloat
    """
    _instance: Optional["Config"] = None
    _lock: threading.Lock = threading.Lock()
    _config_path: Path = Path()

    def __new__(cls: Type[T], path: str = "pymetricor.yml") -> T:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)  # type: ignore
                    cls._instance._config_path = Path(path)
                    cls._instance._InitConfig(cls._instance._config_path)

        elif Path(path) != cls._instance._config_path:
            raise RuntimeError("Config already initialized with a different path")

        return cls._instance  # type: ignore

    def _InitConfig(self, path: Path) -> None:
        self._user_path: Path = path
        # Single default dict, modified in-place
        self._data: Dict[str, Any] = _DEFAULT_CONFIG
        self._LoadOrCreateFile()
        self.metrics: ConfigNamespace = ConfigNamespace(self._data)

    def _LoadOrCreateFile(self) -> None:
        if not self._user_path.exists():
            try:
                self._user_path.parent.mkdir(parents=True, exist_ok=True)
                with self._user_path.open("w", encoding="utf-8") as f:
                    yaml.safe_dump(self._data, f, sort_keys=False)
                logger.Info(f"[Config]: '{self._user_path}' created with default configuration")
            except Exception as e:
                logger.Fatal(f"[Config]: Failed to create default config '{self._user_path}': {e}")
            return

        try:
            with self._user_path.open("r", encoding="utf-8") as f:
                user_cfg: Dict[str, Any] = yaml.safe_load(f) or {}
            self._DeepMergeInto(self._data, user_cfg)
        except yaml.YAMLError as e:
            logger.Fatal(f"[Config]: Failed to parse YAML '{self._user_path}': {e}")

    def _DeepMergeInto(self, target: Dict[str, Any], override: Dict[str, Any]) -> None:
        for key, value in override.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                self._DeepMergeInto(target[key], value)  # type: ignore
            else:
                target[key] = value

    # ----------------------
    # Raw dict access if needed
    # ----------------------
    def AsDict(self) -> Dict[str, Any]:
        return self._data