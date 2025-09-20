from .context import ProjectContext

class Pipeline:
    def __init__(self, passes):
        # List of pass classes
        self.passes = passes

    def Run(self, source_files):
        ctx = ProjectContext(source_files)
        for pass_ in self.passes:
            print(f"[Pipeline] Running {pass_.__name__}")
            pass_().Run(ctx)
        return ctx