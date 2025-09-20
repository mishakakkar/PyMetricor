# Python stuff
import toml
import threading

# My stuff
from utils import logger

class Config:
    _instance = None
    _lock     = threading.Lock()

    def __new__(cls, path = "pymetricor.toml"):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._InitConfig(path)
        return cls._instance

    def _InitConfig(self, path: str) -> None:
        self.userPath = path

        self.config = {
            "Lexing": {
                "tab_size": 4,
                "allow_tabs": False
            },
            "Weights": {
                "readability": 0.3,
                "efficiency": 0.4,
                "security": 0.3
            }
        }

        self._Load()

    def _Load(self):
        userCfg = self._LoadToml(self.userPath)
        self._DeepMergeInto(self.config, userCfg)

    def _LoadToml(self, path: str):
        try:
            return toml.load(path)
        except FileNotFoundError:
            logger.Warning("[Config]: 'pymetricor.toml' was not found, using default configuration")
            return {}
        except toml.TomlDecodeError as e:
            logger.Fatal(f"[Config]: Invalid TOML file '{path}': {e}")

    def _DeepMergeInto(self, target, override) -> None:
        for key, value in override.items():
            if key in target and isinstance(target[key], dict) and isinstance(value, dict):
                self._DeepMergeInto(target[key], value)
            else:
                target[key] = value

    def Get(self, section: str, key = None, default = None):
        section_data = self.config.get(section, {})
        if key is None:
            return section_data
        return section_data.get(key, default)

    def AsDict(self):
        # Caller can mutate, use only if safe
        return self.config