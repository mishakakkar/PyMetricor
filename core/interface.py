# My stuff
from .context import FileContext

# Python stuff
from abc      import ABC, abstractmethod

class BasePipelineStage(ABC):
    @abstractmethod
    def Run(self, ctx: FileContext) -> bool:
        """
        Process the file. Return `False` to abort this file.

        Args:
            `ctx` (FileContext): The project context to process.
        """
        raise NotImplementedError