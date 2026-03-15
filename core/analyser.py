# My stuff
from .context     import ProjectContext
from .interface   import BasePipelineStage
from utils.logger import logger

# Python stuff
from os           import path as os_path, walk as os_walk
from typing       import List, Tuple, Callable, Optional

class Analyser:
    __slots__ = (
        "_stages",
        "_max_file_errors",
    )

    def __init__(self, stages: List[BasePipelineStage], max_file_errors: int = 10) -> None:
        '''
        NOTE: 'stages' must be pre-initialized
        '''
        self._stages: List[BasePipelineStage] = stages
        self._max_file_errors: int            = max_file_errors

    # vvv Internal Functions vvv
    def _CollectPyFiles(self, paths: List[str]) -> List[str]:
        '''
        Collect .py files excluding __init__.py recursively
        '''
        py_files: List[str] = []

        for path in paths:
            if os_path.isfile(path) and path.endswith(".py") and os_path.basename(path) != "__init__.py":
                py_files.append(path)

            # Recursively collect .py files from directories
            elif os_path.isdir(path):
                for root, _, files in os_walk(path):
                    for f in files:
                        if f.endswith(".py") and f != "__init__.py":
                            py_files.append(os_path.join(root, f))
            else:
                logger.Warn(f"[Pipeline]: Skipping invalid path: {path}")

        return py_files

    def _DoAnalysis(self, file: str, ctx: ProjectContext) -> bool:
        # Returns true if stages succeed, false otherwise
        # This will be useful for limiting the amount of errors that can occur
        with ctx.ProcessFile(file) as file_ctx:
            # Skip if the file context is none (the error is logged by file context)
            if file_ctx is None:
                return False

            # File is empty, no need to process it
            if not file_ctx.file_data:
                return True

            for stage in self._stages:
                if(not stage.Run(file_ctx)):
                    return False

            return True

    # vvv Main Function vvv
    def Run(
        self,
        source_paths:      List[str],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Tuple[ProjectContext, bool]:
        source_files: List[str] = self._CollectPyFiles(source_paths)
        if not source_files:
            logger.Info("[Pipeline]: No Python files found to process")
            return (ProjectContext([], True), False)

        ctx: ProjectContext = ProjectContext(source_files)
        file_error_count: int = 0

        # Loop through all the files and apply the analysis pipeline
        for i, file in enumerate(source_files):
            if progress_callback:
                progress_callback(i + 1, len(source_files), file)
            else:
                logger.Info(f"[Analyser]: Running analysis for file: {file}")

            file_error_count += 1 if not self._DoAnalysis(file, ctx) else 0

            # Error budget exceeded
            if file_error_count >= self._max_file_errors:
                ctx.aborted_analysis = True
                break

        return (ctx, file_error_count > 0)